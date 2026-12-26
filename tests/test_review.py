"""The page a person reads before approving. It holds quotes, so it must stay in out/."""
import json
import re
import subprocess

from tests.test_all import ROOT      # first: it puts scripts/ on the path
import publish
import review
from tests.test_publish import fact, site, two      # noqa: F401  (site is a fixture)


def evidence(quote):
    return {"url": "x", "facts": {"deaths": {"value": "1", "quote": quote}, "town": {"value": "Placeholdertown", "quote": None}},
            "rejected": {"district": {"value": "Elsewhere", "quote": "near a hospital", "reason": "not the place"}}}


def write(site, quote="one died", problems=None):
    site.build(two()); site.run()
    out = publish.ROOT / "out"
    (out / "evidence.json").write_text(json.dumps({"x1": evidence(quote), "x2": evidence("two died")}), encoding="utf-8")
    (out / "evidence_fresh.json").write_text("{}", encoding="utf-8")
    if problems:
        (out / "problems.json").write_text(json.dumps({"x1 x2": problems}), encoding="utf-8")
    review.main()
    return (out / "review.html").read_text(encoding="utf-8")


def test_each_fact_is_beside_its_quote_with_links_and_problems(site, monkeypatch):
    monkeypatch.setattr(review, "ROOT", publish.ROOT)
    site.build(two()); site.run()
    page = write(site, problems={"fingerprint": site.rows()[0]["fingerprint"], "found": ["The town is wrong."]})
    for text in ("one died", "two died", "No quote was saved", "near a hospital", "not the place", 'href="https://a.example/one"', "The town is wrong.", "x1 x2", "Paper A", "Not found"):
        assert text in page, text
    assert "older facts" not in page
    assert not re.search(r"recommend|should (approve|hold)|suggest", page, re.I)


def test_quotes_cannot_become_html_and_old_notes_say_so(site, monkeypatch):
    monkeypatch.setattr(review, "ROOT", publish.ROOT)
    page = write(site, quote="<script>x</script>", problems={"fingerprint": "f0", "found": ["Old note."]})
    assert "<script>x" not in page and "&lt;script&gt;" in page and "older facts" in page


def test_the_review_page_can_never_be_committed():
    for f in ("out/review.html", "out/problems.json"):
        assert subprocess.run(["git", "check-ignore", "-q", f], cwd=ROOT).returncode == 0
        assert not subprocess.run(["git", "log", "--all", "--oneline", "--", f], cwd=ROOT, capture_output=True, text=True).stdout
