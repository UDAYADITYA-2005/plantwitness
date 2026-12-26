# Plantwitness: spec

## Who it is for
Someone who must know when a supplier's factory has a serious accident: a brand's sourcing team, an insurer, a safety auditor, or a labour group. Today they rely on English news and on suppliers telling them.

## The one thing it must do well
Take reports in different languages and papers, and produce **one record per accident** showing what is agreed, what is disputed and who said it.

The demo case is in the data. On 25 December 2026 a worker died at a steel bar factory in Chandpur, Bijnor. Two papers covered it and **gave two different factory names**. A normal scraper would list two accidents, or pick one name and accuse a business that may not be involved. Plantwitness should show one accident with the name marked as disputed.

## Terms
- **Workplace accident:** someone was killed or hurt while doing their job. A road accident on an errand doesn't count, and nor does an accident at home.
- **Same accident:** same event, even if the age, cause, spelling or factory name differ.

## Screens
1. **Register:** list and district map. Filter by date, state, industry. Each row: what happened, where, when, deaths, number of sources.
2. **Accident page:** facts with an agreed / disputed / one source mark, the original headline language, an English translation, links.
3. **Check queue:** pairs and articles Prism was unsure about, with Same / Different buttons.
4. **Add a clipping:** photo of a newspaper cutting in, matched accident or new record out.
5. **Results:** accuracy on real articles, with every mistake listed.
6. **Ask by voice (last):** "How many boiler accidents in Gujarat this month?" answered aloud.

## Sarvam products, each with a real job
| Product | Job | When |
|---|---|---|
| Prism | Both decisions | Tonight |
| Embeddings | Shortlist possible matches so Prism isn't asked about every pair | Tonight |
| Sarvam-105B | Facts with quotes | Sunday |
| Translate | English beside the original; the site in five Indian languages | Sunday |
| Document AI | Newspaper clippings | Monday |
| Saaras | Spoken question to text | Monday, only if the rest works |
| Bulbul | Spoken daily summary and answers | Monday, only if the rest works |

## What we will prove
On about 80 real articles, labelled by a person before the run:
1. How often it recognises a workplace accident (and which traps fooled it).
2. How often it merges reports correctly. Wrong merges matter most.
3. For how many accidents we found no English report. Say how we searched; "not found" isn't "doesn't exist".

Set thresholds on 40 articles. Report on the other 40, run once.

## Not in this version
Alerts by phone or email, user accounts, company risk scores, crawling whole news sites, matching accidents to a brand's supplier list.

## Risks
- **Naming the wrong business.** Show a name only when two publishers agree. Say "reported by". Give a correction link.
- **Publisher rights.** Publish facts and links, never article text. Respect robots.txt. Don't use the Google News feed: its terms allow personal, non-commercial use only.
- **Families.** No names, addresses or photos of people who were hurt.
