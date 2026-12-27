"""Read-only access to the database: the only way the tools reach the data."""

import threading
from pathlib import Path

import duckdb

from .config import DB_PATH, QUERY_TIMEOUT_SECONDS


class QueryTimeout(Exception):
    pass


class Store:
    def __init__(self, path: Path = DB_PATH, timeout: float = QUERY_TIMEOUT_SECONDS):
        if not Path(path).exists():
            raise FileNotFoundError(f"No database at {path}. Run 'make data' first.")
        self.timeout = timeout
        # No writing, no reading other files, no extensions, and no way to undo this.
        # Set while connecting: a second connection in the same program shares these
        # settings, so changing them after they are locked would fail.
        self._con = duckdb.connect(str(path), read_only=True, config={
            "threads": 2, "memory_limit": "1GB",
            "enable_external_access": False, "lock_configuration": True})

    def session(self) -> "Session":
        """One tool call: its own cursor, stopped when the time limit is reached."""
        return Session(self._con.cursor(), self.timeout)


class Session:
    def __init__(self, cursor, timeout: float):
        self.cursor, self.timed_out = cursor, False
        self._timer = threading.Timer(timeout, self._stop)

    def _stop(self) -> None:
        self.timed_out = True
        self.cursor.interrupt()

    def __enter__(self) -> "Session":
        self._timer.start()
        return self

    def __exit__(self, kind, error, trace) -> None:
        self._timer.cancel()
        self.cursor.close()
        if self.timed_out and kind is not None:
            raise QueryTimeout() from error

    def execute(self, sql: str, params: list | None = None):
        return self.cursor.execute(sql, params or [])

    def rows(self, sql: str, params: list | None = None) -> list[dict]:
        cur = self.execute(sql, params)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    def row(self, sql: str, params: list | None = None) -> dict | None:
        found = self.rows(sql, params)
        return found[0] if found else None
