# Plantwitness

**Finds Indian factory accidents in local-language news, and works out which reports describe the same one.**

Reports of the same accident can appear in different languages and give different facts, even different factory names. Plantwitness reads those reports, joins the ones about the same accident, and puts them side by side to show where they agree and where they don't, with links to the sources.

Built for the Sarvam AI Year-End Hackathon 2026, Open Initiative track.

## Status

Early build. The code and its offline tests work.

## Results

Two tests on real articles. The pass rules were fixed before each run. **Both sets were small**, so these numbers don't show how well it works in general. They cover sorting articles and matching reports, not the facts taken from them.

**The labels are still a first draft. A person has not checked all of them yet.**

| Test | Articles sorted correctly | Reports of the same accident joined | Different accidents wrongly joined | Result |
|---|---|---|---|---|
| First, 15 articles | 14 of 15 | 1 of 2 | 0 of 43 | **No-go** |
| Second, 11 new articles | 7 of 9 | 7 of 7 | 0 of 48 | **Go** |

The first test was a no-go because both real pairs had to be joined. The second test's rule covered matching only, so its two sorting mistakes did not count against it.

Every mistake:
- **First test, `a11`:** a factory worker hit by a truck on a public road was called a workplace accident (60.2%). That was too unsure to accept, so it went to a person.
- **First test, `a01+a02`:** two reports of the same accident were not joined (75.0%). Prism was unsure, so a person decided. The papers name different factories.
- **Second test, `b06` and `b07`:** both report workers who died in a rented house, not at work. Both were called workplace accidents (86.7% and 80.7%) and accepted, with no person asked.

One more article in the first test, `a15`, was sorted correctly but was unsure enough to go to a person. In the second test, `b04` and `b05` were not scored for sorting, because reports differ on whether the workers were asleep. Every answer is in [`results/`](results/).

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

`data/articles.csv` holds links to 15 real public news articles with labels, not the articles themselves. Five are traps, such as a factory worker hit by a truck on a public road. `data/fresh.csv` holds links to 11 more, used for the second test. The labels in both files are a first draft and **must be checked by a person** before the results above can be relied on.

## Limits

- It counts accidents that were *reported*, not all accidents.
- Reports can be wrong. Everything shown is "as reported by" a named source, not a finding of fault.
- Names of people who were hurt are never stored in the register.
