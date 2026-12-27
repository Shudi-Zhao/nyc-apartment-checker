"""Download the city data as gzipped CSV chunks.

Resumable: a finished chunk has a .json note beside it and is skipped next time.
Every chunk is compared with a row count asked from the API just before it.
Usage: python -m nyc_checker.data.download [dataset ...] [--refresh]
"""

import csv
import gzip
import json
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone

import httpx

from ..config import API_BASE, RAW_DIR
from .sources import SOURCES, Source, chunks, total_filter

MAX_PARALLEL = 4  # city API politeness limit
ATTEMPTS = 6
_slots = threading.Semaphore(MAX_PARALLEL)


def count_rows(client: httpx.Client, source: Source, where: str) -> int:
    r = client.get(
        f"{API_BASE}/resource/{source.dataset_id}.json",
        params={"$select": "count(*) as n", "$where": where},
    )
    r.raise_for_status()
    return int(r.json()[0]["n"])


def fetch_chunk(client: httpx.Client, source: Source, label: str, where: str) -> dict:
    folder = RAW_DIR / source.name
    folder.mkdir(parents=True, exist_ok=True)
    out, note = folder / f"{label}.csv.gz", folder / f"{label}.json"
    if out.exists() and note.exists():
        return json.loads(note.read_text())

    error: Exception | None = None
    for attempt in range(ATTEMPTS):
        try:
            with _slots:
                expected = count_rows(client, source, where)
                tmp = out.with_suffix(".part")
                started = datetime.now(timezone.utc)
                with client.stream(
                    "GET",
                    f"{API_BASE}/resource/{source.dataset_id}.csv",
                    params={
                        "$select": ",".join(source.columns),
                        "$where": where,
                        "$limit": 5_000_000,
                    },
                ) as r:
                    r.raise_for_status()
                    with gzip.open(tmp, "wt", newline="", compresslevel=5) as f:
                        for text in r.iter_text():
                            f.write(text)
                with gzip.open(tmp, "rt", newline="") as f:
                    rows = sum(1 for _ in csv.reader(f)) - 1
            if rows != expected:
                raise ValueError(f"got {rows} rows, API said {expected}")
            tmp.replace(out)
            info = {
                "dataset": source.name, "chunk": label, "where": where, "rows": rows,
                "expected": expected, "downloaded_at": started.isoformat(),
                "attempts": attempt + 1,
            }
            note.write_text(json.dumps(info))
            return info
        except (httpx.HTTPError, ValueError) as e:
            error = e
            wait = 2**attempt * 2 + random.random() * 2
            print(f"  retry {source.name}/{label} in {wait:.0f}s: {str(e)[:120]}", flush=True)
            time.sleep(wait)
    raise RuntimeError(f"{source.name}/{label} failed: {error}")


def main(argv: list[str]) -> None:
    names = [a for a in argv if not a.startswith("--")] or list(SOURCES)
    if "--refresh" in argv:
        for n in names:
            for p in (RAW_DIR / n).glob("*"):
                p.unlink()
    timeout = httpx.Timeout(30, read=300)
    with httpx.Client(timeout=timeout, headers={"User-Agent": "python-httpx"}) as client:
        jobs = [(SOURCES[n], c) for n in names for c in chunks(SOURCES[n], date.today())]
        totals = dict.fromkeys(names, 0)
        started = time.time()
        with ThreadPoolExecutor(MAX_PARALLEL) as pool:
            futures = [pool.submit(fetch_chunk, client, s, *c) for s, c in jobs]
            for i, f in enumerate(as_completed(futures), 1):
                info = f.result()
                totals[info["dataset"]] += info["rows"]
                print(f"[{i}/{len(jobs)} {time.time()-started:.0f}s] {info['dataset']}"
                      f"/{info['chunk']} {info['rows']:,}", flush=True)
        # Fresh whole-dataset count, so a gap between chunks would show up.
        failed = False
        for n in names:
            api = count_rows(client, SOURCES[n], total_filter(SOURCES[n]))
            diff = totals[n] - api
            ok = abs(diff) <= max(5, api * 0.001)
            failed |= not ok
            (RAW_DIR / n / "_total.txt").write_text(str(api))
            print(f"TOTAL {n}: downloaded {totals[n]:,}, API now {api:,}, "
                  f"difference {diff:+,} {'ok' if ok else 'PROBLEM'}")
    if failed:
        sys.exit("Some totals do not match the API.")


if __name__ == "__main__":
    main(sys.argv[1:])
