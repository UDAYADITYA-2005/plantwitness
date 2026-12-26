#!/usr/bin/env python3
"""Save the text of each listed article to articles/ on this computer.

  python scripts/fetch.py            data/articles.csv
  python scripts/fetch.py --fresh    data/fresh.csv

Reads each page once, slowly, and only where the site's robots.txt allows it.
articles/ is ignored by git: article text belongs to the publishers, so never publish it.
If a page can't be read, open it yourself and paste the text into the file named below.
"""
import csv, html, json, re, sys, time, urllib.error, urllib.parse, urllib.request, urllib.robotparser
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT = "PlantwitnessResearch/0.1"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept-Language": "hi,ta,en"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")


def allowed(url, cache={}):
    p = urllib.parse.urlsplit(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in cache:
        rp = urllib.robotparser.RobotFileParser()
        try:
            rp.parse(get(base + "/robots.txt").splitlines())
        except urllib.error.HTTPError as e:
            rp.allow_all = e.code in (404, 410)
            rp.disallow_all = not rp.allow_all
        except OSError:
            rp.disallow_all = True
        cache[base] = rp
    return cache[base].can_fetch(AGENT, url)


class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.buf, self.on = [], [], False

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.flush(); self.on = True

    def handle_endtag(self, tag):
        if tag == "p":
            self.flush(); self.on = False

    def handle_data(self, data):
        if self.on:
            self.buf.append(data)

    def flush(self):
        t = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        if len(t) > 40:
            self.out.append(t)
        self.buf = []


def bodies(node):
    if isinstance(node, dict):
        if isinstance(node.get("articleBody"), str):
            yield node["articleBody"]
        for v in node.values():
            yield from bodies(v)
    elif isinstance(node, list):
        for v in node:
            yield from bodies(v)


def article_text(page):
    found = []
    for block in re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", page, re.S | re.I):
        try:
            found += bodies(json.loads(block.strip(), strict=False))
        except ValueError:
            pass
    p = Paragraphs(); p.feed(re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I)); p.close(); p.flush()
    found.append("\n".join(dict.fromkeys(p.out)))
    clean = [html.unescape(re.sub(r"<[^>]+>", " ", t)).strip() for t in found]
    return max(clean, key=len)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Hindi and Tamil on a Windows terminal
    (ROOT / "articles").mkdir(exist_ok=True)
    todo = []
    with open(ROOT / ("data/fresh.csv" if "--fresh" in sys.argv else "data/articles.csv"), encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        path = ROOT / "articles" / f"{r['id']}.txt"
        if path.exists() and path.stat().st_size > 300:
            print(f"{r['id']} already saved"); continue
        try:
            if not allowed(r["url"]):
                why = "the site does not allow scripts here"
            else:
                time.sleep(3)
                text = article_text(get(r["url"]))
                if re.search(r"google se login|log ?in to continue|subscribe to read", text, re.I):
                    why = "got a login page, not the article"
                elif len(text) >= 150:
                    path.write_text(text, encoding="utf-8")
                    print(f"{r['id']} saved, {len(text)} characters. Starts: {text[:60]}")
                    continue
                else:
                    why = "no article text found"
        except (OSError, ValueError) as e:
            why = str(e)
        path.touch(); todo.append((r, why)); print(f"{r['id']} NOT saved: {why}")
    if todo:
        print("\nPaste these by hand (open the page, copy the article, save the file):")
        for r, _ in todo:
            print(f"  articles/{r['id']}.txt  <-  {r['url']}")
    print("\nNow open a few files and check they hold the article, not menus or other stories.")


if __name__ == "__main__":
    main()
