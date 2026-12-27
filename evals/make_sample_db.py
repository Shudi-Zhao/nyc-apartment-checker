"""Make tests/sample.duckdb: a few hundred real buildings, so the tests run without the 1 GB database or a key.

Usage: make sample   (run make public-db first)
It is taken from the public copy, so it has no apartment numbers or names in notes. The buildings are the ones the tests and questions use, plus some others.
"""

import json
from pathlib import Path

import duckdb

from evals.run import DEVELOPMENT, load
from nyc_checker.data.public import OUT as PUBLIC_DB

OUT = Path(__file__).parent.parent / "tests/sample.duckdb"
IN_TESTS = [2004223, 2008210, 2129002]


def main() -> None:
    bins = sorted({b for q in load(DEVELOPMENT) for b in q["bins"]} | set(IN_TESTS))
    con = duckdb.connect(str(OUT))
    con.execute(f"ATTACH '{PUBLIC_DB}' AS full_db (READ_ONLY)")
    con.execute("CREATE TEMP TABLE keep AS SELECT unnest(?::INTEGER[]) AS bin", [bins])
    # Two hundred others, always the same ones, and the replacement numbers some buildings have
    con.execute("INSERT INTO keep SELECT bin FROM full_db.buildings WHERE homes >= 6 ORDER BY hash(bin) LIMIT 200")
    con.execute("INSERT INTO keep SELECT bin FROM full_db.bin_alias WHERE other_bin IN (SELECT bin FROM keep)")
    # Tests ask for the unclear address 100 Broadway, so its possible matches are needed too
    con.execute("INSERT INTO keep SELECT bin FROM full_db.addresses WHERE street = 'BROADWAY' AND main BETWEEN 80 AND 120")
    for table in ("buildings","building_summary", "addresses", "bin_alias", "violations", "complaints", "bedbugs",
                  "evictions"):
        con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM full_db.{table} "
                    "WHERE bin IN (SELECT bin FROM keep) ORDER BY ALL")
    con.execute("CREATE OR REPLACE TABLE violation_text AS SELECT * FROM full_db.violation_text "
                "WHERE text_id IN (SELECT text_id FROM violations)")
    con.execute("CREATE OR REPLACE TABLE data_info AS SELECT * FROM full_db.data_info")
    print(json.dumps({t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                      for t in ("buildings", "violations", "complaints")}))
    con.close()
    print(f"{OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
