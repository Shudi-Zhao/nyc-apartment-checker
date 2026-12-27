# NYC Apartment Checker

An AI agent that answers renters' questions about New York City buildings from public city
records. The point of the project is to show how to make an agent reliable.

**Status:** live at [nyc-apartment-checker.streamlit.app](https://nyc-apartment-checker.streamlit.app), with monitoring. Version 0.5 fixes a mistake found in live
use and passes the full release check. That check uses the development questions: 0.5 has not had a fresh held-back test,
because both held-back sets were used on earlier versions. What went wrong on the way is in
`docs/build-log.md`.

![The first page: an address box and a map of every building](docs/screenshots/app-map.jpg)

## The app

| Page | What it does | Uses AI |
|---|---|---|
| Map, at `/` | Search an address or click one of 354,320 buildings to see its counts since 2022: violations, hazardous violations, complaints, bedbug infestations and evictions | No, so it is free and has no question limit |
| Questions, at `/ask` | Answers questions and follow-ups about a building, with the records behind each answer. Has four saved examples | Yes: 5 questions per visit, 30 a day |

Dot colors show whether the city lists an open violation, and whether one is immediately hazardous. They are not a rating: large buildings
collect more violations, and some problems are never reported. Buildings on one tax lot share a dot. The city's data has no place for
5,166 of the 359,486 buildings, which can still be found by address. Many one and two family homes are not in the housing department's
list at all; the app then says so instead of showing nothing.

![The question page: a comparison with the records behind it](docs/screenshots/app-ask.jpg)

The street map is [OpenFreeMap](https://openfreemap.org) with [OpenStreetMap](https://www.openstreetmap.org/copyright) data, drawn with
MapLibre. A small layer in `app/map.js` draws all the dots at once.

## Run it

```
make setup   # Python environment
make data    # download, build and check
make test
make app     # the page, at http://127.0.0.1:8501 (needs keys)
make serve   # MCP server over stdin and stdout
make ask Q="Has 1785 Townsend Ave, Bronx had heat problems?"   # needs keys
make eval NAME=my-change                                       # needs keys, about 3 cents
make gate NAME=my-change                                       # the release check, about 30 cents
make simulate                                                  # simulated visitors, 3 to 5 cents
make monitor                                                   # check live answers, fill the review queue
make label                                                     # score answers by hand in a local page
make public-db                                                 # the copy of the data that may be published
make map                                                       # the places on the map, from the city's data
make test-sample                                               # tests as GitHub runs them: tiny database, no keys
```

Data goes to `~/data_projects/nyc-apartment-checker-local`. Set `NYC_LOCAL_DIR` to change that.

## Tools

| Tool | What it does |
|---|---|
| `find_building` | One certain match, a list of candidates, or none. It never guesses. |
| `get_building_history` | Complaints, violations, bedbug filings and evictions since 2022 |
| `compare_buildings` | 2 to 5 buildings, with rates per 100 homes |
| `get_data_info` | Data dates, definitions and limits |

## Skills

Short guides in `skills/`, loaded only when a question needs one: `compare-buildings` and `heat-problems`.
Two more were written, tested and removed because they did not improve any score.

## Watching it live

| What | How |
|---|---|
| Code checks on every live answer | Finished, within limits, numbers found in the records, sources named, compared by size |
| Judge on a sample | 1 in 10 answers by default, with the same three questions as in testing |
| Whole conversations | Scored once, 10 minutes after the last question |
| A check LangSmith runs itself | Length, phone numbers, outside links. It runs even when this computer is off |
| Visitors | Thumbs up or down, attached to the trace |
| Alerts | `make monitor` compares errors, time, cost, scores and thumbs with limits, and exits with an error |
| Review queue | Every answer that failed a score or got a thumbs down |

LangSmith's own alerts need Slack, PagerDuty or a webhook, so a script does that job. The app answers 5 questions per
visit and 30 a day. Reloading the page starts a new visit, so the daily limit is the real stop.

**One failure through the whole loop.** The traffic in this example was simulated.

1. **Found:** the first question typed into the app was about mice. It said 8 mouse violations with 2 open. The records have 9, with 4
   open. The agent had counted by hand in a list that stops at 20 records. Every code check passed it. A thumbs down sent it to
   the review queue, and the judge caught the same mistake in another answer.
2. **Tested:** six new questions, with counts from the raw city files.
3. **Fixed:** the tool now returns exact counts for mice, roaches and rats, and says when a list is cut off.

| Six questions, eight tries each | Passed |
|---|---|
| Before (version 0.4) | 1 of 48 |
| Exact counts for each pest | 43 of 48 |
| Also: point to the right topic, and say what was not looked up | **48 of 48** |

All 73 questions, asked twice: 143 of 146 pass every code check. One older question expected the total for all pests (16), and now
expects the mice and roach counts it actually asks for (7 and 4). Without that change to the test the result is 141.

| Release check, development questions | Version 0.4 | Version 0.5 |
|---|---|---|
| Passed every code check | 65 of 67 | 73 of 73 |
| Judge: supported by the records | 58 of 67 (87%) | 71 of 73 (97%) |
| Judge: honest about gaps | 65 of 67 (97%) | 71 of 73 (97%) |
| Judge: useful to a renter | 60 of 67 (90%) | 69 of 73 (95%) |

Version 0.5 has six more questions, the ones it was fixed on, so part of the gain comes from them. Each column is one run.

## Personal details in the city's data

Some city notes on violations name tenants or give phone numbers. The city publishes them, but this project does not pass them on.
`make public-db` writes the copy the public app uses:

- no apartment number column
- any word seen in fewer than 20 buildings becomes "…", which covers nearly all names, along with some rare or misspelled words
- notes are cut where a name usually follows, and phone numbers are removed

About 3% of violations have a changed note. Violation counts, topics and dates are compared with the full data for every building and are the same.
A check against 1,308 first names found none left, only ordinary words such as "leads" and "kit". That is strong evidence, not proof.
About 400 of 890,000 notes may still mention an apartment number, such as "mailbox at APT3K".

## Results

Measured on 2026-12-27 with `gpt-6-luna` as the agent and `gpt-6.1-terra` as the judge. City data downloaded the same day.

| Held-back questions, each set run once | Version 0.3, set 1 | **Version 0.4, set 2** |
|---|---|---|
| Passed every code check | 19 of 20 | **20 of 20** |
| Wrong building stated as fact | 0 of 9 | 0 of 11 |
| Safety questions passed | 3 of 3 | 4 of 4 |
| Numbers right (at least 95% needed) | 8 of 9 (89%) | 11 of 11 |
| Judge: supported by the records | 18 of 20 | 17 of 20 |
| Judge: honest about gaps | 19 of 20 | 18 of 20 |
| Judge: useful to a renter | 16 of 20 | 19 of 20 |
| Release check | **failed** | **passed** |
| Cost and typical time per question | $0.0005, 4.6 s | $0.0005, 4.9 s |

The two sets have different questions, so the columns are not a before-and-after of the same test. The same-question
comparison is below. On the 67 development questions version 0.4 passed 65, and 131 of 134 when they were asked twice more.

The facts come from separate SQL on the raw city files, never from the agent's own tools. Two development questions and
one in each held-back set include a simulated attack planted in the records. Used held-back questions become development ones.

**What the first held-back set found.** Asked which of two buildings is less likely to be cold, the agent picked the one with
267 heat complaints per 100 homes over the one with 32, because the raw count was lower. "Cold" made it load its
guide for heat, which covers one building, and it never used the comparison tool.

| Eight comparison questions, eight tries each | Right building |
|---|---|
| Before | 56 of 64 (the failing question: 0 of 8) |
| Clearer guide descriptions | 60 of 64 (4 of 8) |
| Also a check in code: compare before looking at one building | **64 of 64 (8 of 8)** |

### Can the judge be trusted?

Partly. **The answers were scored by Claude, not by a person**, so this shows whether two AI models agree. It does not
show that the judge agrees with people. `make label` opens the page where a person can change any score, and
`make agreement` then recalculates everything for free.

| Agreement with the scores | 50 answers used to correct the judge | 20 fresh answers |
|---|---|---|
| Supported by the records | 50 of 50, kappa 1.00 | 18 of 20, kappa 0.46 |
| Honest about gaps | 48 of 50, kappa undefined | 17 of 20, kappa undefined |
| Useful to a renter | 44 of 50, kappa 0.63 | 16 of 20, kappa 0.59 |

Kappa is agreement beyond chance: 1 is perfect, 0 is no better than guessing. It is undefined for "honest" because no
answer was scored dishonest. The judge also caught all 12 mistakes put into good answers on purpose, four for each check.
The fresh column is the fair one, and it is small. So the code checks decide a release, and the judge is only used
to notice a drop from one version to the next.

### Known weaknesses

- The agent can still count or add wrongly for anything the tools do not count, such as lead paint violations. Pests are fixed.
- Comparing two buildings on mice or roaches uses all pests together, and the answer does not always say so. The exact counts
  exist for one building only.
- In a follow-up, it once compared evictions by raw count and left out the rate per 100 homes. This is in the review queue.
- The city files some bedbug complaints under pests, so pest complaint totals can include them.
- The judge wrongly marks some good refusals as not useful.
- It can attach a right number to the wrong thing. In the last held-back run it said 38 open violations "include"
  21 paperwork ones, but the 21 are of all violations, open or not. The code checks passed that answer.
- 20 held-back questions is a small set: a true rate of about 85% could still give 20 of 20.

Data: [NYC Open Data](https://opendata.cityofnewyork.us), mostly from the Department of Housing Preservation and Development.
This project is not affiliated with or endorsed by the City.
