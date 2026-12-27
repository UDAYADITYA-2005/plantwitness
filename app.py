"""The Compare page: two pasted reports in, one answer out. Pasted text is never stored or logged. Also serves the register."""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, StringConstraints

from plantwitness.extract import BLAME, core, extract, foreign, squash, without_names
from plantwitness.judge import DIFFERENT_AT, SAME_AT, same_event
from plantwitness.merge import merge_reports
from plantwitness.sarvam import BadReply, Sarvam, load_key

MAX_TEXT = 8000
PER_DAY = 10
INDIA = timezone(timedelta(hours=5, minutes=30))
NO_STORE = {"Cache-Control": "no-store"}
NAMES = ("Report A", "Report B")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class Report(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT)]
    published: date
    language: Literal["hi-IN", "bn-IN", "ta-IN", "gu-IN", "en-IN"]      # the languages extract.py has day and number words for


class Pair(BaseModel):
    a: Report
    b: Report


# Counted in memory, so each Vercel instance has its own count. Use a shared store such as Redis for a true limit.
counts, counted_on, lock = {}, None, Lock()


def today():
    return datetime.now(INDIA).date()


def allowed(visitor):
    global counted_on
    with lock:
        if counted_on != today():
            counts.clear()
            counted_on = today()
        if counts.get(visitor, 0) >= PER_DAY:
            return False
        counts[visitor] = counts.get(visitor, 0) + 1
        return True


class NoKey(Exception):
    pass


@lru_cache(maxsize=1)
def get_api():
    key = load_key()
    if not key:
        raise NoKey
    return Sarvam(key)


def problem(e):
    """What to tell the visitor. Only the error's type is logged: its message can repeat the pasted text."""
    status = getattr(e, "status_code", None)
    print(f"compare failed: {type(e).__name__} {status or ''}", file=sys.stderr)
    if isinstance(e, BadReply):
        return "Sarvam's reply could not be used. Try again."
    if isinstance(e, NoKey) or status in (401, 402, 403):
        return "Comparing is switched off for now: this site cannot use its Sarvam account. Trying again will not help until the site's owner fixes it."
    return "Sarvam is not answering right now. Wait a minute, then try again."


class Listen:
    """Passes calls on to Sarvam and remembers each name in its own script, which extract() replaces with English."""
    def __init__(self, api):
        self.api, self.original = api, {}

    def chat_json(self, *args):
        return self.api.chat_json(*args)

    def transliterate(self, name, language):
        english = self.api.transliterate(name, language)
        self.original[squash(english)] = name
        return english


def read_facts(api, article):
    """Facts, their quotes, and every spelling of the factory's name, so that it can be hidden."""
    api = Listen(api)
    facts, quotes, dropped = extract(api, article)
    name = facts.get("factory_name", "")
    names = [name, api.original.get(name, ""), dropped.get("factory_name", {}).get("value") or ""]
    return facts, quotes, [core(n) for n in names if n]


def table(reads, merged):
    """One row each for date, place, deaths and factory name. Cause and site type are left out."""
    record = merge_reports([{"publisher": n, "url": "", "facts": r[0]} for n, r in zip(NAMES, reads)])
    show_name = merged and record["show_factory_name"]     # an unsure pair is not one accident, so no name is agreed for it
    hidden = [] if show_name else [n for r in reads for n in r[2]]

    def status(field):
        return record["facts"].get(field, {}).get("status")

    def cells(*fields):
        out = []
        for facts, quotes, _ in reads:
            cell = []
            for f, label in fields:
                if f in facts:
                    q = quotes.get(f)
                    q = None if not q or re.search(BLAME, q, re.I) else without_names(q, [hidden, hidden])
                    cell.append({"label": label, "value": facts[f], "quote": q})
            out.append(cell)
        return out

    def row(field, title, cells, statuses):
        said = [bool(c) for c in cells]
        if "disputed" in statuses:
            mark, words = "differ", "Differ"
        elif "agreed" in statuses:
            mark, words = "agree", "Agree"
        elif "consistent" in statuses:
            mark, words = "agree", "Agree: a place and the larger town or district it is in"
        elif all(said):
            mark, words = "unclear", "Can't compare: each report gives a different kind of place"
        elif any(said):
            mark, words = "one", f"Only in report {'AB'[said.index(True)]}"
        else:
            mark, words = "none", "Not found in either report"
        return {"field": field, "title": title, "mark": mark, "status": words, "cells": cells}

    factory = row("factory_name", "Factory name", cells(("factory_name", "")), [status("factory_name")])
    if any(factory["cells"]) and not show_name:     # a wrong name can hurt a real business
        factory["status"] = {"differ": "Name disputed" if merged else "The two names differ", "agree": "The two names match"}.get(factory["mark"], "Name reported by one source")
        why = "Gives a name. We show it only when both reports agree on it." if merged else "Gives a name. Not shown, because the reports are not merged."
        factory["cells"] = [[{"label": "", "hidden": why}] if c else [] for c in factory["cells"]]
    place = [("town", "Town or village"), ("district", "District")]
    if status("town") == "consistent":      # the nearby town is never compared, so it is shown only when it explains why the towns fit
        place.insert(1, ("near_town", "Nearby town"))
    return [
        row("accident_date", "Date of accident", cells(("accident_date", "")), [status("accident_date")]),
        row("place", "Place", cells(*place), [status("town"), status("district")]),
        row("deaths", "Deaths", cells(("deaths", "")), [status("deaths")]),
        factory]


def to_translate(rows, languages):
    """The parts of the table whose quote is not in English, with the language of their report."""
    return [(part, language) for r in rows for cell, language in zip(r["cells"], languages) for part in cell if foreign(part.get("quote") or "")]


def translate(api, quote, language):
    """The quote in English, or "" if that fails: the original is on the page either way."""
    try:
        english = squash(api.translate(quote, language))
        return "" if foreign(english) else english
    except Exception as e:
        problem(e)
        return ""


def line(**what):
    return json.dumps(what, ensure_ascii=False) + "\n"


def answer(api, match, a, b):
    """The match goes out first, then the facts, then the facts again with their quotes in English. One JSON object a line."""
    yield line(type="match", action=match["action"], p=match["p"], same_at=SAME_AT, different_at=DIFFERENT_AT)
    if match["action"] == "separate":
        return
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(read_facts, api, r) for r in (a, b)]
    failed = [(n, j.exception()) for n, j in zip(NAMES, jobs) if j.exception()]
    try:
        if failed:
            yield line(type="error", error=f"Could not read the facts from {' and '.join(n for n, _ in failed)}. {[problem(e) for _, e in failed][0]}")
        else:
            merged = match["action"] == "merge"
            heading = "What each report says" if merged else "Not merged. Here is what each report says"
            rows = table([j.result() for j in jobs], merged)
            foreign_parts = to_translate(rows, (a["language"], b["language"]))
            yield line(type="facts", heading=heading, rows=rows, **({"translating": True} if foreign_parts else {}))
            if foreign_parts:
                asked = list({(part["quote"], language) for part, language in foreign_parts})
                with ThreadPoolExecutor(len(asked)) as pool:
                    english = dict(zip(asked, pool.map(lambda x: translate(api, *x), asked)))
                for part, language in foreign_parts:
                    part["english"] = english[part["quote"], language]
                yield line(type="facts", heading=heading, rows=rows)
    except Exception as e:
        yield line(type="error", error=f"Could not build the table. {problem(e)}")


@app.exception_handler(RequestValidationError)
def invalid(request, e):
    """Says which box to fix, and never repeats what was pasted."""
    what = {"text": f"paste the text of the report, up to {MAX_TEXT:,} characters", "published": "give the date it was published",
            "language": "choose one of the listed languages"}
    found = e.errors()[0]["loc"]
    if len(found) == 3 and found[1] in ("a", "b") and found[2] in what:
        message = f"Report {found[1].upper()}: {what[found[2]]}."
    else:
        message = "Fill in both reports."
    return JSONResponse({"error": message}, 422, NO_STORE)


@app.get("/")
def page():
    return FileResponse(Path(__file__).with_name("compare.html"), media_type="text/html")


@app.get("/register")
def register():
    return FileResponse(Path(__file__).with_name("register.html"), media_type="text/html")


@app.get("/accidents.json")
def accidents():
    """Only accidents a person approved. Written by scripts/publish.py."""
    return FileResponse(Path(__file__).with_name("accidents.json"), media_type="application/json", headers={"Cache-Control": "no-cache"})


@app.post("/api/compare")
def compare(pair: Pair, request: Request):
    # Vercel overwrites this header, so a visitor there cannot fake it
    visitor = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")
    if not allowed(visitor):
        return JSONResponse({"error": f"You have used your {PER_DAY} comparisons for today. The count starts again at midnight, India time."}, 429, NO_STORE)
    a, b = ({"text": r.text, "published": r.published.isoformat(), "language": r.language} for r in (pair.a, pair.b))
    try:
        api = get_api()
        match = same_event(api, a, b)
    except Exception as e:
        return JSONResponse({"error": problem(e)}, 503, NO_STORE)
    return StreamingResponse(answer(api, match, a, b), media_type="application/x-ndjson", headers=NO_STORE)
