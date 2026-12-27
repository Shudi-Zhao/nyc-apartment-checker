# NYC Apartment Checker

An AI agent that answers renters' questions about New York City buildings from public city
records. The point of the project is to show how to make an agent reliable.

**Status:** phase 2 of 6. The data, tools, a basic agent and a first baseline on 20 questions work.
Known failures are listed in the build log and are the work of phase 3. See `PLAN.md` for the plan and `docs/build-log.md` for what went wrong on the way.

## Run it

```
make setup   # Python environment
make data    # download, build and check
make test
make serve   # MCP server over stdin and stdout
make ask Q="Has 1785 Townsend Ave, Bronx had heat problems?"   # needs keys
make eval NAME=my-change                                       # needs keys, about 1 cent
```

Data goes to `~/data_projects/nyc-apartment-checker-local`. Set `NYC_LOCAL_DIR` to change that.

## Tools

| Tool | What it does |
|---|---|
| `find_building` | One certain match, a list of candidates, or none. It never guesses. |
| `get_building_history` | Complaints, violations, bedbug filings and evictions since 2022 |
| `compare_buildings` | 2 to 5 buildings, with rates per 100 homes |
| `get_data_info` | Data dates, definitions and limits |

Data: [NYC Open Data](https://opendata.cityofnewyork.us). This project is not affiliated with the City.
