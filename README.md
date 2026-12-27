# NYC Apartment Checker

An AI agent that answers renters' questions about New York City buildings from public city
records. The point of the project is to show how to make an agent reliable.

**Status:** phase 4 of 6 done. Version 0.4 passes its release check, on the questions it was developed on and on 20 it had
never seen. The version before it failed that second test. See [Results](#results). The plan is in `PLAN.md`, and
what went wrong on the way is in `docs/build-log.md`.

## Run it

```
make setup   # Python environment
make data    # download, build and check
make test
make serve   # MCP server over stdin and stdout
make ask Q="Has 1785 Townsend Ave, Bronx had heat problems?"   # needs keys
make eval NAME=my-change                                       # needs keys, about 3 cents
make gate NAME=my-change                                       # the release check, about 27 cents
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

- The agent sometimes counts or adds wrongly. In 40 answers that passed every code check, the judge found 6 mice reports where the
  records list 7, and a sum of 14 that should be 17. The code checks missed both, because they only ask
  whether a number appears somewhere in the records.
- It sometimes says bedbug data is "unavailable" when it simply did not look it up.
- The judge wrongly marks some good refusals as not useful.
- It can attach a right number to the wrong thing. In the last held-back run it said 38 open violations "include"
  21 paperwork ones, but the 21 are of all violations, open or not. The code checks passed that answer.
- 20 held-back questions is a small set: a true rate of about 85% could still give 20 of 20.

Data: [NYC Open Data](https://opendata.cityofnewyork.us). This project is not affiliated with the City.
