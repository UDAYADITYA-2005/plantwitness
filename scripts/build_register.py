#!/usr/bin/env python3
"""The full pipeline: articles in, one record per accident out, in out/register.json.

It never uses the labels in data/articles.csv. When Prism is unsure about a pair, your answer in
data/decisions.csv settles it, and the record says a person decided. Add --mock to test without a key,
or --fresh to run on data/fresh.csv instead.
"""
import argparse, itertools, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from plantwitness import articles
from plantwitness.extract import extract
from plantwitness.judge import classify, same_event
from plantwitness.merge import groups, merge_reports
from plantwitness.sarvam import ROOT, BadReply, connect


LEFT_OUT = ("cause", "site_type")     # free text, which can give away a factory's name. Kept in the evidence file only


def build(api, rows, shortlist_at=None, decided=None):
    decided = decided or {}
    kept, review = [], []
    for r in rows:
        k = classify(api, r)
        if k["action"] == "review":
            review.append({"why": "unsure what this article reports", "articles": [r["url"]], "p": round(k["p"], 3)})
        elif k["kind"] == "workplace_accident":
            kept.append(r)
    pairs = list(itertools.combinations(kept, 2))
    if shortlist_at is not None and kept:   # with many articles, embeddings pick which pairs are worth asking Prism about
        vec = dict(zip([r["id"] for r in kept], api.embed([r["text"][:6000] for r in kept])))
        pairs = [(a, b) for a, b in pairs if sum(x * y for x, y in zip(vec[a["id"]], vec[b["id"]])) >= shortlist_at]
    same, how = [], {}
    for a, b in pairs:
        s = same_event(api, a, b)
        answer = decided.get(frozenset((a["id"], b["id"]))) if s["action"] == "review" else None
        if s["action"] == "merge" or answer:
            same.append((a["id"], b["id"]))
            how[a["id"], b["id"]] = {"probability": round(s["p"], 3), "decided_by": "person" if answer else "prism"}
        elif answer is False:
            continue
        elif s["action"] == "review":
            review.append({"why": "may be the same accident", "articles": [a["url"], b["url"]], "p": round(s["p"], 3)})
    by_id = {r["id"]: r for r in kept}
    for r in kept:
        calls, began = len(api.calls), time.time()
        try:
            r["facts"], r["quotes"], r["dropped"] = extract(api, r)
            print(f"  {r['id']} {len(api.calls) - calls} calls, {time.time() - began:.1f}s, facts: {len(r['facts'])} kept, {len(r['dropped'])} dropped {', '.join(r['dropped'])}")
        except BadReply as e:       # one bad reply must not stop the run, or go unnoticed
            r["facts"], r["quotes"], r["dropped"] = {}, {}, {}
            review.append({"why": "could not read the facts from this article", "articles": [r["url"]]})
            print(f"  {r['id']} NO FACTS: {e}")
    records = []
    for g in groups([r["id"] for r in kept], same):
        rec = merge_reports([{**by_id[i], "facts": {k: v for k, v in by_id[i]["facts"].items() if k not in LEFT_OUT}} for i in g])
        rec["matches"] = [h for pair, h in how.items() if pair[0] in g]
        rec["dropped_without_evidence"] = sorted({d for i in g for d in by_id[i]["dropped"] if d not in LEFT_OUT})
        records.append(rec)
    return {"accidents": records, "needs_a_person": review}


def evidence(rows):
    """The quote behind every fact, for a person to check. Article text, so it stays in out/ and never in the register."""
    return {r["id"]: {"url": r["url"], "facts": {k: {"value": v, "quote": r["quotes"][k]} for k, v in r["facts"].items()},
                      "rejected": r["dropped"]} for r in rows if "facts" in r}


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Hindi and Tamil on a Windows terminal
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--fresh", action="store_true", help="use data/fresh.csv and write register_fresh.json")
    ap.add_argument("--shortlist-at", type=float, help="only compare pairs with at least this embedding similarity")
    a = ap.parse_args()
    rows = articles.load(need_text=not a.mock, file="data/fresh.csv" if a.fresh else "data/articles.csv")
    kind = ("_fresh" if a.fresh else "") + ("_mock" if a.mock else "")
    if a.mock:
        from tests.fake import fake_api
        for r in rows:
            r["text"] = f"placeholder {r['id']} " * 20
        api = fake_api(rows)
        print("*** MOCK RUN: checks the script only. ***")
    else:
        api = connect()
    out = build(api, rows, a.shortlist_at, articles.person_decisions())
    (ROOT / "out").mkdir(exist_ok=True)
    path = ROOT / "out" / f"register{kind}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / "out" / f"evidence{kind}.json").write_text(
        json.dumps(evidence(rows), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(out['accidents'])} accidents, {len(out['needs_a_person'])} items for a person to check. Saved out/{path.name}")
    for rec in out["accidents"]:
        bad = [k for k, v in rec["facts"].items() if v["status"] == "disputed"]
        print(f"  {len(rec['sources'])} report(s)  {', '.join(s['publisher'] for s in rec['sources'])}{'   DISPUTED: ' + ', '.join(bad) if bad else ''}")


if __name__ == "__main__":
    main()
