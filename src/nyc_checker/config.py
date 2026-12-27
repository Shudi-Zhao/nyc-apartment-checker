"""Settings and paths. Standard library only, so the Makefile can call it before
the environment exists.

NYC_LOCAL_DIR is the single setting for where data, the database, the Python
environment and .env live. This is the only place with a default for it.
"""

import os
from pathlib import Path

LOCAL_DIR = Path(
    os.environ.get("NYC_LOCAL_DIR") or "~/data_projects/nyc-apartment-checker-local"
).expanduser()

RAW_DIR = LOCAL_DIR / "raw"
DB_PATH = Path(os.environ.get("NYC_DB_PATH") or LOCAL_DIR / "nyc.duckdb").expanduser()

API_BASE = "https://data.cityofnewyork.us"
START_DATE = "2022-01-01"

# Tool limits
MAX_ROWS = 20
MAX_COMPARE = 5
QUERY_TIMEOUT_SECONDS = 5.0

if __name__ == "__main__":
    print(LOCAL_DIR)
