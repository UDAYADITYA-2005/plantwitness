#!/usr/bin/env python3
"""Write the accidents you approved to accidents.json, the one file the public register reads.

  1. python scripts/publish.py      adds every new accident to data/review.csv, on hold
  2. In data/review.csv, set decision to approve or hold. To hide facts, list them in hide, such as
     "town deaths", and give a reason. You can hide accident_date, town, district, deaths and factory_name.
     To correct a fact, write town=Durgapur in correct. Split several with a semicolon: town=Durgapur; deaths=4.
     In what_happened, write one plain sentence. This file is public: never name a person or a factory in it.
  3. python scripts/publish.py      publishes what you approved

If a rebuild changes any fact of an accident, it goes back on hold. Nothing is published without your approval.
"""
import csv, hashlib, json, re, sys
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import unquote
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from plantwitness import articles
from plantwitness.extract import BLAME, foreign
from plantwitness.merge import name_key
from plantwitness.sarvam import ROOT

SETS = (("data/articles.csv", "register"), ("data/fresh.csv", "register_fresh"))
COLUMNS = ("articles", "decision", "hide", "reason", "correct", "what_happened", "fingerprint")
SHOWN = ("accident_date", "town", "district", "deaths")       # nothing else in the register is ever copied out
STATUS = {"agreed": "agree", "consistent": "agree", "disputed": "differ", "one source": "one source"}


def fingerprint(accident):
    """Changes whenever any fact does, shown or not. The letter stops a spreadsheet reading it as a number."""
    facts = {k: [v["status"], sorted([s["publisher"], s["value"]] for s in v["said"])] for k, v in accident["facts"].items()}
    return "f" + hashlib.sha256(json.dumps(facts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def load_accidents():
    """{article ids: (accident, its rows from the article list)}, from both registers."""
    out = {}
    for listed, name in SETS:
        path = ROOT / "out" / f"{name}.json"
        if not path.exists():
            raise SystemExit(f"out/{name}.json is missing. Run scripts/build_register.py{' --fresh' if 'fresh' in name else ''} first.")
        rows = {r["url"]: r for r in articles.load(need_text=False, file=listed)}
        for a in json.loads(path.read_text(encoding="utf-8"))["accidents"]:
            of = [rows[s["url"]] for s in a["sources"]]
            out[" ".join(sorted(r["id"] for r in of))] = a, of
    return out


def corrections(text):
    """{fact: value} from "town=Durgapur; deaths=4". Raises ValueError, saying what is wrong."""
    out = {}
    for part in filter(None, map(str.strip, text.split(";"))):
        name, _, value = (x.strip() for x in part.partition("="))
        if name not in SHOWN or not value or name in out:
            raise ValueError(f"write each correction once, as town=Durgapur. You can correct {', '.join(SHOWN)}")
        if foreign(value):
            raise ValueError("write corrections in English letters")
        if name == "deaths" and not re.fullmatch("[0-9]+", value):
            raise ValueError("write deaths as digits, such as deaths=4")
        if name == "accident_date":
            try:
                value = date.fromisoformat(value).isoformat()
            except ValueError:
                raise ValueError("write the date as accident_date=2026-12-22") from None
        out[name] = value
    return out


def load_review():
    path = ROOT / "data" / "review.csv"
    if not path.exists():
        return {}
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if set(COLUMNS) - set(reader.fieldnames or ()):
            raise SystemExit(f"data/review.csv must have these columns, split by commas: {', '.join(COLUMNS)}. Nothing was changed.")
        for r in reader:
            r = {k: (r[k] or "").strip() for k in COLUMNS}
            r["decision"], hide = r["decision"].lower(), r["hide"].split()
            wrong = ("is listed twice" if r["articles"] in out else
                     "decision must be approve or hold" if r["decision"] not in ("approve", "hold") else
                     f"hide can only list {', '.join((*SHOWN, 'factory_name'))}" if set(hide) - {*SHOWN, "factory_name"} else
                     "give a reason for hiding a fact" if hide and not r["reason"] else None)
            told = r["what_happened"]
            if not wrong and told:
                wrong = ("what_happened must be one sentence of up to 200 characters" if len(told) > 200 or "\n" in told or "\r" in told else
                         "what_happened must not say who was at fault" if re.search(BLAME, told, re.I) else None)
            try:
                corrections(r["correct"])
            except ValueError as e:
                wrong = wrong or e
            if wrong:
                raise SystemExit(f"data/review.csv, {r['articles']}: {wrong}. Nothing was changed.")
            out[r["articles"]] = r
    return out


def names_factory(url, names):
    """True if the words of a link spell out a factory's name, in any close spelling."""
    words = re.findall(r"[a-z]+", unquote(url).lower())
    return any(all(any(SequenceMatcher(None, n, w).ratio() >= 0.8 for w in words) for n in name_key(name).split()) for name in names if name_key(name))


def factory_names(accident):
    return [s["value"] for s in accident["facts"].get("factory_name", {}).get("said", [])]


def public(ids, accident, rows, review):
    """The only things about an accident that are published. Built from a short list, so a new field can't slip through."""
    names, hide, correct = factory_names(accident), review["hide"].split(), corrections(review["correct"])
    facts = {}
    for k in SHOWN:
        if k in correct:        # no publisher: no paper said it
            facts[k] = {"status": "corrected", "said": [{"value": correct[k]}]}
        elif k in hide:
            facts[k] = {"status": "left out", "said": []}
        elif k in accident["facts"]:
            f = accident["facts"][k]
            facts[k] = {"status": STATUS[f["status"]], "said": [{"value": s["value"], "publisher": s["publisher"]} for s in f["said"]]}
            if any(name_key(n) in s["value"].lower() for n in names for s in f["said"]):
                raise SystemExit(f"{ids}: {k} gives away the factory's name. Hide {k} in data/review.csv. Nothing was changed.")
    out = {"first_report": min(r["published"] for r in rows), "facts": facts,
           "sources": [{"publisher": r["publisher"], "published": r["published"], "url": None if names_factory(r["url"], names) else r["url"]} for r in rows]}
    if accident["facts"].get("factory_name", {}).get("status") == "disputed" and "factory_name" not in hide:
        out["factory_names_differ"] = True
    if review["what_happened"]:
        out["what_happened"] = review["what_happened"]
    return out


def when(a):
    """The latest day given for the accident, or the day of its first report if no report gives one."""
    return max((s["value"] for s in a["facts"].get("accident_date", {}).get("said", [])), default=a["first_report"])


def main():
    accidents, old, review, live, notes = load_accidents(), load_review(), [], [], []
    for ids, (accident, rows) in accidents.items():
        now, row = fingerprint(accident), old.get(ids) or dict.fromkeys(COLUMNS, "") | {"articles": ids, "decision": "hold"}
        if names_factory(row["correct"] + " " + row["what_happened"], factory_names(accident)):
            raise SystemExit(f"data/review.csv, {ids}: correct or what_happened names the factory. Nothing was changed.")
        if row["fingerprint"] != now:
            notes.append(f"  {ids}: {'its facts changed, so it is on hold again' if ids in old else 'new, on hold'}")
            row = row | {"decision": "hold", "fingerprint": now}
        if row["decision"] == "approve":
            live.append(public(ids, accident, rows, row))
        review.append(row)
    notes += [f"  {ids}: no longer in the register, so its row was removed" for ids in old if ids not in accidents]
    with open(ROOT / "data" / "review.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, lineterminator="\n"); w.writeheader(); w.writerows(review)
    live.sort(key=when, reverse=True)
    (ROOT / "accidents.json").write_text(json.dumps(live, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n".join([*notes, f"{len(live)} approved and written to accidents.json, {len(review) - len(live)} on hold in data/review.csv"]))


if __name__ == "__main__":
    main()
