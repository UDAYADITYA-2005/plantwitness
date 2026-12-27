"""The Compare page, with the fake API. Nothing here says how accurate the answers are."""
import json
import threading
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

import app as site
from plantwitness.sarvam import BadReply, Sarvam
from tests.fake import fake_api

A, B, C = ("placeholder one " * 20).strip(), ("placeholder two " * 20).strip(), ("placeholder three " * 20).strip()
ROWS = [{"id": i, "text": t, "event_id": e, "label": "workplace_accident"} for i, t, e in (("a", A, "e1"), ("b", B, "e1"), ("c", C, "e2"))]


@pytest.fixture
def client(monkeypatch):
    site.counts.clear()
    api = fake_api(ROWS)
    monkeypatch.setattr(site, "get_api", lambda: api)
    return TestClient(site.app)


def body(a=A, b=B, **more):
    def one(t):
        return {"text": t, "published": "2026-12-26", "language": "hi-IN", **more}
    return {"a": one(a), "b": one(b)}


def send(client, *args, **kw):
    r = client.post("/api/compare", json=body(*args), **kw)
    return r, [json.loads(x) for x in r.text.splitlines()]


def facts(monkeypatch, a, b):
    """The table when each report gives these facts: {field: (value, quote)}."""
    def fake_extract(api, article):
        got = a if article["text"] == A else b
        out = {k: v[0] for k, v in got.items()}
        if out.get("factory_name", "").startswith("सूर्या"):      # as extract does: a name goes by sound
            out["factory_name"] = api.transliterate(out["factory_name"], article["language"]).strip()
        return out, {k: v[1] for k, v in got.items()}, {}
    monkeypatch.setattr(site, "extract", fake_extract)


def rows_of(lines):
    return {r["field"]: r for r in lines[1]["rows"]}


def test_same_accident_gives_the_match_then_the_facts(client):
    r, lines = send(client)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert [x["type"] for x in lines] == ["match", "facts"] and lines[1]["heading"] == "What each report says"
    assert lines[0] == {"type": "match", "action": "merge", "p": 0.95, "same_at": 0.8, "different_at": 0.2}
    assert list(rows_of(lines)) == ["accident_date", "place", "deaths", "factory_name"]


def unsure(monkeypatch, p=0.5):
    class Unsure:
        def decide(self, state, questions):
            return {"same_event": type("Answer", (), {"noul": p})}

        def transliterate(self, name, language):
            return "Surya Steel"
    monkeypatch.setattr(site, "get_api", Unsure)


def test_no_facts_are_read_for_different_accidents(client, monkeypatch):
    monkeypatch.setattr(site, "extract", lambda *a: pytest.fail("facts were read"))
    _, lines = send(client, A, C)
    assert [(x["type"], x["action"], x["p"]) for x in lines] == [("match", "separate", 0.05)]


@pytest.mark.parametrize("p", [0.21, 0.5, 0.799])
def test_an_unsure_pair_gets_a_table_that_says_it_is_not_merged(client, monkeypatch, p):
    unsure(monkeypatch, p)
    facts(monkeypatch, {"accident_date": ("2026-12-25", "on Friday"), "deaths": ("1", "one died")}, {"accident_date": ("2026-12-24", "on Thursday")})
    _, lines = send(client)
    assert lines[0]["action"] == "review" and lines[1]["heading"] == "Not merged. Here is what each report says"
    assert [r["mark"] for r in lines[1]["rows"]] == ["differ", "none", "one", "none"]


@pytest.mark.parametrize("other, words", [("Gamma Works", "The two names differ"), ("Surya Steel", "The two names match"), (None, "Name reported by one source")])
def test_an_unsure_pair_never_shows_a_factory_name(client, monkeypatch, other, words):
    unsure(monkeypatch)
    facts(monkeypatch, {"factory_name": ("सूर्या स्टील", "सूर्या स्टील में"), "accident_date": ("2026-12-25", "सूर्या स्टील में शुक्रवार को")},
          {"factory_name": (other, f"at {other}"), "deaths": ("1", f"one died at {other}")} if other else {})
    r, lines = send(client)
    assert rows_of(lines)["factory_name"]["status"] == words
    assert not any(w in r.text for w in ("Surya", "सूर्या", "Gamma"))


def test_match_goes_out_before_the_facts_are_read(monkeypatch):
    read = []
    monkeypatch.setattr(site, "extract", lambda api, r: read.append(1) or ({}, {}, {}))
    stream = site.answer(None, {"action": "merge", "p": 0.9}, {"language": "hi-IN"}, {"language": "hi-IN"})
    assert json.loads(next(stream))["type"] == "match" and not read
    assert json.loads(next(stream))["type"] == "facts" and len(read) == 2


def test_both_reports_are_read_at_the_same_time(client, monkeypatch):
    both = threading.Barrier(2, timeout=5)      # breaks, and fails the read, if they go one after the other
    monkeypatch.setattr(site, "extract", lambda api, r: both.wait() and None or ({}, {}, {}))
    assert send(client)[1][1]["type"] == "facts"


def test_table_marks_and_leaves_out_the_cause(client, monkeypatch):
    facts(monkeypatch,
          {"accident_date": ("2026-12-25", "on Friday"), "town": ("Rampur Village", "in Rampur Village"), "near_town": ("Chandpur", "near Chandpur"),
           "deaths": ("1", None), "cause": ("a wall fell", "SECRETCAUSE"), "site_type": ("mill", "SECRETSITE")},
          {"accident_date": ("2026-12-24", "on Thursday"), "town": ("Chandpur", "in Chandpur"), "cause": ("a belt broke", "SECRETCAUSE")})
    r, lines = send(client)
    rows = rows_of(lines)
    assert [rows[k]["mark"] for k in rows] == ["differ", "agree", "one", "none"]
    assert rows["deaths"]["status"] == "Only in report A" and rows["deaths"]["cells"][1] == []
    assert rows["deaths"]["cells"][0] == [{"label": "", "value": "1", "quote": None}]
    assert [c["value"] for c in rows["place"]["cells"][0]] == ["Rampur Village", "Chandpur"]     # the nearby town explains the match
    assert rows["accident_date"]["cells"][1][0]["quote"] == "on Thursday"
    assert not any(w in r.text for w in ("SECRET", "wall", "belt", "mill", "cause"))


def test_place_kinds_that_cannot_be_compared(client, monkeypatch):
    facts(monkeypatch, {"town": ("Rampur", "in Rampur")}, {"district": ("Bijnor", "Bijnor:")})
    assert rows_of(send(client)[1])["place"]["mark"] == "unclear"
    facts(monkeypatch, {"town": ("Rampur", "x"), "district": ("Bijnor", "x")}, {"town": ("Rampur", "x"), "district": ("Hapur", "x")})
    assert rows_of(send(client)[1])["place"]["mark"] == "differ"


def test_a_nearby_town_that_explains_nothing_is_left_out(client, monkeypatch):
    facts(monkeypatch, {"town": ("Rampur", "x"), "near_town": ("Jelar", "x")}, {"town": ("Rampur", "x")})
    r, lines = send(client)
    assert "Jelar" not in r.text and rows_of(lines)["place"]["mark"] == "agree"


def test_the_page_labels_its_example(client):
    page = client.get("/").text
    assert page.count("Example text, not real news") == 2 and client.get("/docs").status_code == 404


def test_a_quote_that_blames_someone_is_withheld(client, monkeypatch):
    facts(monkeypatch, {"deaths": ("1", "died because of negligence")}, {"deaths": ("1", "one died")})
    r, lines = send(client)
    assert "negligence" not in r.text and rows_of(lines)["deaths"]["mark"] == "agree"


@pytest.mark.parametrize("other, words", [({"factory_name": ("Gamma Works", "at Gamma Works")}, "Name disputed"), ({}, "Name reported by one source")])
def test_a_name_that_is_not_agreed_is_never_sent(client, monkeypatch, other, words):
    api = site.get_api()
    monkeypatch.setattr(api, "transliterate", lambda name, language: "Surya Steel ")
    facts(monkeypatch, {"factory_name": ("सूर्या स्टील", "सूर्या स्टील में"), "accident_date": ("2026-12-25", "सूर्या स्टील में शुक्रवार को")},
          {**other, "deaths": ("1", "one died at Gamma Works" if other else "one died")})
    r, lines = send(client)
    assert rows_of(lines)["factory_name"]["status"] == words
    assert not any(w in r.text for w in ("Surya", "सूर्या", "Gamma"))
    assert "शुक्रवार" in rows_of(lines)["accident_date"]["cells"][0][0]["quote"]


def test_an_agreed_name_is_shown(client, monkeypatch):
    one = {"factory_name": ("Alpha Works", "at Alpha Works")}
    facts(monkeypatch, one, one)
    row = rows_of(send(client)[1])["factory_name"]
    assert row["mark"] == "agree" and row["cells"][0] == [{"label": "", "value": "Alpha Works", "quote": "at Alpha Works"}]


@pytest.mark.parametrize("change, says", [
    ({"text": "क" * 8001}, "8,000"), ({"text": "  \n "}, "paste the text"),
    ({"published": "SECRET"}, "date"), ({"language": "SECRET"}, "language")])
def test_bad_input_is_refused_without_repeating_it(client, change, says):
    r = client.post("/api/compare", json=body(**change))
    assert r.status_code == 422 and says in r.json()["error"] and "Report A" in r.json()["error"]
    assert "SECRET" not in r.text and "ककक" not in r.text and not site.counts      # and it costs no comparison


def test_8000_characters_are_accepted():
    assert len(site.Report(text="क" * 8000, published="2026-12-26", language="hi-IN").text) == 8000


def test_ten_a_day_for_each_visitor(client, monkeypatch):
    one, two = {"x-forwarded-for": "192.0.2.1"}, {"x-forwarded-for": "192.0.2.2"}
    assert [send(client, A, C, headers=one)[0].status_code for _ in range(11)] == [200] * 10 + [429]
    assert "10 comparisons" in client.post("/api/compare", json=body(), headers=one).json()["error"]
    assert send(client, A, C, headers=two)[0].status_code == 200
    monkeypatch.setattr(site, "today", lambda: date(2100, 1, 1))
    assert send(client, A, C, headers=one)[0].status_code == 200


@pytest.mark.parametrize("status, says", [(403, "switched off"), (402, "switched off"), (503, "not answering")])
def test_sarvam_failing_before_the_match(client, monkeypatch, capfd, caplog, status, says):
    monkeypatch.setattr("plantwitness.sarvam.WAITS", (None,))
    echo = httpx.MockTransport(lambda req: httpx.Response(status, json={"error": req.content.decode()}))     # an error that repeats the text
    monkeypatch.setattr(site, "get_api", lambda: Sarvam("fake", transport=echo))
    r = client.post("/api/compare", json=body())
    seen = capfd.readouterr()
    assert r.status_code == 503 and says in r.json()["error"]
    assert "placeholder" not in r.text + seen.out + seen.err + caplog.text


def test_no_key(client, monkeypatch):
    monkeypatch.undo()
    site.get_api.cache_clear()
    monkeypatch.setattr(site, "load_key", lambda: None)
    r = client.post("/api/compare", json=body())
    assert r.status_code == 503 and "switched off" in r.json()["error"]


@pytest.mark.parametrize("error, says", [(BadReply("placeholder"), "could not be used"), (httpx.ReadTimeout("placeholder"), "not answering")])
def test_sarvam_failing_after_the_match(client, monkeypatch, capfd, error, says):
    def fail(api, article):
        if article["text"] == B:
            raise error
        return {}, {}, {}
    monkeypatch.setattr(site, "extract", fail)
    r, lines = send(client)
    seen = capfd.readouterr()
    assert lines[0]["action"] == "merge" and lines[1]["type"] == "error"
    assert "from Report B." in lines[1]["error"] and says in lines[1]["error"]
    assert "placeholder" not in r.text + seen.out + seen.err


def test_vercel_runs_in_mumbai():
    assert json.loads((site.Path(site.__file__).with_name("vercel.json")).read_text())["regions"] == ["bom1"]


def translator(monkeypatch, reply):
    """An API that says both reports match, and sends each translation request to reply(body)."""
    asked = []

    def handler(req):
        sent = json.loads(req.content)
        if req.url.path.endswith("/systemone"):
            return httpx.Response(200, json={"model": "sarvam-prism", "answers": {"same_event": {"type": "noul", "noul": 0.95}}, "usage": {"input_tokens": 1, "output_tokens": 0}})
        if req.url.path.endswith("/transliterate"):
            return httpx.Response(200, json={"request_id": "x", "transliterated_text": "Surya Steel", "source_language_code": "hi-IN"})
        assert req.url.path.endswith("/translate")
        asked.append(sent)
        return reply(sent)
    api = Sarvam("fake", transport=httpx.MockTransport(handler))
    monkeypatch.setattr(site, "get_api", lambda: api)
    return asked


def in_english(sent):
    return httpx.Response(200, json={"request_id": "x", "translated_text": "ENGLISH", "source_language_code": sent["source_language_code"]})


def test_quotes_are_translated_after_the_table_is_sent(client, monkeypatch):
    asked = translator(monkeypatch, in_english)
    facts(monkeypatch, {"accident_date": ("2026-12-25", "शुक्रवार सुबह"), "town": ("Chandpur", "चांदपुर की सूर्या स्टील में"), "district": ("Bijnor", "चांदपुर की सूर्या स्टील में"),
                        "deaths": ("1", "लापरवाही से मौत"), "factory_name": ("सूर्या स्टील", "सूर्या स्टील में हादसा")},
          {"deaths": ("1", "one worker died"), "town": ("Chandpur", None)})
    _, lines = send(client)
    assert [x["type"] for x in lines] == ["match", "facts", "facts"] and lines[1]["translating"] is True and "translating" not in lines[2]
    assert "ENGLISH" not in json.dumps(lines[1])
    assert sorted(x["input"] for x in asked) == ["चांदपुर की […] में", "शुक्रवार सुबह"]      # each once, masked. Not the blame, the English one or the hidden name
    assert all((x["model"], x["source_language_code"], x["target_language_code"]) == ("sarvam-translate:v1", "hi-IN", "en-IN") for x in asked)
    rows = {r["field"]: r for r in lines[2]["rows"]}
    assert rows["accident_date"]["cells"][0][0] == {"label": "", "value": "2026-12-25", "quote": "शुक्रवार सुबह", "english": "ENGLISH"}
    assert [p.get("english") for p in rows["place"]["cells"][0]] == ["ENGLISH", "ENGLISH"]
    assert "english" not in rows["deaths"]["cells"][0][0] and "english" not in rows["deaths"]["cells"][1][0]


@pytest.mark.parametrize("reply", [lambda sent: httpx.Response(400, json={"error": {"message": sent["input"]}}),
                                   lambda sent: httpx.Response(200, json={"request_id": "x", "translated_text": sent["input"], "source_language_code": "hi-IN"})])
def test_a_failed_translation_keeps_the_original(client, monkeypatch, capfd, reply):
    translator(monkeypatch, reply)
    facts(monkeypatch, {"accident_date": ("2026-12-25", "शुक्रवार सुबह")}, {})
    _, lines = send(client)
    cell = lines[-1]["rows"][0]["cells"][0][0]
    assert cell["quote"] == "शुक्रवार सुबह" and cell["english"] == "" and lines[-1]["type"] == "facts"
    said = capfd.readouterr()
    assert "शुक्रवार" not in said.out + said.err


def test_the_page_labels_a_translation(client):
    page = client.get("/").text
    assert "Translated by Sarvam" in page and "Translation not available" in page and "Names may be spelled differently in translations." in page
