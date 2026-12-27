"""What reaches the public register, and what never may. All accidents here are placeholders."""
import csv
import json
import re
import subprocess
import sys
from fnmatch import fnmatch

import pytest

from tests.test_all import ROOT      # first: it puts scripts/ on the path
import publish

ROWS = [{"id": "x1", "url": "https://a.example/one", "publisher": "Paper A", "published": "2026-12-20"},
        {"id": "x2", "url": "https://b.example/two", "publisher": "Paper B", "published": "2026-12-21"},
        {"id": "x3", "url": "https://c.example/three", "publisher": "Paper C", "published": "2026-12-24"}]


def fact(status, *said):
    return {"status": status, "said": [{"value": v, "publisher": p} for v, p in said]}


def accident(*ids, **facts):
    rows = [r for r in ROWS if r["id"] in ids]
    return {"sources": [{"publisher": r["publisher"], "url": r["url"]} for r in rows], "facts": facts,
            "show_factory_name": False, "matches": [], "dropped_without_evidence": []}


def two(**more):
    return accident("x1", "x2", **{"accident_date": fact("agreed", ("2026-12-19", "Paper A"), ("2026-12-19", "Paper B")),
                                   "deaths": fact("disputed", ("1", "Paper A"), ("2", "Paper B")),
                                   "town": fact("consistent", ("Placeholdertown", "Paper A"), ("Placeholdercity", "Paper B")), **more})


@pytest.fixture
def site(tmp_path, monkeypatch):
    """A copy of the project's folders with one register, and a way to run the script on it."""
    for d in ("out", "data"):
        (tmp_path / d).mkdir()
    for f in ("articles.csv", "fresh.csv"):
        with open(tmp_path / "data" / f, "w", encoding="utf-8", newline="") as out:
            w = csv.DictWriter(out, list(ROWS[0])); w.writeheader(); w.writerows(ROWS if f == "articles.csv" else [])
    monkeypatch.setattr(publish, "ROOT", tmp_path)
    monkeypatch.setattr(publish.articles, "ROOT", tmp_path)

    class Site:
        review = tmp_path / "data" / "review.csv"

        def build(self, *accidents):
            for f, some in (("register", accidents), ("register_fresh", ())):
                (tmp_path / "out" / f"{f}.json").write_text(json.dumps({"accidents": some, "needs_a_person": []}), encoding="utf-8")

        def run(self):
            publish.main()
            return json.loads((tmp_path / "accidents.json").read_text(encoding="utf-8"))

        def rows(self):
            with open(self.review, encoding="utf-8-sig", newline="") as f:
                return list(csv.DictReader(f))

        def edit(self, i=0, **change):
            rows = self.rows()
            rows[i].update(change)
            with open(self.review, "w", encoding="utf-8-sig", newline="") as f:      # Excel saves it with a mark at the start
                w = csv.DictWriter(f, list(rows[0])); w.writeheader(); w.writerows(rows)
    return Site()


def test_everything_starts_on_hold(site):
    site.build(two(), accident("x3", deaths=fact("one source", ("1", "Paper C"))))
    assert site.run() == []
    assert [[r[k] for k in ("articles", "decision", "hide", "reason", "correct", "what_happened")] for r in site.rows()] == [["x1 x2", "hold", "", "", "", ""], ["x3", "hold", "", "", "", ""]]


def test_only_approved_accidents_are_published_newest_first(site):
    late = accident("x3", accident_date=fact("one source", ("2026-12-23", "Paper C")))
    site.build(two(), late)
    site.run(); site.edit(0, decision="Approve ")
    assert [len(a["sources"]) for a in site.run()] == [2]
    site.edit(1, decision="approve")
    assert [len(a["sources"]) for a in site.run()] == [1, 2]
    site.edit(1, decision="hold", reason="wrong")
    assert [len(a["sources"]) for a in site.run()] == [2] and site.rows()[1]["reason"] == "wrong"


def test_an_accident_with_no_date_is_placed_by_its_first_report(site):
    site.build(two(accident_date=fact("agreed", ("2026-12-22", "Paper A"), ("2026-12-22", "Paper B"))), accident("x3", deaths=fact("one source", ("1", "Paper C"))))
    site.run(); site.edit(0, decision="approve"); site.edit(1, decision="approve")
    out = site.run()
    assert [a["first_report"] for a in out] == ["2026-12-24", "2026-12-20"] and "accident_date" not in out[0]["facts"]


@pytest.mark.parametrize("change", [
    {"deaths": fact("disputed", ("1", "Paper A"), ("3", "Paper B"))}, {"district": fact("one source", ("Placeholder", "Paper A"))},
    {"near_town": fact("as reported", ("Somewhere", "Paper A"))}, {"deaths": fact("agreed", ("1", "Paper A"), ("2", "Paper B"))}])
def test_a_rebuild_that_changes_facts_puts_it_back_on_hold(site, change, capsys):
    site.build(two()); site.run(); site.edit(decision="approve", hide="town", reason="wrong town")
    assert len(site.run()) == 1
    site.build(two())
    assert len(site.run()) == 1                 # the same facts again: still approved
    site.build(two(**change))
    assert site.run() == [] and "x1 x2" in capsys.readouterr().out
    row = site.rows()[0]
    assert row["decision"] == "hold" and (row["hide"], row["reason"]) == ("town", "wrong town")      # your notes are kept
    assert site.run() == []                     # and running it twice does not approve it


def test_new_reports_make_it_a_new_accident_on_hold(site):
    site.build(two()); site.run(); site.edit(decision="approve"); site.run()
    site.build(accident("x1", "x2", "x3", **two()["facts"]))
    assert site.run() == [] and [r["articles"] for r in site.rows()] == ["x1 x2 x3"]


def test_statuses_and_hidden_facts(site):
    site.build(two()); site.run(); site.edit(decision="approve")
    facts = site.run()[0]["facts"]
    assert {k: v["status"] for k, v in facts.items()} == {"accident_date": "agree", "deaths": "differ", "town": "agree"}
    assert facts["deaths"]["said"] == [{"value": "1", "publisher": "Paper A"}, {"value": "2", "publisher": "Paper B"}]
    site.edit(hide="town deaths", reason="both wrong")
    facts = site.run()[0]["facts"]
    assert facts.pop("accident_date")["status"] == "agree" and facts == dict.fromkeys(("town", "deaths"), {"status": "left out", "said": []})


def test_a_correction_replaces_what_was_reported(site):
    site.build(two()); site.run(); mark = site.rows()[0]["fingerprint"]
    site.edit(decision="approve", hide="town deaths", reason="both wrong", correct="town = New Placeholder ; accident_date=2026-12-18; district=Elsewhere", what_happened="A worker fell from a roof.")
    out = site.run()[0]
    assert out["facts"] == {"accident_date": {"status": "corrected", "said": [{"value": "2026-12-18"}]}, "town": {"status": "corrected", "said": [{"value": "New Placeholder"}]},      # hidden as well: the correction is shown
                            "district": {"status": "corrected", "said": [{"value": "Elsewhere"}]}, "deaths": {"status": "left out", "said": []}}                                  # no report gave a district
    assert out["what_happened"] == "A worker fell from a roof." and publish.when(out) == "2026-12-18"
    assert (site.rows()[0]["decision"], site.rows()[0]["fingerprint"]) == ("approve", mark)
    site.build(two(deaths=fact("one source", ("3", "Paper A"))))
    assert site.run() == []
    row = site.rows()[0]
    assert row["decision"] == "hold" and row["correct"].startswith("town = New") and row["what_happened"] == "A worker fell from a roof."


def test_no_sentence_means_no_key(site):
    site.build(two()); site.run(); site.edit(decision="approve")
    assert "what_happened" not in site.run()[0]


@pytest.mark.parametrize("decision", ["approve", "hold"])       # the review file is public too, whatever the decision
@pytest.mark.parametrize("change", [{"correct": "town=Alfaworks"}, {"what_happened": "A worker fell at Alphaworks."}])
def test_a_factory_name_in_your_words_stops_everything(site, change, decision):
    site.build(two(factory_name=fact("one source", ("Alphaworks Steel", "Paper A")))); site.run(); site.edit(decision=decision, **change)
    with pytest.raises(SystemExit, match="x1 x2.*factory"):
        site.run()


@pytest.mark.parametrize("change", [{"decision": "yes"}, {"decision": ""}, {"hide": "twon", "reason": "x"}, {"hide": "town"},
    {"correct": "Durgapur"}, {"correct": "town="}, {"correct": "twon=Durgapur"}, {"correct": "town=A; town=B"}, {"correct": "town=दुर्गापुर"}, {"correct": "deaths=four"}, {"correct": "accident_date=22 December"},
    {"correct": "accident_date=2026-02-30"}, {"correct": "factory_name=Placeholder"}, {"what_happened": "The owner was careless."}, {"what_happened": "One.\nTwo."}, {"what_happened": "x" * 201}])
def test_a_mistake_in_the_review_file_stops_everything(site, change):
    site.build(two()); site.run(); site.edit(decision="approve"); before = site.run()
    site.edit(**change); text = site.review.read_bytes()
    with pytest.raises(SystemExit, match="x1 x2"):
        site.run()
    assert site.review.read_bytes() == text and json.loads((publish.ROOT / "accidents.json").read_text()) == before


def test_a_review_file_without_its_columns_stops_everything(site):
    site.build(two()); site.run()
    site.review.write_text("articles;decision;hide;reason;fingerprint\nx1 x2;approve;;;f1\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="columns"):
        site.run()


def test_a_missing_register_does_not_wipe_the_review(site):
    site.build(two()); site.run(); site.edit(decision="approve")
    (publish.ROOT / "out" / "register_fresh.json").unlink()
    with pytest.raises(SystemExit, match="register_fresh"):
        site.run()
    assert site.rows()[0]["decision"] == "approve"


def test_nothing_private_is_published(site):
    site.build(two(factory_name=fact("disputed", ("Alphaworks Steel", "Paper A"), ("Betaworks", "Paper B")), near_town=fact("as reported", ("Nearbytown", "Paper A")),
                   cause=fact("as reported", ("a wall fell", "Paper A")), site_type=fact("as reported", ("brick kiln", "Paper A")),
                   surprise=fact("agreed", ("a new field", "Paper A"))) | {"quotes": "a quote", "people": "a name"})
    site.run(); site.edit(decision="approve")
    out = site.run()
    text = json.dumps(out)
    assert out[0]["factory_names_differ"] is True
    for word in ("Alphaworks", "Betaworks", "Nearbytown", "wall", "kiln", "surprise", "new field", "quote", "a name", "near_town", "cause", "site_type"):
        assert word not in text, word
    site.edit(hide="factory_name", reason="not sure")
    assert "factory_names_differ" not in site.run()[0]


@pytest.mark.parametrize("status", ["agreed", "one source"])
def test_factory_names_that_do_not_differ_are_not_mentioned(site, status):
    site.build(two(factory_name=fact(status, ("Alphaworks", "Paper A")))); site.run(); site.edit(decision="approve")
    assert "actory" not in json.dumps(site.run())


def test_a_factory_name_inside_a_place_is_refused(site):
    site.build(two(factory_name=fact("one source", ("Placeholdertown Steel", "Paper A")))); site.run(); site.edit(decision="approve")
    with pytest.raises(SystemExit, match="town"):
        site.run()
    site.edit(hide="town", reason="it is the factory")
    assert len(site.run()) == 1


@pytest.mark.parametrize("url, name, kept", [
    ("https://a.example/town-shyam-steel-factory-gas-leak", "Sham steel", False), ("https://a.example/worker-dies-at-alpha-beta-mill", "Alpha Beta Mills", False),
    ("https://a.example/worker-dies-at-a-steel-factory", "Sham Steel", True), ("https://a.example/alpha-pradesh/worker-dies", "Alpha Beta", True)])
def test_a_link_that_spells_out_a_factory_name_is_left_out(url, name, kept):
    assert publish.names_factory(url, [name]) != kept


def test_the_real_files_keep_to_the_rules():
    allowed = {"first_report", "facts", "sources", "factory_names_differ", "accident_date", "town", "district", "deaths", "status", "said", "value", "publisher", "published", "url", "what_happened"}

    def keys(x):
        return set(x) | {k for v in x.values() for k in keys(v)} if isinstance(x, dict) else {k for v in x for k in keys(v)} if isinstance(x, list) else set()
    live = json.loads((ROOT / "accidents.json").read_text(encoding="utf-8"))
    assert keys(live) <= allowed and all(s["url"] is None or s["url"].startswith("https://") for a in live for s in a["sources"])
    with open(ROOT / "data/review.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 13 and sum(r["decision"].strip().lower() == "approve" for r in rows) == len(live)


def deployed():
    """The project's files, less those .gitignore and vercel.json leave out."""
    pattern = json.loads((ROOT / "vercel.json").read_text())["functions"]["app.py"]["excludeFiles"]
    left_out = [p.replace("**", "*") for p in pattern.strip("{}").split(",")]
    files = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    return [f for f in files if f and not any(fnmatch(f, p) for p in left_out)]


def test_the_site_works_with_only_the_files_that_are_deployed(tmp_path):
    files = deployed()
    assert {"app.py", "accidents.json", "register.html", "compare.html"} <= set(files)
    assert not [f for f in files if f.startswith(("data/", "out/", "articles/", "results/", "scripts/", "tests/"))]
    for f in files:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes((ROOT / f).read_bytes())
    code = ("from fastapi.testclient import TestClient; import app; c = TestClient(app.app); assert app.__file__.startswith(%r); "
            "print([c.get(u).status_code for u in ('/', '/register', '/accidents.json', '/data/review.csv', '/out/register.json')], len(c.get('/accidents.json').json()))" % str(tmp_path))
    run = subprocess.run([sys.executable, "-W", "ignore", "-c", code], cwd=tmp_path, capture_output=True, text=True)
    live = len(json.loads((ROOT / "accidents.json").read_text(encoding="utf-8")))
    assert run.stdout.strip() == f"[200, 200, 200, 404, 404] {live}", run.stderr


def test_the_pages_link_to_each_other():
    register, compare = ((ROOT / f).read_text(encoding="utf-8") for f in ("register.html", "compare.html"))
    assert 'href="/register"' in compare and 'href="/"' in register
    assert "Checked against the articles by a person" in register and "innerHTML" not in register + compare


def test_the_register_page_has_words_for_corrected_and_hidden_facts():
    page = (ROOT / "register.html").read_text(encoding="utf-8")
    for words in ("Corrected by a person", "Left out after checking", "Checked against the reports by a person"):
        assert words in page


@pytest.mark.parametrize("page, other", [("register.html", "/"), ("compare.html", "/register")])
def test_each_page_says_who_it_is_for_and_links_on(page, other):
    head = (ROOT / page).read_text(encoding="utf-8").split("<header>")[1].split("</header>")[0]
    assert "For sourcing teams, insurers, safety auditors and labour groups" in head and "Plantwitness puts them side by side." in head
    assert "often disagree" not in head and "Many worker deaths" not in head       # we have no numbers for either
    assert head.count(f'href="{other}"') == 2 and 'href="https://github.com/UDAYADITYA-2005/plantwitness"' in head


def test_the_readme_gives_both_results_as_they_are_saved():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Many worker deaths" not in readme and "No accuracy result" not in readme and "small" in readme
    assert "The labels are still a first draft. A person has not checked all of them yet." in readme.split("## Results")[1].split("\n## ")[0]
    assert "The labels in both files are a first draft and **must be checked by a person**" in readme and "`data/fresh.csv` holds" in readme
    for file, verdict in (("first_test", "No-go"), ("fresh_test", "Go")):
        with open(ROOT / "results" / f"{file}.csv", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        kinds, same, apart = ([r for r in rows if r["test"] == "kind"], [r for r in rows if r["expected"] == "merge"], [r for r in rows if r["expected"] == "separate"])
        counts = [f"{sum(r['right'] == 'True' for r in kinds)} of {len(kinds)}", f"{sum(r['got'] == 'merge' for r in same)} of {len(same)}", f"{sum(r['got'] == 'merge' for r in apart)} of {len(apart)}"]
        assert f"| {' | '.join([*counts, f'**{verdict}**'])} |" in readme
        for r in rows:
            if r["right"] == "False":
                assert f"`{r['item']}`" in readme and f"{float(r['p']):.1%}" in readme, r["item"]
