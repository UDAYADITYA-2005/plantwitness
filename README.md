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

## Data

`data/articles.csv` holds links to 15 real public news articles with labels, not the articles themselves. Five are traps, such as a factory worker hit by a truck on a public road. The labels are a first draft and **must be checked by a person** before any result is reported.

## Limits

- It counts accidents that were *reported*, not all accidents.
- Reports can be wrong. Everything shown is "as reported by" a named source, not a finding of fault.
- Names of people who were hurt are never stored in the register.
