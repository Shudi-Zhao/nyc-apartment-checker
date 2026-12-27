"""Cost log and spending stop.

Every model call is written to one log. Before a call, its worst possible cost is
reserved; if the log plus all reservations could pass the limit, the call is refused.
Run `python -m nyc_checker.budget` to see what has been spent.
"""

import fcntl
import json
import uuid
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import LOCAL_BUDGET_USD, PRICES, USAGE_LOG


class BudgetExceeded(RuntimeError):
    pass


def cost(model: str, usage: dict) -> float:
    """Dollars for one call, from LangChain's usage_metadata."""
    p = PRICES[model]
    detail = usage.get("input_token_details") or {}
    cached, written = detail.get("cache_read") or 0, detail.get("cache_creation") or 0
    plain = max(usage["input_tokens"] - cached - written, 0)
    return (plain * p["input"] + cached * p["cached"] + written * p["cache_write"]
            + usage["output_tokens"] * p["output"]) / 1e6


def worst_case(model: str, input_chars: int, max_output_tokens: int) -> float:
    """Upper bound: 2.5 characters per token, all of it written to the cache."""
    p = PRICES[model]
    return (input_chars / 2.5 * p["cache_write"] + max_output_tokens * p["output"]) / 1e6


class Budget:
    def __init__(self, path: Path = USAGE_LOG, limit: float = LOCAL_BUDGET_USD):
        self.path, self.limit = Path(path), limit

    @contextmanager
    def _locked(self):
        """One writer at a time, also across separate programs."""
        with open(self.path, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            yield f, [json.loads(line) for line in f if line.strip()]

    @staticmethod
    def _total(entries: list[dict]) -> float:
        """A reservation counts until the real cost with the same id replaces it."""
        latest = {e["id"]: e["usd"] for e in entries}
        return sum(latest.values())

    def spent(self) -> float:
        with self._locked() as (_, entries):
            return self._total(entries)

    def reserve(self, model: str, usd: float, purpose: str) -> str:
        with self._locked() as (f, entries):
            total = self._total(entries)
            if total + usd > self.limit:
                raise BudgetExceeded(f"Stopped before spending: ${total:.4f} of ${self.limit:.2f} is "
                                     f"used and this call could cost ${usd:.4f}.")
            key = uuid.uuid4().hex
            self._write(f, {"id": key, "model": model, "purpose": purpose, "usd": usd,
                            "status": "reserved"})
        return key

    def settle(self, key: str, model: str, purpose: str, usage: dict) -> float:
        usd = cost(model, usage)
        detail = usage.get("input_token_details") or {}
        with self._locked() as (f, _):
            self._write(f, {"id": key, "model": model, "purpose": purpose, "usd": usd,
                            "status": "done", "input": usage["input_tokens"],
                            "cached": detail.get("cache_read") or 0,
                            "cache_write": detail.get("cache_creation") or 0,
                            "output": usage["output_tokens"]})
        return usd

    @staticmethod
    def _write(f, entry: dict) -> None:
        f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), **entry}) + "\n")
        f.flush()

    def report(self) -> str:
        with self._locked() as (_, entries):
            latest = {e["id"]: e for e in entries}
        groups = defaultdict(lambda: [0, 0.0])
        for e in latest.values():
            g = groups[e["model"], e["purpose"], e["status"]]
            g[0], g[1] = g[0] + 1, g[1] + e["usd"]
        lines = [f"${self._total(entries):.4f} of ${self.limit:.2f} spent"]
        lines += [f"  {m}, {p}, {s}: {n} calls, ${usd:.4f}" for (m, p, s), (n, usd) in sorted(groups.items())]
        return "\n".join(lines)


if __name__ == "__main__":
    print(Budget().report())
