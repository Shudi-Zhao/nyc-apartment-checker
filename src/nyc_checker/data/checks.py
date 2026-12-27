"""Check the built database. Exits with an error if a hard check fails.

Usage: python -m nyc_checker.data.checks
"""

import sys

import duckdb

from ..config import DB_PATH, RAW_DIR, START_DATE

MAX_MB = 500


def main() -> None:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    one = lambda sql: con.execute(sql).fetchone()  # noqa: E731
    failed = []

    def check(name: str, ok: bool, detail: str) -> None:
        print(f"{'ok  ' if ok else 'FAIL'} {name}: {detail}")
        if not ok:
            failed.append(name)

    for name, got, api in con.execute(
            "SELECT dataset, rows_downloaded, rows_in_city_api FROM data_info").fetchall():
        check(f"rows, {name}", got == api, f"{got:,} read, city API said {api:,}")

    raw = lambda n: f"read_csv('{RAW_DIR}/{n}/*.csv.gz', all_varchar=true)"  # noqa: E731
    for name, key in [("violations", "violationid"), ("complaints", "problem_id"),
                      ("buildings", "buildingid"), ("pluto", "bbl")]:
        if any((RAW_DIR / name).glob("*.csv.gz")):
            n, unique = one(f"SELECT count(*), count(DISTINCT {key}) FROM {raw(name)}")
            check(f"unique {key}, {name}", n == unique, f"{unique:,} of {n:,}")
    n, unique = one("SELECT count(*), count(DISTINCT bin) FROM buildings")
    check("one row per building", n == unique, f"{unique:,} of {n:,}")
    n, s = one("SELECT (SELECT count(*) FROM buildings), (SELECT count(*) FROM building_summary)")
    check("one summary per building", n == s, f"{s:,} of {n:,}")

    for table, day in [("violations", "inspected"), ("complaints", "received"),
                       ("bedbugs", "filed"), ("evictions", "executed")]:
        bad, lo, hi = one(
            f"SELECT count(*) FILTER ({day} IS NULL OR {day} < '{START_DATE}' OR {day} > "
            f"(SELECT max(downloaded) FROM data_info)), min({day}), max({day}) FROM {table}")
        check(f"dates, {table}", bad == 0, f"{lo} to {hi}, {bad} out of range")

    classes = [r[0] for r in con.execute(
        "SELECT DISTINCT class::VARCHAR FROM violations ORDER BY 1").fetchall()]
    check("violation classes", classes == ["A", "B", "C", "I"], ", ".join(map(str, classes)))
    n = one("SELECT count(*) FROM buildings WHERE bin % 1000000 = 0")[0]
    check("no placeholder building IDs", n == 0, f"{n} found")

    for table, minimum in [("violations", 0.99), ("complaints", 0.99), ("bedbugs", 0.99),
                           ("evictions", 0.80)]:
        linked = one(f"SELECT count(b.bin) FROM {table} LEFT JOIN buildings b USING (bin)")[0]
        total, dup = one(f"SELECT rows_downloaded, duplicates_left_out FROM data_info "
                         f"WHERE dataset = '{table}'")
        share = linked / (total - dup)
        check(f"linked to a listed building, {table}", share >= minimum,
              f"{linked:,} of {total - dup:,} ({share:.1%})")
    known = one("SELECT count(homes) / count(*) FROM buildings WHERE record_status = 'Active'")[0]
    check("number of homes known", known > 0.9, f"{known:.1%} of active buildings")
    mb = DB_PATH.stat().st_size / 1e6
    check("database size", mb < MAX_MB, f"{mb:.0f} MB (limit {MAX_MB})")
    if failed:
        sys.exit(f"{len(failed)} checks failed.")


if __name__ == "__main__":
    main()
