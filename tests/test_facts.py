"""One test per way the facts went wrong in the first live register."""
import json
import threading
from tests.test_all import rep      # first: it puts scripts/ on the path
import pytest
import build_register
from plantwitness import articles
from plantwitness.extract import bare, extract
from plantwitness.merge import merge_reports
from plantwitness.sarvam import BadReply
from tests.fake import fake_api


class Replies:
    """Stands in for the model. Each reading of the article gets the next reply; the last one repeats."""
    def __init__(self, *readings, english=None, extra=None, people=([], [])):
        self.readings, self.english, self.extra, self.lock = list(readings), english, extra, threading.Lock()
        self.asked, self.prompts, self.people = [], [], list(people)

    def chat_json(self, system, user, schema):
        with self.lock:
            if schema["required"] == ["people"]:
                r = self.people.pop(0)
                if isinstance(r, Exception):
                    raise r
                return {"people": r}
            self.asked.append(schema["required"])
            self.prompts.append(system + user)
            if "accident_date" in schema["required"]:
                r = self.readings.pop(0) if len(self.readings) > 1 else self.readings[0]
            elif schema["required"][0] in (self.extra or {}):
                r = {k: self.extra[k] for k in schema["required"] if k in self.extra}
            else:
                r = self.english or {}
        if isinstance(r, Exception):
            raise r
        return r

    def transliterate(self, name, language):
        assert language == "hi-IN"
        return {"महेवागंज": "Mahewaganj", "सिरमौर": "Sirmaur", "बिजनौर": "Bijnor", "चांदपुर": "Chandpur", "अल्फा स्टील फैक्टरी": "Alpha Steel Factory", "अल्फा": "Alpha"}.get(name, name)


def said(value, evidence):
    return {"value": value, "evidence": evidence}


def art(text, published="2026-12-09"):
    return {"id": "t1", "text": text, "published": published, "language": "hi-IN"}


def test_quotes_stay_out_of_the_register():
    rows = articles.load(need_text=False)
    for r in rows:
        r["text"] = f"placeholder {r['id']} " * 20
    register = json.dumps(build_register.build(fake_api(rows), rows), ensure_ascii=False)
    assert rows[0]["text"][:20] not in register and "quote" not in register
    evidence = build_register.evidence(rows)
    assert evidence["a01"]["facts"]["town"] == {"value": "placeholder", "quote": rows[0]["text"][:20]}
    assert evidence["a01"]["rejected"]["factory_name"]["reason"] == "quote is not in the article"
    assert "a11" not in evidence        # not a workplace accident, so no facts were read


def test_two_papers_factory_name_stays_disputed():
    r = merge_reports([rep("Amar Ujala", factory_name="Alpha Sariya Factory"), rep("Bhaskar Digital", factory_name="Example Sariya Factory")])
    assert r["facts"]["factory_name"]["status"] == "disputed" and not r["show_factory_name"]


def test_values_are_written_in_english_letters():
    text = "महेवागंज की फैक्टरी में दीवार गिर गई"
    api = Replies({"town": said("महेवागंज", "महेवागंज की"), "cause": said("दीवार गिर गई", "दीवार गिर गई")}, english={"cause": "wall collapsed"})
    facts, quotes, dropped = extract(api, art(text))
    assert facts == {"town": "Mahewaganj", "cause": "wall collapsed"} and quotes["town"] == "महेवागंज की" and not dropped
    assert api.asked[-1] == ["cause"]        # names never go to the chat model, which made up a different place
    town = merge_reports([rep("A", town="Mahewaganj"), rep("B", town=facts["town"])])["facts"]["town"]
    assert town["status"] == "agreed"
    for bad in ({"cause": "दीवार collapsed"}, {}, BadReply("x")):
        facts, quotes, dropped = extract(Replies({"cause": said("दीवार गिर गई", "दीवार गिर गई")}, english=bad), art(text))
        assert not facts and not quotes and dropped["cause"]["reason"] == "not in English letters"


def test_a_name_must_itself_be_in_its_quote():
    text = "महेवागंज में हादसा"
    invented = {"town": said("Mahamaya Ganj", "महेवागंज में")}       # what the model really sent for a04
    assert extract(Replies(invented), art(text))[2]["town"]["reason"].startswith("the name is not in its quote")
    tamil = "புளியமரத்துப்பாளையத்தில்"          # Tamil adds an ending to the name
    from plantwitness.extract import check
    assert check("town", said("புளியமரத்துப்பாளையம்", tamil), tamil)[2] is None


def test_a_refused_home_is_not_saved_anywhere():
    text = "हादसा। मृतक ग्राम रामपुर के निवासी थे।"
    home = {"town": said("रामपुर", "रामपुर")}
    dropped = extract(Replies(home), art(text))[2]
    assert "town" in dropped and "रामपुर" not in json.dumps(dropped, ensure_ascii=False)
    text = "ग्राम रामपुर निवासी मजदूर की मौत हो गई"
    full = {"deaths": said("1", text)}
    assert extract(Replies(full, {"deaths": said("1", "मजदूर की मौत")}), art(text))[1] == {"deaths": "मजदूर की मौत"}


def test_a_road_is_not_a_district():
    text = "चांदपुर-नूरपुर रोड पर हादसा। जिला सिरमौर के अधिकारी"
    for quote in ("चांदपुर-नूरपुर", "चांदपुर", "चांदपुर-नूरपुर रोड"):
        facts, _, dropped = extract(Replies({"district": said("चांदपुर", quote)}), art(text))
        assert not facts and dropped["district"]["reason"] == "a road, not a place"
    for quote in ("सिरमौर", "जिला सिरमौर"):
        assert extract(Replies({"district": said("सिरमौर", quote)}), art(text))[0] == {"district": "Sirmaur"}


def test_village_and_its_larger_town_are_not_a_dispute():
    def town(a, b):
        return merge_reports([rep("A", **a), rep("B", **b)])["facts"]["town"]["status"]
    assert town({"town": "Mahewaganj", "near_town": "Lakhimpur"}, {"town": "Lakhimpur"}) == "consistent"
    assert town({"town": "Lakhimpur"}, {"town": "Mahewaganj", "district": "Lakhimpur Kheri"}) == "consistent"
    assert town({"town": "Coimbatore"}, {"town": "Sulthanpet", "district": "Coimbatore district"}) == "consistent"
    assert town({"town": "Mahewaganj", "district": "Lakhimpur Kheri"}, {"town": "Gola", "district": "Lakhimpur Kheri"}) == "disputed"
    assert town({"town": "Mahewaganj"}, {"town": "Lakhimpur"}) == "disputed"      # neither paper links them, so we can't know
    assert town({"town": "Chandpur"}, {"town": "Chandpur"}) == "agreed"


def test_dates_are_worked_out_in_code():
    from plantwitness.extract import work_out_date as day
    assert day("मंगलवार की रात", "2026-12-09") == "2026-12-08"
    assert day("सोमवार देर रात", "2026-12-15") == "2026-12-14"
    assert day("நேற்று மதியம்", "2026-12-23") == "2026-12-22"
    assert day("நேற்று முன்தினம்", "2026-12-23") == "2026-12-21"
    assert day("வியாழக்கிழமை", "2026-12-23") == "2026-12-17"
    assert day("21 दिसंबर", "2026-12-24") == day("December 21st", "2026-12-24") == day("Monday, 21 Dec 2026", "2026-12-24") == "2026-12-21"
    assert day("शनिवार", "2026-04-25") == "2026-04-25"           # published the same day
    assert day("30 दिसंबर", "2026-01-02") == "2025-12-30"         # over the new year
    assert day("Tuesday, 21 December", "2026-12-24") is None      # 21 December was a Monday
    for unclear in ("घर से निकला", "सोमवार या मंगलवार", "31 February", "some time ago", "", "25 December 2027"):
        assert day(unclear, "2026-12-24") is None


def test_date_needs_day_words_from_the_article():
    text = "मंगलवार की रात हादसा, जांच जारी"
    assert extract(Replies({"accident_date": said("Tuesday", "मंगलवार की रात")}), art(text))[0] == {"accident_date": "2026-12-08"}
    assert extract(Replies({"accident_date": said("", "")}), art(text)) == ({}, {}, {})        # a06 gives no day at all
    facts, _, dropped = extract(Replies({"accident_date": said("2026-12-08", "जांच जारी")}), art(text))
    assert not facts and dropped["accident_date"]["reason"] == "the day is not clear"


def test_home_hospital_and_police_area_are_never_the_place():
    text = ("फैक्टरी में हादसा। मृतक ग्राम रामपुर, जिला हरदोई के निवासी थे। उन्हें अस्पताल से मेरठ भेजा गया। "
            "कैंट थाना क्षेत्र में शोक। नूरपुर रोड पर जाम। बिजनौर में हादसा। बिजनौर के अस्पताल में शव।")
    for field, quote in [("town", "रामपुर"), ("near_town", "रामपुर"), ("district", "जिला हरदोई"), ("district", "मेरठ"),
                         ("near_town", "मेरठ"), ("district", "कैंट थाना क्षेत्र"), ("near_town", "नूरपुर रोड"), ("near_town", "कैंट थाना क्षेत्र")]:
        facts, quotes, dropped = extract(Replies({field: said(quote, quote)}), art(text))
        assert not facts and not quotes and list(dropped) == [field], (field, quote)
    assert extract(Replies({"district": said("बिजनौर", "बिजनौर")}), art(text))[0] == {"district": "Bijnor"}   # also named elsewhere


def test_model_never_sees_the_published_date():
    class Watch(Replies):
        def chat_json(self, system, user, schema):
            assert "2026" not in system + user      # it quoted this line as evidence for the date
            return super().chat_json(system, user, schema)
    extract(Watch({}), art("फैक्टरी में हादसा"))


def test_the_name_decides_if_it_is_a_road_not_the_words_around_it():
    text = "चांदपुर के नूरपुर रोड पर हादसा"
    assert extract(Replies({"town": said("चांदपुर", "चांदपुर के नूरपुर रोड")}), art(text))[1] == {"town": "चांदपुर के नूरपुर रोड"}
    assert extract(Replies({"town": said("नूरपुर रोड", "नूरपुर रोड पर")}), art(text))[2]["town"]["reason"] == "a road, not a place"


def test_names_lose_words_for_village_district_and_near():
    from plantwitness.extract import check
    for field, value, bare in [("town", "सेढ़ा गांव", "सेढ़ा"), ("district", "जिला सिरमौर", "सिरमौर"), ("district", "கோவை மாவட்டம்", "கோவை"),
                               ("near_town", "சுல்தான்பேட்டை அருகே", "சுல்தான்பேட்டை"), ("town", "பாளையத்தில்", "பாளையம்")]:
        assert check(field, said(value, value), value) == (bare, value, None)
    facts, _, dropped = extract(Replies({"town": said("बिजनौर", "बिजनौर"), "near_town": said("बिजनौर", "बिजनौर")}), art("बिजनौर में हादसा"))
    assert facts == {"town": "Bijnor"} and not dropped      # a town is not near itself


def test_factory_name_does_not_leak_through_other_facts():
    text = "Accident at Alpha Plywood Factory"
    reply = {"factory_name": said("Alpha Plywood Factory", text), "site_type": said("Alpha Plywood Factory", text), "cause": said("press fell", text)}
    facts, quotes, dropped = extract(Replies(reply), art(text))
    assert set(facts) == {"factory_name", "cause"} == set(quotes) and dropped["site_type"]["reason"] == "it gives away the factory's name"
    reply["site_type"] = said("plywood factory", text)
    assert "site_type" in extract(Replies(reply), art(text))[0]


def test_number_words_count_as_numbers():
    text = "दो श्रमिकों की मौत"
    assert extract(Replies({"deaths": said("दो", text)}), art(text))[0] == {"deaths": "2"}


def test_death_quote_must_speak_of_a_death():
    text = "एक गरीब मजदूर की संदिग्ध हालत में मौत हो गई।"
    short = {"deaths": said("1", "एक गरीब मजदूर की")}
    assert extract(Replies(short), art(text))[2]["deaths"]["reason"] == "the quote does not mention a death"


def test_quotes_may_have_forty_words_and_no_more():
    for words, kept in ((40, True), (41, False)):
        text = " ".join(["मौत"] + ["हादसा"] * (words - 1))
        reply = {"deaths": said("1", text)}
        facts, _, dropped = extract(Replies(reply), art(text))
        assert facts == ({"deaths": "1"} if kept else {}) and ("deaths" in dropped) != kept


def test_injuries_are_left_out_for_now():
    text = "एक मजदूर की मौत, दो घायल"
    reply = {"deaths": said("1", "एक मजदूर की मौत"), "injuries": said("2", "दो घायल")}
    facts, quotes, dropped = extract(Replies(reply), art(text))
    assert facts == {"deaths": "1"} and "injuries" not in {**quotes, **dropped}


def test_cause_never_says_who_was_at_fault():
    for quote in ("विभागीय लापरवाही के कारण करंट लगा", "मालिक की गलती से दीवार गिरी", "நிர்வாகத்தின் அலட்சியத்தால் விபத்து",
                  "মালিকের গাফিলতিতে দুর্ঘটনা", "કંપનીની બેદરકારીથી અકસ્માત", "died due to negligence by the owner", "the contractor was to blame"):
        reply = {"cause": said("a worker got an electric shock", quote)}
        facts, _, dropped = extract(Replies(reply), art(quote))
        assert not facts and dropped["cause"]["reason"] == "it says who was at fault, not what happened", quote
    text = "दीवार गिर गई"
    blaming = extract(Replies({"cause": said(text, text)}, english={"cause": "wall fell due to the owner's negligence"}), art(text))
    assert not blaming[0] and blaming[2]["cause"]["reason"] == "it says who was at fault, not what happened"


def test_cause_calls_the_person_a_worker():
    text = "मिट्टी गिर गई"
    for written, kept in [("soil collapsed on top of it", "soil collapsed on top of a worker"), ("a wall fell on him", "a wall fell on a worker"),
                          ("the labourer was crushed by a roller", "a worker was crushed by a roller"), ("chain slipped", "chain slipped")]:
        assert extract(Replies({"cause": said(text, text)}, english={"cause": written}), art(text))[0] == {"cause": kept}
    assert "cause" in extract(Replies({"cause": said(text, text)}, english={"cause": "it broke"}), art(text))[2]


def test_a_fact_needs_two_of_three_readings():
    text = "मंगलवार की रात बिजनौर की फैक्टरी में एक श्रमिक की मौत, दो बताए गए"
    one, two = {"deaths": said("1", "एक श्रमिक की मौत")}, {"deaths": said("2", "श्रमिक की मौत, दो")}
    broken = {"deaths": said("evidence", "")}          # what the model really sent for a03
    for readings in ([one, two, one], [two, one, one], [broken, one, one], [{}, one, one], [BadReply("x"), one, one]):
        facts, quotes, dropped = extract(Replies(*readings), art(text))
        assert facts == {"deaths": "1"} and quotes == {"deaths": "एक श्रमिक की मौत"} and not dropped
    for readings in ([one, two, {}], [one, {}, {}], [one, BadReply("x"), BadReply("x")]):
        facts, _, dropped = extract(Replies(*readings), art(text))
        assert not facts and dropped["deaths"]["reason"] == "fewer than two readings agree"
    assert extract(Replies({}), art(text)) == ({}, {}, {})
    with pytest.raises(BadReply):
        extract(Replies(BadReply("x")), art(text))


def test_readings_agree_on_what_was_said_not_how():
    text = "अल्फा स्टील फैक्टरी में मंगलवार की रात क्रेन की चेन फिसल गई"
    a = {"accident_date": said("मंगलवार", "मंगलवार की रात"), "cause": said("crane chain slipped", "क्रेन की चेन फिसल गई"),
         "site_type": said("steel factory", "स्टील फैक्टरी"), "factory_name": said("अल्फा स्टील फैक्टरी", "अल्फा स्टील फैक्टरी")}
    b = {"accident_date": said("मंगलवार की रात", "में मंगलवार"), "cause": said("the chain of a crane slipped", "चेन फिसल गई"),
         "site_type": said("Factory", "फैक्टरी"), "factory_name": said("अल्फा", "अल्फा स्टील")}
    facts = extract(Replies(a, b, {}), art(text))[0]
    assert facts["accident_date"] == "2026-12-08" and facts["cause"] in ("crane chain slipped", "the chain of a crane slipped")
    assert facts["site_type"] == "Factory" and "factory_name" in facts
    only_general = {"factory_name": said("फैक्टरी", "फैक्टरी")}
    assert "factory_name" not in extract(Replies(a, only_general, {}), art(text))[0]
    elsewhere = {"cause": said("factory in the night", "अल्फा स्टील फैक्टरी")}
    assert "cause" not in extract(Replies(a, elsewhere, {}), art(text))[0]


def test_first_prompt_points_to_the_day_words():
    api = Replies({})
    extract(api, art("फैक्टरी में मंगलवार की रात हादसा हुआ। वह घर से निकला था"))
    assert len(api.asked) == 3 and all("day words:\n- फैक्टरी में मंगलवार की रात हादसा हुआ" in p for p in api.prompts)
    api = Replies({})
    extract(api, art("फैक्टरी से निकला, हादसा हुआ"))
    assert not any("day words" in p for p in api.prompts)      # a06 gives no day


def test_calls_are_counted():
    rows = articles.load(need_text=False)
    rows[0]["text"] = "placeholder a01 " * 20
    api = fake_api(rows)
    extract(api, rows[0])
    assert len(api.calls) == 5       # three readings, and two lists of names to remove


def test_a_fact_only_one_reading_found_gets_one_more_reading():
    text = "बिजनौर की फैक्टरी में एक श्रमिक की मौत"
    one = {"deaths": said("1", "एक श्रमिक की मौत")}
    api = Replies(one, {}, {}, extra={"deaths": said("1", "श्रमिक की मौत")})
    assert extract(api, art(text))[0] == {"deaths": "1"} and len(api.asked) == 4
    for extra in (said("2", "श्रमिक की मौत"), said("", "")):      # it must agree with the first
        assert not extract(Replies(one, {}, {}, extra={"deaths": extra}), art(text))[0]
    api = Replies({}, extra=one)
    assert extract(api, art(text)) == ({}, {}, {}) and len(api.asked) == 3               # nobody saw it: not asked


def test_cause_never_makes_the_worker_the_cause():
    text = "चेन फिसल गई"
    for written in ("a worker caused the crane chain to slip", "chain slip caused by a worker"):
        got = extract(Replies({"cause": said(text, text)}, english={"cause": written}), art(text))
        assert not got[0] and "cause" in got[2]


def test_a_factory_is_not_a_town():
    text = "अल्फा स्टील फैक्टरी में हादसा"
    for field in ("town", "near_town", "district"):
        assert extract(Replies({field: said("अल्फा स्टील फैक्टरी", text)}), art(text))[2][field]["reason"] == "a factory, not a place"


def test_site_type_in_two_languages_agrees_by_its_quote():
    text = "निर्माण कार्य के दौरान"
    a, b = {"site_type": said("निर्माण कार्य", text)}, {"site_type": said("in a construction site", text)}
    assert extract(Replies(b, a, {}, english={"site_type": "construction site"}), art(text))[0] == {"site_type": "construction site"}


def test_no_name_is_left_in_a_saved_quote():
    text = "21 वर्षीय राम कुमार की मौत। फैक्टरी में मशीन गिरी"
    reply, ram = {"deaths": said("1", "राम कुमार की मौत"), "cause": said("machine fell", "मशीन गिरी")}, ["राम कुमार"]
    assert extract(Replies(reply, people=(ram, ram)), art(text))[1] == {"deaths": "[…] की मौत", "cause": "मशीन गिरी"}
    # the two lists differ on who is in the quote, so masking can't be trusted and the quote is not saved
    facts, quotes, _ = extract(Replies(reply, people=(ram, [])), art(text))
    assert facts["deaths"] == "1" and quotes == {"deaths": None, "cause": "मशीन गिरी"}
    assert extract(Replies(reply, people=(ram, BadReply("x"))), art(text))[1] == {"deaths": None, "cause": None}
    text = "தொழிலாளி ராம்குமாரை மீட்டனர், உயிரிழந்தார்"
    tamil = Replies({"deaths": said("1", text)}, people=(["ராம்குமார்"], ["ராம்குமார்"]))
    assert extract(tamil, art(text))[1] == {"deaths": "தொழிலாளி […] மீட்டனர், உயிரிழந்தார்"}


def test_no_name_is_left_in_a_dropped_or_free_text_fact():
    text = "राम कुमार मशीन में फंसा"
    facts, _, dropped = extract(Replies({"cause": said(text, text)}, people=(["राम कुमार"], ["राम कुमार"])), art(text))
    assert not facts and "राम" not in json.dumps(dropped, ensure_ascii=False)
    assert not extract(Replies({"cause": said("Ram Kumar got caught in a machine", text)}), art(text))[0]


def test_day_phrases_show_what_the_day_was():
    from plantwitness.extract import day_phrases
    assert day_phrases("परिजनों के अनुसार जांच 11 दिसंबर को ही हुई थी। मई में नहीं") == ["परिजनों के अनुसार जांच 11 दिसंबर को ही हुई थी"]
    assert day_phrases("वह मंगलवार को गया। मंगलवार को हादसा हुआ") == ["वह मंगलवार को गया", "मंगलवार को हादसा हुआ"]


def test_an_address_is_not_a_town_name():
    text = "नदेसर स्थित बड़े होटल के सामने हादसा"
    assert extract(Replies({"near_town": said("नदेसर स्थित बड़े होटल के सामने", text)}), art(text))[2]["near_town"]["reason"] == "more than a place name"


def test_bengali_and_gujarati_reports_are_held_to_the_same_rules():
    from plantwitness.extract import check, work_out_date as day
    assert day("মঙ্গলবার রাতে", "2026-12-09") == day("મંગળવારે રાત્રે", "2026-12-09") == "2026-12-08"
    assert day("গতকাল", "2026-12-23") == day("ગઈકાલે", "2026-12-23") == "2026-12-22"
    assert day("২১ ডিসেম্বর", "2026-12-24") == day("21 ડિસેમ્બરે", "2026-12-24") == "2026-12-21"
    for one in ("এক শ্রমিকের মৃত্যু", "એક શ્રમિકનું મોત"):
        assert check("deaths", said("1", one), one)[2] is None
    for home in ("রামপুরের বাসিন্দা", "રામપુરના રહેવાસી"):
        assert "someone" in check("town", said(home.split()[0], home), home)[2]
    for road in ("রামপুর রোড", "રામપુર રોડ"):
        assert check("town", said(road, road), road)[2] == "a road, not a place"


def test_fresh_articles_go_to_their_own_files(tmp_path, monkeypatch):
    monkeypatch.setattr(build_register, "ROOT", tmp_path)
    monkeypatch.setattr("sys.argv", ["build_register.py", "--mock", "--fresh"])
    build_register.main()
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["evidence_fresh_mock.json", "register_fresh_mock.json"]
    assert "b01" in json.loads((tmp_path / "out" / "evidence_fresh_mock.json").read_text(encoding="utf-8"))


def test_a_rejected_quote_saves_no_home_and_no_long_text():
    text = "हादसा हुआ"
    for quote in ("मृतक की पहचान ग्राम रामपुर निवासी के रूप as हुई", "मौत " + "रामपुर " * 41):
        dropped = extract(Replies({"deaths": said("1", quote)}), art(text))[2]
        assert "deaths" in dropped and "रामपुर" not in json.dumps(dropped, ensure_ascii=False)


def test_a_wedding_day_is_not_the_accident_day():
    from plantwitness.extract import day_phrases
    text = "शुक्रवार को हादसा हुआ। उसकी शादी 11 दिसंबर को ही हुई थी"
    assert day_phrases(text) == ["शुक्रवार को हादसा हुआ"]
    for quote in ("शादी 11 दिसंबर को", "11 दिसंबर को ही हुई"):
        got = extract(Replies({"accident_date": said("11 दिसंबर", quote)}), art(text, "2026-12-26"))
        assert not got[0] and got[2]["accident_date"]["reason"] == "the day of a wedding, not the accident"


def test_readings_may_agree_on_deaths_when_only_one_quote_is_good():
    text = "ग्राम रामपुर निवासी मजदूर की मौत हो गई"
    good, home, invented = (said("1", q) for q in ("मजदूर की मौत", text, "not in the article"))
    for other in (home, invented):
        assert extract(Replies({"deaths": good}, {"deaths": other}, {}), art(text))[1] == {"deaths": "मजदूर की मौत"}
        assert not extract(Replies({"deaths": other}), art(text))[0]            # no reading has a real quote: still dropped
    assert not extract(Replies({"deaths": good}, {"deaths": said("2", "not in the article")}, {}), art(text))[0]


def test_agreed_deaths_without_a_good_quote_get_one_more_reading():
    text = "ग्राम रामपुर निवासी मजदूर की मौत हो गई"
    home = {"deaths": said("1", text)}
    assert extract(Replies(home, extra={"deaths": said("1", "मजदूर की मौत")}), art(text))[1] == {"deaths": "मजदूर की मौत"}
    assert not extract(Replies(home, extra={"deaths": said("2", "मजदूर की मौत")}), art(text))[0]


# These letters can be stored as one character, or as a letter and a dot. They look the same, and papers and models use both.
WHOLE, DOTTED = ("\u095c", "\u09df"), ("\u0921\u093c", "\u09af\u09bc")


@pytest.mark.parametrize("i, start, quote", [(0, "नवलपुर में ", "लक{}ी गिरने से एक मजदूर की मौत"), (1, "কারখানায় ", "এক শ্রমিকের মৃত্যু হ{}েছে")])
@pytest.mark.parametrize("article, model", [(WHOLE, DOTTED), (DOTTED, WHOLE)])
def test_a_quote_matches_however_its_letters_are_stored(i, start, quote, article, model):
    reply = {"deaths": said("1", quote.format(model[i]))}
    facts, quotes, dropped = extract(Replies(reply), art(start + quote.format(article[i])))
    assert facts == {"deaths": "1"} and quotes == {"deaths": quote.format(DOTTED[i])} and not dropped


@pytest.mark.parametrize("i, name, rest", [(0, "गरु{}", "की मौत"), (1, "গরু{}", "মারা গেছেন")])
@pytest.mark.parametrize("article, model", [(WHOLE, DOTTED), (DOTTED, WHOLE), (WHOLE, WHOLE)])
def test_a_name_is_masked_however_its_letters_are_stored(i, name, rest, article, model):
    text, people = f"{name.format(article[i])} {rest}", [name.format(model[i])]
    assert extract(Replies({"deaths": said("1", text)}, people=(people, people)), art(text))[1] == {"deaths": f"[…] {rest}"}


def deaths(value, quote, before=""):
    return extract(Replies({"deaths": said(value, quote)}), art(before + quote))[0].get("deaths")


@pytest.mark.parametrize("phrase, number", [
    ("एक श्रमिक की मौत", "1"), ("दो मजदूरों की मौत", "2"), ("3 लोगों की मौत", "3"), ("55 कामगारों की मौत", "55"),
    ("এক শ্রমিকের মৃত্যু হয়েছে", "1"), ("একজন শ্রমিকের মৃত্যু", "1"), ("দুই ব্যক্তির মৃত্যু", "2"), ("২ জনের মৃত্যু", "2"),
    ("two workers died", "2"), ("one person died", "1"), ("இரண்டு தொழிலாளர்கள் பலி", "2"), ("3 பேர் பலி", "3"),
    ("બે મજૂરોના મોત", "2"), ("એક વ્યક્તિનું મોત", "1")])
def test_a_phrase_gives_its_number_when_people_come_right_after(phrase, number):
    assert deaths(phrase, phrase) == number


@pytest.mark.parametrize("phrase", [
    "55 वर्षीय कामगार की मौत", "एक की मौत, दो घायल", "एक मजदूर की मौत, दो घायल", "मजदूर की मौत", "एक साल बाद मजदूर की मौत",
    "twenty one workers died", "one 55-year-old worker died", "একজনের মৃত্যু, দুই শ্রমিক আহত", "৫৫ বছরের শ্রমিকের মৃত্যু",
    "55 வயது தொழிலாளி பலி", "ஒருவர் பலி, 2 பேர் காயம்", "55 વર્ષીય કામદારનું મોત"])
def test_a_phrase_with_another_kind_of_number_gives_nothing(phrase):
    assert deaths(phrase, phrase) is None


def test_the_number_of_people_hurt_is_not_the_deaths():
    assert deaths("दो मजदूर घायल", "हादसे में मौत, दो मजदूर घायल") is None


@pytest.mark.parametrize("value, quote", [
    ("55", "55 वर्षीय कामगार की मौत"), ("55", "उम्र करीब 55 साल, मौत"), ("55", "a worker, 55, died"), ("55", "worker aged 55 died"), ("55", "55-year-old worker died"),
    ("55", "55 வயது தொழிலாளி பலி"), ("55", "৫৫ বছর বয়সী শ্রমিকের মৃত্যু"), ("55", "55 વર્ષીય કામદારનું મોત"),
    ("25", "25 दिसंबर को मजदूर की मौत"), ("25", "worker died on December 25"), ("25", "25 டிசம்பர் தொழிலாளி பலி"), ("25", "২৫ ডিসেম্বর শ্রমিকের মৃত্যু"), ("25", "25 ડિસેમ્બરે કામદારનું મોત"),
    ("2026", "2026 में मजदूर की मौत"), ("10", "सुबह 10 बजे मजदूर की मौत"), ("10", "worker died at 10:30"), ("10", "worker died at 10 am"),
    ("10", "காலை 10 மணிக்கு தொழிலாளி பலி"), ("10", "সকাল ১০টায় শ্রমিকের মৃত্যু"), ("10", "સવારે 10 વાગ્યે કામદારનું મોત"), ("दो", "दो बजे मजदूर की मौत"),
    ("55", "শ্রমিকের বয়স ৫৫। তাঁর মৃত্যু"), ("55", "বয়সটা প্রায় ৫৫। শ্রমিকের মৃত্যু"), ("55", "ઉંમરમાં 55. કામદારનું મોત"), ("5", "বিকেল ৫টে নাগাদ শ্রমিকের মৃত্যু"), ("25", "২৫শে শ্রমিকের মৃত্যু")])
def test_an_age_date_or_time_is_never_the_deaths(value, quote):
    assert deaths(value, quote) is None


def test_an_age_outside_the_quote_is_not_the_deaths_either():
    assert deaths("55", "कामगार की मौत", "55 वर्षीय मजदूर घायल। ") is None


@pytest.mark.parametrize("value, quote", [
    ("1", "55 वर्षीय मजदूर की मौत"), ("1", "a worker, 55, died"), ("2", "25 दिसंबर को 2 मजदूरों की मौत"), ("2", "On 25 December 2 workers died"),
    ("2", "2 बजे 2 मजदूरों की मौत"), ("1", "एक मजदूर की मौत")])
def test_a_real_count_beside_an_age_date_or_time_is_kept(value, quote):
    assert deaths(value, quote) == value


def test_cause_and_site_type_stay_out_of_the_register(monkeypatch):
    rows = articles.load(need_text=False)
    for r in rows:
        r["text"] = f"placeholder {r['id']} " * 20
    found = {"deaths": "1", "cause": "a wall fell", "site_type": "Tarvelika Steel Factory"}     # a site type that gives away a name
    kept = (found, dict.fromkeys(found, "a quote"), {"town": {"value": "", "quote": "", "reason": "x"}})
    lost = ({}, {}, {k: {"value": v, "quote": "", "reason": "x"} for k, v in found.items()})
    monkeypatch.setattr(build_register, "extract", lambda api, r: kept if r["id"] != "a01" else lost)
    out = build_register.build(fake_api(rows), rows)
    register = json.dumps(out)
    assert not any(w in register for w in ("cause", "site_type", "wall", "Tarvelika"))
    assert any(rec["facts"].get("deaths") for rec in out["accidents"]) and any("deaths" in rec["dropped_without_evidence"] for rec in out["accidents"])
    assert build_register.evidence(rows)["a02"]["facts"]["cause"]["value"] == "a wall fell"      # still there for a person to check


def place(field, value, english=None):
    """The place kept from an article that says it this way, when its sound is spelled this way in English."""
    api = Replies({field: said(value, value)})
    api.transliterate = lambda name, language: english or name
    facts, quotes, dropped = extract(api, art(value))
    assert facts.keys() == quotes.keys() and not dropped        # a word that is not a place counts as not found
    return facts.get(field)


@pytest.mark.parametrize("field, a, b, status", [
    ("town", "Nabalpuri shaher", "Navalpuri", "agreed"), ("district", "Devsara jillama", "Devasara", "agreed"),
    ("town", "Rampur shaher", "Chandpur shaher", "disputed"), ("district", "Bijnor jela", "Hapur jela", "disputed")])
def test_words_for_town_and_district_do_not_make_places_differ(field, a, b, status):
    reports = [rep(p, **{field: place(field, "नवलपुरी", x)}) for p, x in (("A", a), ("B", b))]
    assert merge_reports(reports)["facts"][field]["status"] == status


@pytest.mark.parametrize("word", [
    "शहर", "कस्बे", "गांव", "जिला", "ज़िले", "जनपद", "শহরের", "শহরে", "গ্রামের", "জেলার", "জেলায়", "શહેરના", "શહેરમાં", "ગામમાં", "જિલ્લાના", "જિલ્લામાં",
    "நகரத்தில்", "கிராமத்தில்", "மாவட்டத்தில்", "மாவட்டத்தின்", "town", "city", "village", "district",
    "shaher", "shahar", "shaherer", "shaherma", "jela", "jelar", "zila", "zile", "jilla", "jillama", "jillana", "gramer", "gamma", "mavattam"])
def test_a_word_for_town_or_district_is_not_part_of_the_place(word):
    assert place("town", "Rampur " + word) == "Rampur"
    assert place("town", word) is None                     # nothing left: not found
    assert place("town", "नवलपुरी", word.title()) is None if word.isascii() else True


@pytest.mark.parametrize("name", ["Bulandshahr", "Gurugram", "Nandigram", "Jelapur", "Townsville", "Zilaganj", "Shaherpur"])
def test_part_of_a_longer_name_is_never_removed(name):
    assert place("town", name) == name == place("town", "बुलंदशहर", name)


def test_longer_names_in_their_own_script_stay_whole():
    for name in ("बुलंदशहर", "नंदीग्राम", "শহরতলি", "গ্রামপুর", "ગામડી", "નવાગામ"):
        assert bare(name) == name


STAMPS = ["Published : December 20, 2026 at 9:58 AM IST", "Last Updated: 20 Dec 2026, 12:12 PM", "Published By: Desk | Updated on 20-12-2026 10:15", "20 दिसंबर 2026 को प्रकाशित", "प्रकाशित: रविवार, 20 दिसंबर 2026",
          "अपडेटेड 20 दिसंबर 2026 10:15 IST", "வெளியிடப்பட்டது: 20 டிசம்பர் 2026", "புதுப்பிக்கப்பட்டது 20 டிசம்பர் 2026, 10:15 AM", "প্রকাশিত: ২০ ডিসেম্বর ২০২৬, ১০:১৫", "আপডেট: ২০ ডিসেম্বর ২০২৬",
          "પ્રકાશિત: 20 ડિસેમ્બર 2026", "અપડેટ: 20 ડિસેમ્બર 2026, 10:15 AM", "20 Dec 2026, 10:15 AM IST", "Posted on Sunday"]


@pytest.mark.parametrize("stamp", STAMPS)
def test_the_day_of_publication_is_never_the_day_of_the_accident(stamp):
    from plantwitness.extract import day_phrases, without_stamps
    body = "फैक्ट्री में शुक्रवार को हादसा हुआ।"
    for text in (f"{stamp}\n{body}", f"{body}\n{stamp}", f"शीर्षक\n{stamp}\n{stamp}\n{body}"):
        assert len(day_phrases(without_stamps(text))) == 1
        api = Replies({"accident_date": said(stamp, stamp)})
        facts, _, dropped = extract(api, art(text, "2026-12-21"))
        assert not facts and dropped["accident_date"]["reason"] == "the day the article was published, not the accident"
        assert stamp not in api.prompts[0]
        assert extract(Replies({"accident_date": said("शुक्रवार", "शुक्रवार को हादसा")}), art(text, "2026-12-21"))[0] == {"accident_date": "2026-12-18"}


def test_a_publication_line_pasted_into_one_line_with_the_story():
    from plantwitness.extract import without_stamps
    text = "Published : December 20, 2026 at 9:58 AM IST Updated : December 20, 2026 at 12:12 PM IST रविवार सुबह हादसा हुआ"
    assert without_stamps(text).split() == "रविवार सुबह हादसा हुआ".split()


@pytest.mark.parametrize("text", [
    "The owner posted a guard on Monday after the fire.", "Updated figures say two workers died on Monday.", "अपडेट: मंगलवार रात फैक्ट्री में आग लगी", "ताजा अपडेट जारी किया गया है। हादसा 13 दिसंबर को हुआ।",
    "वाराणसी, 10 दिसम्बर (हि.स.)। हादसा हुआ", "மே 10 அன்று விபத்து", "A fire on 20 December 2026 at 10:15 killed two.", "मंगलवार", "9\n12"])
def test_other_sentences_keep_their_day(text):
    from plantwitness.extract import without_stamps
    assert without_stamps(text) == text


@pytest.mark.parametrize("quote, kept, day", [
    ("सोमवार सुबह अलीपुर क्षेत्र निवासी मजदूर", "सोमवार", "2026-12-07"), ("अलीपुर के रहने वाले मजदूर की 8 दिसंबर 2026 को", "8 दिसंबर 2026", "2026-12-08"),
    ("On Monday, December 7, a resident of Placeholder", "Monday, December 7", "2026-12-07"), ("the day before yesterday a worker living in Placeholder", "the day before yesterday", "2026-12-07"),
    ("நேற்று முன் தினம் அலிபூரை சேர்ந்த தொழிலாளி", "நேற்று முன் தினம்", "2026-12-07"), ("அலிபூரை சேர்ந்த தொழிலாளி நேற்று", "நேற்று", "2026-12-08"),
    ("সোমবার আলিপুরের বাসিন্দা এক শ্রমিক", "সোমবার", "2026-12-07"), ("સોમવારે અલીપુરના રહેવાસી મજૂર", "સોમવારે", "2026-12-07"),
    ("अलीपुर निवासी 22 वर्षीय मजदूर सोमवार रात 12 बजे", "सोमवार", "2026-12-07")])
def test_a_date_quote_with_a_home_keeps_only_its_day_words(quote, kept, day):
    text = f"खबर। {quote} हादसा।"
    facts, quotes, dropped = extract(Replies({"accident_date": said(quote, quote)}), art(text))
    assert (facts, quotes, dropped) == ({"accident_date": day}, {"accident_date": kept}, {}) and kept in text


@pytest.mark.parametrize("quote, text", [
    ("सोमवार को अलीपुर निवासी मजदूर मंगलवार को", None), ("अलीपुर निवासी मजदूर", None), ("सोमवार को अलीपुर निवासी की शादी", None), ("सोमवार को अलीपुर निवासी मजदूर", "कोई और खबर।"),
    ("सोमवार को अलीपुर निवासी मजदूर " + "काम " * 40, None)])
def test_a_home_is_not_saved_when_the_day_cannot_be_kept(quote, text):
    facts, quotes, dropped = extract(Replies({"accident_date": said(quote, quote)}), art(text or f"खबर। {quote} हादसा।"))
    assert not facts and not quotes and "अलीपुर" not in json.dumps(dropped, ensure_ascii=False) and dropped["accident_date"]
