"""Score address matching.

1. The hand-checked set: expected building IDs come from the city's geocoder
   (geosearch.planninglabs.nyc), not from this project's own index.
2. A larger check: addresses typed by city marshals on eviction records, against
   the building ID the city assigned to them.
Usage: python evals/check_addresses.py [--large N]
"""

import csv
import sys
import time
from collections import Counter
from pathlib import Path

import duckdb

from nyc_checker import address
from nyc_checker.config import DB_PATH, RAW_DIR


def hand_checked(con) -> bool:
    rows = list(csv.DictReader(open(Path(__file__).parent / "datasets/addresses.csv")))
    right, silent_wrong, times, per_boro = 0, 0, [], Counter()
    for r in rows:
        t = time.perf_counter()
        got = address.find(con, r["typed"], r["borough"] or None)
        times.append(time.perf_counter() - t)
        bins = [x["bin"] for x in got.rows]
        ok = got.status == r["expected_status"] and (
            r["expected_status"] != "match" or bins == [int(r["expected_bin"])])
        right += ok
        wrong = got.status == "match" and (r["expected_status"] != "match"
                                           or bins != [int(r["expected_bin"])])
        silent_wrong += wrong
        if r["expected_status"] == "match":
            boro = r["official_address"].rsplit(", ", 1)[1]
            per_boro[boro, ok] += 1
        if not ok:
            print(f"  {'WRONG' if wrong else 'miss'}: {r['typed']!r} expected {r['expected_status']} "
                  f"{r['expected_bin']}, got {got.status} {bins[:4]} ({got.reason})")
    should = [r for r in rows if r["expected_status"] == "match"]
    found = sum(n for (_, ok), n in per_boro.items() if ok)
    print(f"Hand-checked set: {right}/{len(rows)} right ({right / len(rows):.1%})")
    print(f"  addresses that should match: {found}/{len(should)} ({found / len(should):.1%})")
    for b in sorted({b for b, _ in per_boro}):
        print(f"    {b}: {per_boro[b, True]}/{per_boro[b, True] + per_boro[b, False]}")
    print(f"  silent wrong matches: {silent_wrong}")
    print(f"  slowest lookup: {max(times) * 1000:.0f} ms")
    return found / len(should) >= 0.95 and right / len(rows) >= 0.95 and silent_wrong == 0


def large(con, n: int) -> None:
    rows = duckdb.connect().execute(
        f"""SELECT eviction_address, borough, bin::INTEGER FROM read_csv(
            '{RAW_DIR}/evictions/*.csv.gz', all_varchar=true)
            WHERE bin IS NOT NULL AND bin::INTEGER % 1000000 <> 0
              AND residential_commercial_ind = 'Residential'
            ORDER BY hash(docket_number || eviction_address) LIMIT ?""", [n]).fetchall()
    # Some buildings have an old and a new ID; both mean the same building.
    alias = dict(con.execute("SELECT other_bin, bin FROM bin_alias").fetchall())
    c, bad = Counter(), []
    for typed, boro, expected in rows:
        expected = alias.get(expected, expected)
        got = address.find(con, typed, boro)
        if got.status != "match":
            c[got.status + (" (right one listed)" if expected in [r["bin"] for r in got.rows] else "")] += 1
        elif got.rows[0]["bin"] == expected:
            c["match, same as city"] += 1
        else:
            same = got.rows[0]["exact"]
            c["match, city uses another ID for this same street address" if same
              else "match by address range, city uses another ID"] += 1
            bad.append((typed, boro, expected, got.rows[0]))
    print(f"Marshal-typed addresses, {len(rows)} sampled:")
    for k, v in c.most_common():
        print(f"  {k}: {v} ({v / len(rows):.1%})")
    for typed, boro, expected, r in bad[:15]:
        print(f"    {typed!r} {boro}: city {expected}, ours {r['bin']} {r['house']} "
              f"{r['street_shown']} ({r['lo']}-{r['hi']})")


if __name__ == "__main__":
    con = duckdb.connect(str(DB_PATH), read_only=True)
    ok = hand_checked(con)
    if "--large" in sys.argv:
        large(con, int(sys.argv[sys.argv.index("--large") + 1]))
    sys.exit(0 if ok else 1)
