import csv
from .sarvam import ROOT


def load(need_text=True):
    with open(ROOT / "data/articles.csv", encoding="utf-8", newline="") as f:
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
