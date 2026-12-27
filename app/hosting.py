"""What the app needs when it runs on a host instead of this computer. Locally it does nothing.

Import this before nyc_checker: settings are read when that package loads.
"""

import gzip
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import httpx
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT, ROOT / "src"):  # the host starts app/main.py without PYTHONPATH
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))


def secrets_to_settings() -> None:
    """The host keeps keys in its own settings page. Values already set win."""
    try:
        values = st.secrets.to_dict()
    except FileNotFoundError:
        return
    for name, value in values.items():
        if isinstance(value, (str, int, float)):
            os.environ.setdefault(name, str(value))


def fetch_database(url: str, path: Path, sha256: str) -> None:
    """Download the packed database and use it only if it is exactly the expected file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        packed, unpacked = Path(folder) / "db.gz", Path(folder) / "db"
        with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r, open(packed, "wb") as f:
            r.raise_for_status()
            for chunk in r.iter_bytes():
                f.write(chunk)
        with gzip.open(packed) as g, open(unpacked, "wb") as f:
            shutil.copyfileobj(g, f)
        with open(unpacked, "rb") as f:
            found = hashlib.file_digest(f, "sha256").hexdigest()
        if found != sha256:
            raise RuntimeError("The downloaded database is not the expected file")
        unpacked.replace(path)


@st.cache_resource(show_spinner="Loading the city records. This takes a moment after a quiet period.")
def prepare() -> None:
    """Once per start: get the database if this computer does not have it."""
    from nyc_checker import config
    url = os.environ.get("NYC_DB_URL")
    if url and not config.DB_PATH.exists():
        fetch_database(url, config.DB_PATH, json.loads((ROOT / "app/database.json").read_text())["sha256"])


secrets_to_settings()
