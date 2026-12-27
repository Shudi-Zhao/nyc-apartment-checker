# NYC Apartment Checker

An AI agent that answers renters' questions about New York City buildings from public city
records. The point of the project is to show how to make an agent reliable.

**Status:** phase 1 of 6. The data, address matching and read-only MCP server work. The agent is
not built yet. See `PLAN.md` for the plan and `docs/build-log.md` for what went wrong on the way.

## Run it

```
make setup   # Python environment
make data    # download, build and check
make test
make serve   # MCP server over stdin and stdout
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
