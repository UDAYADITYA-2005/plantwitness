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
        self.replies, self.asked = list(replies), []

    def chat_json(self, system, user, schema):
        self.asked.append(schema["required"])
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def said(value, evidence):
    return {"value": value, "evidence": evidence}


def art(text, published="2026-12-09"):
    return {"id": "t1", "text": text, "published": published}


def test_broken_field_is_asked_for_once_more():
    text = "फैक्टरी में एक श्रमिक की मौत"
    broken = {"deaths": said("evidence", "")}          # what the model really sent for a03
    api = Replies(broken, {"deaths": said("1", "एक श्रमिक की मौत")})
    facts, quotes, dropped = extract(api, art(text))
    assert facts == {"deaths": "1"} and quotes == {"deaths": "एक श्रमिक की मौत"} and not dropped
    assert api.asked[1] == ["deaths"]
    reworded = {"deaths": said("1", "श्रमिक मारा गया")}  # still not in the article: the rule holds
    facts, quotes, dropped = extract(Replies(reworded, reworded), art(text))
    assert not facts and not quotes and list(dropped) == ["deaths"]
    facts, _, dropped = extract(Replies({**broken, "site_type": said("factory", "फैक्टरी")}, BadReply("x")), art(text))
    assert facts == {"site_type": "factory"} and list(dropped) == ["deaths"]     # a failed second try loses nothing


def test_quotes_stay_out_of_the_register():
    rows = articles.load(need_text=False)
    for r in rows:
        r["text"] = f"placeholder {r['id']} " * 20
    register = json.dumps(build_register.build(fake_api(rows), rows), ensure_ascii=False)
    assert "placeholder" not in register and "quote" not in register
    evidence = build_register.evidence(rows)
    assert evidence["a01"]["facts"]["town"] == {"value": "Testtown", "quote": rows[0]["text"][:20]}
    assert evidence["a01"]["rejected"]["factory_name"]["reason"] == "quote is not in the article"
    assert "a11" not in evidence        # not a workplace accident, so no facts were read


def test_two_papers_factory_name_stays_disputed():
    r = merge_reports([rep("Amar Ujala", factory_name="Northgate Sariya Factory"), rep("Bhaskar Digital", factory_name="Blue River Sariya Factory")])
    assert r["facts"]["factory_name"]["status"] == "disputed" and not r["show_factory_name"]


def test_no_injuries_mentioned_is_not_a_dropped_fact():
    text = "फैक्टरी में हादसा, तीन घायल। कोई घायल नहीं"
    for blank in (said("", ""), said("0", "")):
        assert extract(Replies({"injuries": blank}), art(text)) == ({}, {}, {})
    broken = {"injuries": said("evidence", "")}
    assert extract(Replies(broken, broken), art(text)) == ({}, {}, {})
    invented = {"injuries": said("3", "")}
    assert list(extract(Replies(invented, invented), art(text))[2]) == ["injuries"]
    assert extract(Replies({"injuries": said("0", "कोई घायल नहीं")}), art(text))[0] == {"injuries": "0"}


def test_values_are_written_in_english_letters():
    text = "महेवागंज की फैक्टरी में हादसा"
    api = Replies({"town": said("महेवागंज", "महेवागंज"), "site_type": said("factory", "फैक्टरी")}, {"town": "Mahewaganj"})
    facts, quotes, dropped = extract(api, art(text))
    assert facts == {"town": "Mahewaganj", "site_type": "factory"} and quotes["town"] == "महेवागंज" and not dropped
    assert api.asked[1] == ["town"]
    town = merge_reports([rep("A", town="Mahewaganj"), rep("B", town=facts["town"])])["facts"]["town"]
    assert town["status"] == "agreed"
    for bad in ({"town": "महेwaganj"}, {}, BadReply("x")):
        facts, quotes, dropped = extract(Replies({"town": said("महेवागंज", "महेवागंज")}, bad), art(text))
        assert not facts and not quotes and dropped["town"]["reason"] == "not in English letters"


def test_a_road_is_not_a_district():
    text = "चांदपुर-नूरपुर रोड पर हादसा। जिला सिरमौर के अधिकारी"
    for quote in ("चांदपुर-नूरपुर", "चांदपुर", "चांदपुर-नूरपुर रोड"):
        facts, _, dropped = extract(Replies({"district": said("Chandpur", quote)}), art(text))
        assert not facts and dropped["district"]["reason"] == "a road, not a district"
    for quote in ("सिरमौर", "जिला सिरमौर"):
        assert extract(Replies({"district": said("Sirmaur", quote)}), art(text))[0] == {"district": "Sirmaur"}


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
                         ("near_town", "मेरठ"), ("district", "कैंट थाना क्षेत्र"), ("near_town", "नूरपुर रोड")]:
        facts, quotes, dropped = extract(Replies({field: said("X", quote)}), art(text))
        assert not facts and not quotes and list(dropped) == [field], (field, quote)
    assert extract(Replies({"district": said("Bijnor", "बिजनौर")}), art(text))[0] == {"district": "Bijnor"}   # also named elsewhere


def test_model_never_sees_the_published_date():
    class Watch(Replies):
        def chat_json(self, system, user, schema):
            assert "2026" not in system + user      # it quoted this line as evidence for the date
            return super().chat_json(system, user, schema)
    extract(Watch({}), art("फैक्टरी में हादसा"))
