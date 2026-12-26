import sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import build_register, fetch, gate
from plantwitness import articles
from plantwitness.extract import extract
from plantwitness.judge import decide_same
from plantwitness.merge import groups, merge_reports
from tests.fake import fake_api


@pytest.fixture
def rows():
    rs = articles.load(need_text=False)
    for r in rs:
        r["text"] = f"placeholder {r['id']} " * 20
    return rs


def rep(pub, **facts):
    return {"publisher": pub, "url": "https://example.com/" + pub, "facts": facts}


def test_labels_file(rows):
    assert len(rows) == 15 and len({r["url"] for r in rows}) == 15
    assert all(bool(r["event_id"]) == (r["label"] == "workplace_accident") for r in rows)


def test_gate_passes_and_fails(rows):
    assert gate.run(fake_api(rows), rows)[0]
    assert gate.run(fake_api(rows, flip_kind=("a11", "a12")), rows)[0]
    assert not gate.run(fake_api(rows, flip_kind=("a11", "a12", "a13")), rows)[0]
    assert not gate.run(fake_api(rows, flip_pair=(("a01", "a02"),)), rows)[0]
    assert not gate.run(fake_api(rows, flip_pair=(("a01", "a07"),)), rows)[0]


def test_fresh_rule():
    rs = articles.load(False, "data/fresh.csv")
    for r in rs:
        r["text"] = f"placeholder {r['id']} " * 20
    assert not {r["url"] for r in rs} & {r["url"] for r in articles.load(False)}
    assert gate.run(fake_api(rs), rs, fresh=True)[0]
    assert not gate.run(fake_api(rs, flip_pair=(("b01", "b02"),)), rs, fresh=True)[0]    # real pair marked separate
    assert not gate.run(fake_api(rs, flip_pair=(("b01", "b06"),)), rs, fresh=True)[0]    # wrong merge


def test_a_person_settles_only_unsure_pairs(rows, monkeypatch):
    pair = frozenset(("a01", "a02"))
    real = build_register.same_event
    monkeypatch.setattr(build_register, "same_event", lambda api, a, b: {"p": 0.75, "action": "review"} if {a["id"], b["id"]} == pair else real(api, a, b))
    waiting = build_register.build(fake_api(rows), rows)
    assert len(waiting["accidents"]) == 9 and len(waiting["needs_a_person"]) == 1
    yes = build_register.build(fake_api(rows), rows, decided={pair: True})
    assert len(yes["accidents"]) == 8 and not yes["needs_a_person"]
    assert {"probability": 0.75, "decided_by": "person"} in [m for a in yes["accidents"] for m in a["matches"]]
    no = build_register.build(fake_api(rows), rows, decided={pair: False, frozenset(("a03", "a04")): False})
    assert len(no["accidents"]) == 9 and not no["needs_a_person"]    # Prism was sure about a03 and a04, so that stands


def test_unsure_pairs_go_to_a_person():
    assert [decide_same(p) for p in (0.8, 0.79, 0.21, 0.2)] == ["merge", "review", "review", "separate"]


def test_fact_without_real_evidence_is_dropped(rows):
    facts, _, dropped = extract(fake_api(rows), rows[0])
    assert facts == {"town": "placeholder"} and list(dropped) == ["factory_name"]


def test_cut_off_replies(rows):
    assert extract(fake_api(rows, broken_replies=2), rows[0])[0] == {"town": "placeholder"}      # a later try works
    out = build_register.build(fake_api(rows, broken_replies=15), rows)                          # every try fails for the first article
    assert len(out["accidents"]) == 8
    assert [r["why"] for r in out["needs_a_person"]] == ["could not read the facts from this article"]


def test_factory_name_needs_two_publishers_who_agree():
    clash = merge_reports([rep("A", factory_name="Alpha Steel Factory"), rep("B", factory_name="Example Sariya Factory")])
    assert clash["facts"]["factory_name"]["status"] == "disputed" and not clash["show_factory_name"]
    assert not merge_reports([rep("A", factory_name="Alpha Steel"), rep("B")])["show_factory_name"]
    assert not merge_reports([rep("A", factory_name="Alpha Steel"), rep("A", factory_name="Alpha Steel")])["show_factory_name"]
    assert merge_reports([rep("A", factory_name="Examples Steel Factory"), rep("B", factory_name="Example Sariya")])["show_factory_name"]
    assert not merge_reports([rep("A", factory_name="Alpha Steel"), rep("B", factory_name="Alfha Stel")])["show_factory_name"]   # not close enough: a person decides


@pytest.mark.parametrize("a, b", [("Rampur", "Raipur"), ("Udaipur", "Jaipur"), ("Raigad", "Raigarh"), ("Sitapur", "Sultanpur"), ("Chandpur", "Chandrapur"),
                                  ("Hamirpur", "Hajipur"), ("Jaipur", "Jabalpur"), ("Una", "Unnao"), ("Patna", "Patan"), ("Amb", "Kala Amb")])
def test_different_places_with_similar_names_do_not_agree(a, b):
    for field in ("town", "district"):
        assert merge_reports([rep("A", **{field: a}), rep("B", **{field: b})])["facts"][field]["status"] == "disputed"


@pytest.mark.parametrize("a, b", [("Navalpuri", "Nabalpuri"), ("Devasara", "Debsra"), ("Devasara", "Devsra"), ("Mahewaganj", "Mahevaganj"), ("Sirmaur", "Sirmaor"),
                                  ("Kandhamal", "Kandamal"), ("Kala Amb", "Kalamb"), ("Paschim Bardhaman", "Pashchim Bardhaman"), ("Bijnor", "Bijnaur")])
def test_one_place_spelled_two_ways_still_agrees(a, b):
    for field in ("town", "district"):
        assert merge_reports([rep("A", **{field: a}), rep("B", **{field: b})])["facts"][field]["status"] == "agreed"


@pytest.mark.parametrize("a, b, shown", [("Shiv Industries", "Shiva Plywood", False), ("Teja Steel", "Tejas Steel", False), ("Surya Steel", "Shurya Steel", True), ("Alpha Textile Park ma", "Alpha Textile Park", True)])
def test_similar_factory_names_are_not_the_same_name(a, b, shown):
    assert merge_reports([rep("A", factory_name=a), rep("B", factory_name=b)])["show_factory_name"] == shown


def test_deaths_must_match_exactly():
    assert merge_reports([rep("A", deaths="1"), rep("B", deaths="2")])["facts"]["deaths"]["status"] == "disputed"


def test_groups_join_chains():
    assert sorted(map(sorted, groups("abcd", [("a", "b"), ("b", "c")]))) == [["a", "b", "c"], ["d"]]


def test_register(rows):
    for cut in (None, 0.5):
        out = build_register.build(fake_api(rows), rows, cut)
        assert len(out["accidents"]) == 8 and sorted(len(a["sources"]) for a in out["accidents"])[-2:] == [2, 2]


def test_article_text():
    body = "मशीन की चपेट में आने से कर्मचारी की मौत हो गई। " * 5
    ld = '<script type="application/ld+json">{"@graph":[{"articleBody":"%s"}]}</script><p>short menu</p>' % body
    assert fetch.article_text(ld) == body.strip()
    assert fetch.article_text(f"<style>p{{}}</style><p>{body}</p><p>{body}</p><script>var p='<p>x'</script>") == body.strip()


def test_fetch_obeys_robots(tmp_path, monkeypatch, capsys):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    asked = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            body = "User-agent: *\nDisallow: /private/" if self.path == "/robots.txt" else "<p>" + "मशीन हादसे की खबर। " * 20 + "</p>"
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    (tmp_path / "data").mkdir()
    (tmp_path / "data/articles.csv").write_text(f"id,url\nx1,{base}/ok\nx2,{base}/private/no\n", encoding="utf-8")
    monkeypatch.setattr(fetch, "ROOT", tmp_path); monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    fetch.main(); srv.shutdown()
    assert "/private/no" not in asked
    assert (tmp_path / "articles/x1.txt").read_text(encoding="utf-8").startswith("मशीन")
    assert (tmp_path / "articles/x2.txt").read_text() == ""
