# Launch guide

What runs where:

| Part | Where | Limit |
|---|---|---|
| App, agent, MCP server | Streamlit Community Cloud, free | about 2.7 GB of memory; the app uses about 0.3 GB. Sleeps after 12 hours without visitors |
| Database | A file on this repo's `data` branch, 74 MB packed | Downloaded when the app starts, and used only if its checksum matches `app/database.json` |
| Question counter | Upstash Redis, free plan | If it cannot be reached, no question is answered |
| Model | OpenAI, in a project of its own | $2 a month, set in OpenAI as a hard limit |

Limits in the app: 5 questions a visit and 30 a day for the public; 20 a day for each invite code and 30 a day for all invited people.
At full use every day that is about $1.60 a month.

## Settings on the host

Pasted into the app's "Secrets" box, never into a file in this repo:

```toml
OPENAI_API_KEY = ""
LANGSMITH_API_KEY = ""
LANGSMITH_TRACING = "true"
UPSTASH_REDIS_REST_URL = ""
UPSTASH_REDIS_REST_TOKEN = ""
NYC_DB_URL = "https://github.com/Shudi-Zhao/nyc-apartment-checker/raw/data/nyc-public.duckdb.gz"
NYC_INVITE_CODES = ""
NYC_BUDGET_USD = "2"
NYC_ENVIRONMENT = "public"
```

Invite codes are separated by commas and need at least 10 characters. Main file: `app/main.py`. Python: 3.13.

## Order

1. Push the code. The tests run on GitHub without keys.
2. Push `nyc-public.duckdb.gz` to the `data` branch.
3. Deploy, with the settings above, and keep the app private at first.
4. Check: a saved example, an address, one question, one follow-up, a thumbs up, and the trace in LangSmith.
5. Give invite codes to 5 to 10 friends. Run `make monitor` each day and look at the review queue.
6. Open it to everyone.

To turn questions off quickly, delete `OPENAI_API_KEY` from the settings or set the OpenAI limit to 0. The address box and saved examples
keep working.

## New data

`make data`, `make public-db`, then replace the file on the `data` branch and put the new checksum in `app/database.json` at the same time.
Replace the branch's only commit instead of adding one, so old copies do not pile up. GitHub refuses files over 100 MB.
The expected answers in `evals/` belong to the data of 2026-12-27 and need to be made again too.
