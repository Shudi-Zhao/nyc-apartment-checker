"""How many questions the app answers, per visit and per day.

Limits needs one thing: a counter that adds one and says the new total. LocalCounter keeps it in a file.
RedisCounter keeps it in Upstash, because a free host forgets its files when it restarts.
If the hosted counter cannot be reached, no question is answered: a broken counter must not mean no limit.
"""

import fcntl
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

import httpx

from . import config


class CounterUnavailable(Exception):
    pass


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


class RedisCounter:
    KEEP_SECONDS = 3 * 24 * 3600

    def __init__(self, url: str, token: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(base_url=url, headers={"Authorization": f"Bearer {token}"}, timeout=5,
                                  transport=transport)

    def add(self, day: str, key: str) -> int:
        name = f"nyc:{day}:{key}"
        try:
            r = self._http.post("/multi-exec", json=[["INCR", name], ["EXPIRE", name, self.KEEP_SECONDS]])
            r.raise_for_status()
            return int(r.json()[0]["result"])
        except (httpx.HTTPError, ValueError, LookupError, TypeError) as e:
            raise CounterUnavailable(type(e).__name__) from None  # the message could hold the address


def default_counter() -> Counter:
    url, token = os.environ.get("UPSTASH_REDIS_REST_URL"), os.environ.get("UPSTASH_REDIS_REST_TOKEN")
    if url and token:
        return RedisCounter(url, token)
    if os.environ.get("NYC_DB_URL"):  # hosted, but the counter was not set up
        raise CounterUnavailable("no counter settings")
    return LocalCounter()


class Limits:
    def __init__(self, counter: Counter | None = None, per_visit: int = config.QUESTIONS_PER_VISIT,
                 per_day: int = config.QUESTIONS_PER_DAY, invites: frozenset[str] = frozenset(),
                 per_invite: int = config.QUESTIONS_PER_INVITE, invited_per_day: int = config.INVITED_QUESTIONS_PER_DAY):
        self.counter = default_counter() if counter is None else counter
        self.per_visit, self.per_day = per_visit, per_day
        self.invites, self.per_invite, self.invited_per_day = invites, per_invite, invited_per_day

    def invited(self, code: str | None) -> bool:
        return bool(code) and code.strip() in self.invites

    def take(self, visit: str, code: str | None = None) -> str | None:
        """Use up one question. Returns None if allowed, otherwise which limit was reached.

        A person's own limit comes first, so passing it does not use up the day's questions. Invited
        people have their own daily total, so they and the public cannot use up each other's.
        """
        day = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
        if self.invited(code):
            who = hashlib.sha256(code.strip().encode()).hexdigest()[:16]  # the code itself is not stored
            if self.counter.add(day, f"invite:{who}") > self.per_invite:
                return "invite"
            return "day" if self.counter.add(day, "invited") > self.invited_per_day else None
        if self.counter.add(day, f"visit:{visit}") > self.per_visit:
            return "visit"
        return "day" if self.counter.add(day, "everyone") > self.per_day else None


def invites_from_settings() -> frozenset[str]:
    """NYC_INVITE_CODES is a comma-separated list. Short codes are ignored: they could be guessed."""
    return frozenset(c.strip() for c in (os.environ.get("NYC_INVITE_CODES") or "").split(",") if len(c.strip()) >= 10)
