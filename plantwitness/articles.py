import csv
from .sarvam import ROOT


def load(need_text=True, file="data/articles.csv"):
    with open(ROOT / file, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    missing = []
    for r in rows:
        p = ROOT / "articles" / f"{r['id']}.txt"
        r["text"] = p.read_text(encoding="utf-8").strip() if p.exists() else ""
        if len(r["text"]) < 150:
            missing.append(r)
    if need_text and missing:
        print(f"{len(missing)} article(s) have no text yet. Run scripts/fetch.py, or paste the text into:")
        for r in missing:
            print(f"  articles/{r['id']}.txt   {r['url']}")
        raise SystemExit(1)
    return rows


def person_decisions(file="data/decisions.csv"):
    """Matches a person has settled: {frozenset of two article ids: True if they are the same accident}."""
    p = ROOT / file
    if not p.exists():
        return {}
    out = {}
    with open(p, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            answer = r["same"].strip().lower()
            if answer not in ("yes", "no"):
                raise SystemExit(f"{file}: 'same' must be yes or no, not '{r['same']}' for {r['a']} and {r['b']}")
            out[frozenset((r["a"].strip(), r["b"].strip()))] = answer == "yes"
    return out
