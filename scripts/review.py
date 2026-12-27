#!/usr/bin/env python3
"""Write out/review.html: every accident's facts beside their quotes, for a person to check. It holds article text, so never share it.

Problems someone noted are read from out/problems.json: {"a01 a02": {"fingerprint": "...", "found": ["..."]}}.
"""
import json, sys
from html import escape
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import publish
from plantwitness.sarvam import ROOT

NAMES = {"accident_date": "Date", "town": "Town or village", "district": "District", "deaths": "Deaths", "factory_name": "Factory name (never published)", "near_town": "Nearby town (never published)"}
STYLE = ("body{font:17px/1.5 system-ui,'Nirmala UI',sans-serif;color:#14304F;max-width:68rem;margin:0 auto;padding:1rem}section{border-top:4px solid #14304F;margin-top:3rem}"
         "table{border-collapse:collapse;width:100%;table-layout:fixed;margin:.5rem 0 1.5rem}th,td{border-bottom:1px solid #8296AA;padding:.5rem;text-align:left;vertical-align:top;overflow-wrap:anywhere}"
         "th:first-child{width:22%}th:nth-child(2){width:24%}.found{background:#F5C518;padding:.75rem 1rem}.no{color:#4A6078}code{background:#E8EEF3;padding:.1rem .3rem}")


def cells(name, a):
    fact, no = a["facts"].get(name), a["rejected"].get(name)
    if fact:
        return escape(fact["value"]), escape(fact["quote"]) if fact["quote"] else "<span class=no>No quote was saved, because it may hold a person's name. Check the article.</span>"
    if no:
        return "<span class=no>Not kept</span>", f"<span class=no>Dropped: {escape(no['reason'])}. {escape(no['value'] or '')} {escape(no['quote'] or '')}</span>"
    return "<span class=no>Not found</span>", ""


def main():
    evidence, notes = {}, ROOT / "out" / "problems.json"
    for name in ("evidence", "evidence_fresh"):
        evidence |= json.loads((ROOT / "out" / f"{name}.json").read_text(encoding="utf-8"))
    notes = json.loads(notes.read_text(encoding="utf-8")) if notes.exists() else {}
    page = [f"<!DOCTYPE html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Review the register</title><style>{STYLE}</style>",
            "<h1>Review the register</h1><p>Private: this page holds quotes from the articles. Compare each fact with its article, then set <code>approve</code> or <code>hold</code> in <code>data/review.csv</code>. "
            "To leave out a fact, list it under <code>hide</code> with a reason, using these names: <code>accident_date town district deaths factory_name</code>. "
            "To correct a fact, write <code>town=Durgapur</code> under <code>correct</code>, with a semicolon between two. "
            "Under <code>what_happened</code>, write one plain sentence. That file is public, so never name a person or a factory in it.</p>"]
    for ids, (accident, rows) in publish.load_accidents().items():
        mark = publish.fingerprint(accident)
        facts, note = accident["facts"], notes.get(ids)
        page.append(f"<section><h2>{escape(ids)}</h2><p>Fingerprint <code>{mark}</code></p>")
        if note:
            old = "" if note["fingerprint"] == mark else "<p><b>These notes are about older facts. Check them again.</b></p>"
            page.append(f"<div class=found><h3>Problems found</h3>{old}<ul>{''.join(f'<li>{escape(x)}</li>' for x in note['found'])}</ul></div>")
        page.append("<h3>What the reports agree on</h3><ul>" + "".join(f"<li>{escape(NAMES[k])}: {escape(facts[k]['status'])}</li>" for k in NAMES if k in facts) + "</ul>")
        for m in accident["matches"]:
            page.append(f"<p>Two of these reports were joined at {m['probability']:.1%}, decided by {'a person' if m['decided_by'] == 'person' else 'Prism'}.</p>")
        for r in rows:
            page.append(f"<h3>{escape(r['id'])}: <a href=\"{escape(r['url'])}\" rel=noreferrer>{escape(r['publisher'])}</a>, published {escape(r['published'])}</h3><table><tr><th>Fact<th>Saved as<th>Quote from the article</tr>"
                        + "".join(f"<tr><th>{escape(label)}<td>{a}<td>{b}</tr>" for k, label in NAMES.items() for a, b in [cells(k, evidence[r['id']])]) + "</table>")
        page.append("</section>")
    (ROOT / "out" / "review.html").write_text("\n".join(page), encoding="utf-8")
    print("Saved out/review.html. It holds article text: keep it on this computer.")


if __name__ == "__main__":
    main()
