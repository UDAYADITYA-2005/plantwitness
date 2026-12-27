# Plantwitness

**Finds Indian factory accidents in local-language news, and works out which reports describe the same one.**

Many worker deaths in India are reported only in a local Hindi, Tamil or Bengali paper. Different papers then disagree on the cause, the worker's age, even which factory it was. Plantwitness reads those reports, joins the ones about the same accident, and shows where they agree and where they don't, with a link to every source.

Built for the Sarvam AI Year-End Hackathon 2026, Open Initiative track.

## Status

Early build. The code and its offline tests work. **No accuracy result has been published yet.** Numbers will appear here only after a run on real articles, including the mistakes.

## How it works

| Step | Sarvam product |
|---|---|
| Is this one workplace accident, another kind of accident, or neither? | Prism |
| Shortlist reports that might be about the same accident | Embeddings |
| Are these two reports about the same accident? | Prism |
| Pull out date, place, cause, deaths and factory, each with a quote | Sarvam-105B |
| Show those quotes in English on the Compare page | Sarvam-Translate |

Plain code makes the final decisions:
- When Prism is unsure, a person decides.
- A fact is dropped if its quote isn't really in the article.
- A factory's name is shown only when two publishers agree on it.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows (Git Bash): source .venv/Scripts/activate
pip install -r requirements.txt
python -m pytest                      # no key needed
python scripts/gate.py --mock         # no key needed

# put SARVAM_API_KEY=your_key in .env.local, then:
python scripts/hello_sarvam.py
python scripts/fetch.py               # saves article text on your computer only
python scripts/gate.py
python scripts/build_register.py
```

## The register

`/register` lists accidents a person has checked against the articles. Nothing appears there on its own:

```bash
python scripts/build_register.py      # and again with --fresh
python scripts/publish.py             # adds new accidents to data/review.csv, on hold
python scripts/review.py              # writes out/review.html, to read each fact beside its quote
# set decision to approve or hold in data/review.csv, then:
python scripts/publish.py             # writes the approved ones to accidents.json, which the site reads
```

- To leave out a wrong fact, list it under `hide` with a reason. `data/review.csv` is public, so never write a person's or a factory's name in it.
- To correct a fact, write `town=Durgapur` under `correct`, with a semicolon between two. You can correct `accident_date`, `town`, `district` and `deaths`. The page marks it "Corrected by a person". A fact you hide is marked "Left out after checking".
- Under `what_happened`, write one plain sentence. It is shown on the page. Publishing stops if it names the factory or says who was at fault, but the script can't recognise a person's name, so never write one.
- If a rebuild changes any fact of an accident, it goes back on hold.
- `accidents.json` never holds quotes, people's names, factory names, nearby towns, the cause or the kind of workplace. A link is left out if its address spells out the factory's name.

## The Compare page

`app.py` serves one page. Paste two reports to see whether Prism thinks they describe the same accident, then where they agree and differ. Quotes that are not in English are shown with a translation by Sarvam. To run it on your computer:

```bash
uvicorn app:app --reload              # then open http://127.0.0.1:8000
```

On Vercel, set `SARVAM_API_KEY` as an environment variable. The pasted text goes to Sarvam and is not stored or logged by this site.

**The limit of 10 comparisons a day is a speed bump, not a guarantee.** It is counted in memory, by IP address:
- Each Vercel instance keeps its own count, so a restart, a new deployment or a second instance starts a visitor at zero again.
- People who share an IP address, as many do on Indian mobile networks, share one count. Someone who changes network gets a new one.
- A true daily limit needs a shared store such as Redis. Until then, your Sarvam credit balance is the real cap on spending.

## Data

`data/articles.csv` holds links to 15 real public news articles with labels, not the articles themselves. Five are traps, such as a factory worker hit by a truck on a public road. The labels are a first draft and **must be checked by a person** before any result is reported.

## Limits

- It counts accidents that were *reported*, not all accidents.
- Reports can be wrong. Everything shown is "as reported by" a named source, not a finding of fault.
- Names of people who were hurt are never stored in the register.
