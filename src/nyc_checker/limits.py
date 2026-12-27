"""How many questions the app answers, per visit and per day.

Limits needs one thing: a counter that adds one and says the new total. LocalCounter keeps it in a
file. A hosted version (Redis INCR, for example) only has to offer the same `add`.
"""

import fcntl
import json
from datetime import datetime
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

from . import config


class Counter(Protocol):
    def add(self, day: str, key: str) -> int:
        """Add one to this key for this day and return the new total, as one step."""


class LocalCounter:
    def __init__(self, path: Path = config.LOCAL_DIR / "app-counts.json"):
        self.path = Path(path)

    def add(self, day: str, key: str) -> int:
        with open(self.path, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            counts = json.loads(f.read() or "{}")
            today = counts.get(day, {})
            today[key] = today.get(key, 0) + 1
            f.seek(0)
            f.truncate()
            f.write(json.dumps({day: today}))  # earlier days are not needed
        return today[key]


class Limits:
    def __init__(self, counter: Counter | None = None, per_visit: int = config.QUESTIONS_PER_VISIT,
                 per_day: int = config.QUESTIONS_PER_DAY):
        self.counter = LocalCounter() if counter is None else counter
        self.per_visit, self.per_day = per_visit, per_day

    def take(self, visit: str) -> str | None:
        """Use up one question. Returns None if allowed, otherwise which limit was reached."""
        day = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
        if self.counter.add(day, f"visit:{visit}") > self.per_visit:
            return "visit"  # does not use up the day's questions
        return "day" if self.counter.add(day, "everyone") > self.per_day else None
