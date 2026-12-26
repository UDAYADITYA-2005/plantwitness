"""One test per way the facts went wrong in the first live register."""
import json
from tests.test_all import rep      # first: it puts scripts/ on the path
import build_register
from plantwitness import articles
from plantwitness.extract import extract
from plantwitness.merge import merge_reports
from plantwitness.sarvam import BadReply
from tests.fake import fake_api


class Replies:
    """Stands in for the model: gives these replies in order and remembers what was asked."""
    def __init__(self, *replies):
        self.replies, self.asked, self.prompts = list(replies), [], []

    def chat_json(self, system, user, schema):
        self.asked.append(schema["required"])
        self.prompts.append(system)
        first = len(self.asked) == 1
        r = {}                          # nothing to say
        for i, x in enumerate(self.replies):
            if first or isinstance(x, Exception) or set(x) & set(schema["required"]) or not x:
                r = self.replies.pop(i)
                break
        if isinstance(r, Exception):
            raise r
        return r

    def transliterate(self, name, language):
        assert language == "hi-IN"
        return {"महेवागंज": "Mahewaganj", "सिरमौर": "Sirmaur", "बिजनौर": "Bijnor", "चांदपुर": "Chandpur"}.get(name, name)


def said(value, evidence):
    return {"value": value, "evidence": evidence}


def art(text, published="2026-12-09"):
    return {"id": "t1", "text": text, "published": published, "language": "hi-IN"}


def test_broken_field_is_asked_for_once_more():
    text = "मंगलवार को फैक्टरी में एक श्रमिक की मौत"
    broken = {"deaths": said("evidence", "")}          # what the model really sent for a03
    api = Replies(broken, {"deaths": said("1", "एक श्रमिक की मौत")})
    facts, quotes, dropped = extract(api, art(text))
    assert facts == {"deaths": "1"} and quotes == {"deaths": "एक श्रमिक की मौत"} and not dropped
    assert sorted(api.asked[1:]) == [["accident_date"], ["deaths"]]        # one field at a time; a missing day is worth a second look
    reworded = {"deaths": said("1", "श्रमिक मारा गया")}  # still not in the article: the rule holds
    facts, quotes, dropped = extract(Replies(reworded, reworded), art(text))
    assert not facts and not quotes and list(dropped) == ["deaths"]
    facts, _, dropped = extract(Replies({**broken, "site_type": said("factory", "फैक्टरी")}, BadReply("x"), BadReply("x")), art(text))
    assert facts == {"site_type": "factory"} and list(dropped) == ["deaths"]     # a failed second try loses nothing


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
    api = Replies({"town": said("महेवागंज", "महेवागंज की"), "cause": said("दीवार गिर गई", "दीवार गिर गई")}, {"cause": "wall collapsed"})
    facts, quotes, dropped = extract(api, art(text))
    assert facts == {"town": "Mahewaganj", "cause": "wall collapsed"} and quotes["town"] == "महेवागंज की" and not dropped
    assert api.asked[-1] == ["cause"]        # names never go to the chat model, which made up a different place
    town = merge_reports([rep("A", town="Mahewaganj"), rep("B", town=facts["town"])])["facts"]["town"]
    assert town["status"] == "agreed"
    for bad in ({"cause": "दीवार collapsed"}, {}, BadReply("x")):
        facts, quotes, dropped = extract(Replies({"cause": said("दीवार गिर गई", "दीवार गिर गई")}, *([bad] * 3)), art(text))
        assert not facts and not quotes and dropped["cause"]["reason"] == "not in English letters"


def test_a_name_must_itself_be_in_its_quote():
    text = "महेवागंज में हादसा"
    invented = {"town": said("Mahamaya Ganj", "महेवागंज में")}       # what the model really sent for a04
    api = Replies(invented, {"town": said("महेवागंज", "महेवागंज में")})
    assert extract(api, art(text))[0] == {"town": "Mahewaganj"} and "the name is not in its quote" in " ".join(api.prompts)
    assert list(extract(Replies(invented, invented), art(text))[2]) == ["town"]
    tamil = "புளியமரத்துப்பாளையத்தில்"          # Tamil adds an ending to the name
    from plantwitness.extract import check
    assert check("town", said("புளியமரத்துப்பாளையம்", tamil), tamil)[2] is None


def test_second_try_for_a_missing_day():
    got = extract(Replies({}, {"accident_date": said("शुक्रवार", "शुक्रवार को")}), art("शुक्रवार को हादसा", "2026-12-26"))
    assert got[0] == {"accident_date": "2026-12-25"} and not got[2]


def test_a_refused_home_is_not_saved_anywhere():
    text = "हादसा। मृतक ग्राम रामपुर के निवासी थे।"
    home = {"town": said("रामपुर", "रामपुर")}
    dropped = extract(Replies(home, home), art(text))[2]
    assert "town" in dropped and "रामपुर" not in json.dumps(dropped, ensure_ascii=False)
    text = "ग्राम रामपुर निवासी मजदूर की मौत हो गई"
    api = Replies({"deaths": said("1", text)}, {"deaths": said("1", "मजदूर की मौत")})
    assert extract(api, art(text))[1] == {"deaths": "मजदूर की मौत"}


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


def test_retry_for_a_missing_day_points_to_the_day_words():
    text = "फैक्टरी में मंगलवार की रात हादसा हुआ। वह घर से निकला था"
    api = Replies({}, {"accident_date": said("मंगलवार", "मंगलवार की रात")})
    assert extract(api, art(text))[0] == {"accident_date": "2026-12-08"} and "मंगलवार की रात" in " ".join(api.prompts)
    silent = Replies({}, {})
    extract(silent, art("फैक्टरी से निकला, हादसा हुआ"))
    assert ["accident_date"] not in silent.asked        # a06: no day in the article, so nothing to ask


def test_death_quote_must_speak_of_a_death():
    text = "एक गरीब मजदूर की संदिग्ध हालत में मौत हो गई।"
    short = {"deaths": said("1", "एक गरीब मजदूर की")}
    assert extract(Replies(short, short), art(text))[2]["deaths"]["reason"] == "the quote does not mention a death"


def test_quotes_may_have_forty_words_and_no_more():
    for words, kept in ((40, True), (41, False)):
        text = " ".join(["मौत"] + ["हादसा"] * (words - 1))
        reply = {"deaths": said("1", text)}
        facts, _, dropped = extract(Replies(reply, reply), art(text))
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
        facts, _, dropped = extract(Replies(reply, reply), art(quote))
        assert not facts and dropped["cause"]["reason"] == "it says who was at fault, not what happened", quote
    text = "दीवार गिर गई"
    blaming = extract(Replies({"cause": said(text, text)}, {"cause": "wall fell due to the owner's negligence"}), art(text))
    assert not blaming[0] and blaming[2]["cause"]["reason"] == "it says who was at fault, not what happened"


def test_cause_calls_the_person_a_worker():
    text = "मिट्टी गिर गई"
    for written, kept in [("soil collapsed on top of it", "soil collapsed on top of a worker"), ("a wall fell on him", "a wall fell on a worker"),
                          ("the labourer was crushed by a roller", "a worker was crushed by a roller"), ("chain slipped", "chain slipped")]:
        assert extract(Replies({"cause": said(text, text)}, {"cause": written}), art(text))[0] == {"cause": kept}
    assert "cause" in extract(Replies({"cause": said(text, text)}, {"cause": "it broke"}), art(text))[2]
