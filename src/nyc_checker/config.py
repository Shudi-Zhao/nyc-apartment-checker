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

SKILLS_DIR = Path(__file__).resolve().parents[2] / "skills"

API_BASE = "https://data.cityofnewyork.us"
START_DATE = "2022-01-01"

# Tool limits
MAX_ROWS = 20
MAX_COMPARE = 5
QUERY_TIMEOUT_SECONDS = 5.0

# Models. Prices are dollars per 1M tokens, checked 2026-12-27 at
# https://developers.openai.com/api/docs/pricing (standard, prompts under 200K tokens).
AGENT_MODEL = os.environ.get("NYC_AGENT_MODEL") or "gpt-6-luna"
JUDGE_MODEL = "gpt-6.1-terra"
REASONING_EFFORT = "low"
PRICES = {
    "gpt-6-luna": {"input": 0.10, "cached": 0.01, "cache_write": 0.125, "output": 0.50},
    "gpt-6.1-terra": {"input": 1.00, "cached": 0.05, "cache_write": 1.25, "output": 5.00},
}

# Spending stop for everything run on this computer
LOCAL_BUDGET_USD = float(os.environ.get("NYC_BUDGET_USD") or 3.30)  # raised from 3.00 by the user on 2026-12-27, for the judge check of version 0.5
USAGE_LOG = LOCAL_DIR / "usage.jsonl"

# Limits for one question
MAX_QUESTION_CHARS = 1000
MAX_MODEL_CALLS = 8
MAX_OUTPUT_TOKENS = 3000  # per model call, including reasoning
ANSWER_TIMEOUT_SECONDS = 90

# The app. A visit is one browser tab; the day limit covers everyone and is the real stop.
APP_PROJECT = "nyc-apartment-checker-app"  # its own LangSmith project, so tests do not mix with visitors
QUESTIONS_PER_VISIT = 5
QUESTIONS_PER_DAY = 30
QUESTIONS_PER_INVITE = 20  # a day, for each invite code
INVITED_QUESTIONS_PER_DAY = 30  # for all invited people together
JUDGE_SAMPLE = float(os.environ.get("NYC_JUDGE_SAMPLE") or 0.1)  # share of answers the judge also scores
TRAFFIC = os.environ.get("NYC_TRAFFIC") or "visitor"  # visitor | simulated

AGENT_VERSION = "0.5"
ENVIRONMENT = os.environ.get("NYC_ENVIRONMENT") or "dev"


def load_env() -> None:
    """Read keys from the local folder. Never prints them."""
    from dotenv import load_dotenv

    load_dotenv(LOCAL_DIR / ".env")


if __name__ == "__main__":
    print(LOCAL_DIR)
