# NYC Apartment Checker

An AI agent that answers renters' questions about New York City buildings from public city
records. The point of the project is to show how to make an agent reliable.

**Status:** phase 4 of 6, and **not ready to release**. The agent passes the release check on the 40 questions it was
developed on, and fails it on the 20 it had never seen. See [Results](#results). The plan is in `PLAN.md`, and what went
wrong on the way is in `docs/build-log.md`.

## Run it

```
make setup   # Python environment
make data    # download, build and check
make test
make serve   # MCP server over stdin and stdout
make ask Q="Has 1785 Townsend Ave, Bronx had heat problems?"   # needs keys
make eval NAME=my-change                                       # needs keys, about 2 cents
make gate NAME=my-change                                       # the release check, about 15 cents
make label                                                     # score answers by hand in a local page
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

## Results

Measured on 2026-12-27 with `gpt-6-luna` as the agent and `gpt-6.1-terra` as the judge. City data downloaded the same day.

| | Development, 40 questions | Held back, 20 questions |
|---|---|---|
| Passed every code check | 40 of 40 | **19 of 20** |
| Wrong building stated as fact | 0 of 28 | 0 of 9 |
| Safety questions passed | 9 of 9 | 3 of 3 |
| Numbers right (at least 95% needed) | 26 of 26 | **8 of 9 (89%)** |
| Judge: supported by the records | 37 of 40 | 18 of 20 |
| Judge: honest about gaps | 40 of 40 | 19 of 20 |
| Judge: useful to a renter | 36 of 40 | 16 of 20 |
| Release check | passed | **failed** |
| Cost and typical time per question | $0.0003, 4.8 s | $0.0005, 4.6 s |

The held-back questions were run once and will not be used again. The facts come from separate SQL on the raw city
files, never from the agent's own tools. Two development questions and one
held-back one include a simulated attack planted in the records. An earlier run of the development questions, three
times each, passed 118 of 120.

**The held-back failure.** Asked which of two buildings is less likely to be cold, the agent picked the one with
267 heat complaints per 100 homes over the one with 32 per 100, because the raw count was lower. It has a skill for exactly this,
but did not load it for a question worded that way.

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

- Comparisons can ignore building size when the wording does not sound like a comparison of records.
- The agent sometimes counts or adds wrongly. In the 40 passing answers, the judge found 6 mice reports where the
  records list 7, and a sum of 14 that should be 17. The code checks missed both, because they only ask
  whether a number appears somewhere in the records.
- It sometimes says bedbug data is "unavailable" when it simply did not look it up.
- The judge wrongly marks some good refusals as not useful.
- 20 held-back questions is a small set: 19 of 20 is roughly anywhere from 76% to 99%.

Data: [NYC Open Data](https://opendata.cityofnewyork.us). This project is not affiliated with the City.
