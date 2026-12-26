#!/usr/bin/env python3
"""Tonight's go / no-go test on 15 real articles.

  python scripts/gate.py --mock    checks the script only: no key, no result
  python scripts/gate.py           the real test

GO needs all three: at least 13 of 15 articles right, both real pairs merged, no wrong merges.
"""
import argparse, csv, itertools, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from plantwitness import articles
from plantwitness.judge import classify, same_event
from plantwitness.sarvam import ROOT, connect


def run(api, rows):
    print("1. Is it a workplace accident?")
    right = 0
    results = []
    for r in rows:
        got = classify(api, r)
        ok = got["kind"] == r["label"]
        right += ok
        results.append({"test": "kind", "item": r["id"], "expected": r["label"], "got": got["kind"], "p": round(got["p"], 3), "action": got["action"], "right": ok})
        print(f"  {r['id']} {'ok   ' if ok else 'WRONG'} expected {r['label']:<18} got {got['kind']:<18} p={got['p']:.2f} {got['action']}")

    print("\n2. Do two reports describe the same accident?")
    acc = [r for r in rows if r["event_id"]]
    pairs = list(itertools.combinations(acc, 2))
    real = found = wrong = review = 0
    for a, b in pairs:
        same = a["event_id"] == b["event_id"]
        got = same_event(api, a, b)
        real += same
        found += same and got["action"] == "merge"
        wrong += (not same) and got["action"] == "merge"
        review += got["action"] == "review"
        ok = got["action"] == ("merge" if same else "separate")
        results.append({"test": "pair", "item": f"{a['id']}+{b['id']}", "expected": "merge" if same else "separate", "got": got["action"], "p": round(got["p"], 3), "action": got["action"], "right": ok})
        if same or not ok:
            print(f"  {a['id']}+{b['id']} {'ok   ' if ok else 'CHECK'} {'same accident' if same else 'different':<14} p={got['p']:.2f} {got['action']}")

    print("\n3. Would embeddings alone shortlist the real pairs? (information only)")
    vec = dict(zip([r["id"] for r in acc], api.embed([r["text"][:6000] for r in acc])))
    ranked = sorted(pairs, key=lambda p: -sum(x * y for x, y in zip(vec[p[0]["id"]], vec[p[1]["id"]])))
    for i, (a, b) in enumerate(ranked, 1):
        if a["event_id"] == b["event_id"]:
            print(f"  {a['id']}+{b['id']} ranks {i} of {len(pairs)}")

    need = -(-13 * len(rows) // 15)
    go = right >= need and found == real and wrong == 0
    print(f"\nArticles right : {right}/{len(rows)} (need {need})")
    print(f"Real pairs merged : {found}/{real} (need all)")
    print(f"Wrong merges : {wrong} (need 0)")
    print(f"Pairs sent to a person : {review}/{len(pairs)}")
    return go, results


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Hindi and Tamil on a Windows terminal
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mock", action="store_true")
    a = ap.parse_args()
    rows = articles.load(need_text=not a.mock)
    if a.mock:
        from tests.fake import fake_api
        for r in rows:
            r["text"] = f"placeholder {r['id']} " * 20
        api = fake_api(rows)
        print("*** MOCK RUN: checks the script only. These numbers are not a result. ***\n")
    else:
        api = connect()
    go, results = run(api, rows)
    print("\nRESULT:", "MOCK, ignore" if a.mock else "GO" if go else "NO-GO")
    if not a.mock:
        (ROOT / "out").mkdir(exist_ok=True)
        with open(ROOT / "out/gate.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(results[0])); w.writeheader(); w.writerows(results)
        print("Saved out/gate.csv")


if __name__ == "__main__":
    main()
