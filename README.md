# NYC Apartment Checker

An AI agent that answers renters' questions about New York City buildings from public city
records. The point of the project is to show how to make an agent reliable.

**Status:** phase 3 of 6. The agent has two skills and safety rules, and answers 39 development questions, asked three
times each, with 115 of 117 answers passing every check (91 before). It was tuned on those questions, so the fair test is the held-back
set in phase 4. See `PLAN.md` for the plan and `docs/build-log.md` for what went wrong on the way.

## Run it

```
make setup   # Python environment
make data    # download, build and check
make test
make serve   # MCP server over stdin and stdout
make ask Q="Has 1785 Townsend Ave, Bronx had heat problems?"   # needs keys
make eval NAME=my-change                                       # needs keys, about 2 cents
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

Data: [NYC Open Data](https://opendata.cityofnewyork.us). This project is not affiliated with the City.
