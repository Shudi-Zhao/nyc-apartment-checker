"""Build the DuckDB database from the downloaded files.

The new file replaces the old one only after it is complete.
Usage: python -m nyc_checker.data.build
"""

import json
import time

import duckdb

from ..address import normalize_street, parse_house_number
from ..config import DB_PATH, RAW_DIR, START_DATE
from .sources import SOURCES

# Placeholder building IDs: 0 and the "million" numbers (3000000 means "somewhere
# in Brooklyn"). Many unrelated buildings share them, so they must never be used.
def good_bin(col: str = "bin") -> str:
    b = f"TRY_CAST(TRY_CAST({col} AS DOUBLE) AS INTEGER)"
    return f"CASE WHEN {b} BETWEEN 1000001 AND 5999999 AND {b} % 1000000 <> 0 THEN {b} END"


INT = "TRY_CAST(TRY_CAST({} AS DOUBLE) AS INTEGER)".format
DATE = "TRY_CAST({} AS TIMESTAMP)::DATE".format

# No heat or no hot water in the home. Signs, boiler room keys and water that is
# too hot fall under nearby code sections, so the wording is used instead.
HEAT_SQL = (r"regexp_matches(novdescription, "
            r"'SUPPLY OF HEAT\b|SUPPLY OF HOT WATER|PROVIDE HOT WATER')")
PESTS_SQL = (r"regexp_matches(novdescription, "
             r"'INFESTATION CONSISTING OF|27-2017\.4|27-2018\b|\bROACH|\bMICE\b|\bRATS?\b|\bVERMIN')"
             r" AND NOT regexp_matches(novdescription, 'BED ?BUG')")
BEDBUG_SQL = (r"regexp_matches(novdescription, 'BED ?BUG')"
              r" AND NOT regexp_matches(novdescription, 'ANNUAL BED ?BUG REPORT')")
# Missing forms, notices and signs, not conditions in the home.
PAPERWORK_SQL = (r"regexp_matches(novdescription, 'ANNUAL BED ?BUG REPORT|"
                 r"VALID REGISTRATION STATEMENT|\bPOST\b.{0,80}\b(NOTICE|SIGN)\b')")

# Short, repeated descriptions: start at the first instruction word, which drops
# the code citation, and cut the exact spot in the building at the end (the
# apartment has its own column).
VERBS = ("ABATE|ARRANGE|CAUSE|CERTIFY|CLEAN|CORRECT|DISCONTINUE|FILE|INSTALL|MAINTAIN|OBTAIN|"
         "OWNER|PAINT|POST|PROPERLY|PROVIDE|REFIT|REMOVE|REPAIR|REPLACE|RESTORE|SECURE|TRACE")
TEXT_SQL = rf"""
left(trim(regexp_replace(regexp_replace(regexp_replace(
    replace(novdescription, chr(26), ''''),
    '^.{{0,120}}?\b({VERBS})\b', '\1'),
    '(,? *LOCATED AT.*| *IN THE ENTIRE APARTMENT.*|,? *(SECTION|SEC\.?) ''''.*)', ''),
    '\s+', ' ', 'g')), 140)
"""


def raw(name: str) -> str:
    cols = ", ".join(f"'{c}': 'VARCHAR'" for c in SOURCES[name].columns)
    return (f"read_csv('{RAW_DIR}/{name}/*.csv.gz', header=true, columns={{{cols}}}, "
            "quote='\"', escape='\"', strict_mode=true)")


def build() -> None:
    started = time.time()
    tmp = DB_PATH.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp))
    con.execute("SET memory_limit='6GB'; SET threads=6; SET preserve_insertion_order=false")

    def step(name: str) -> None:
        print(f"[{time.time() - started:.0f}s] {name}", flush=True)

    # --- raw rows, temporary ---
    con.execute(f"CREATE TEMP TABLE r_buildings AS SELECT * FROM {raw('buildings')}")
    con.execute(f"CREATE TEMP TABLE r_pluto AS SELECT * FROM {raw('pluto')}")
    step("buildings and tax lots read")

    # --- PLUTO ---
    con.execute(f"""
        CREATE TEMP TABLE lots AS SELECT
          TRY_CAST(TRY_CAST(bbl AS DOUBLE) AS BIGINT) AS bbl, address,
          CASE borough WHEN 'MN' THEN 1 WHEN 'BX' THEN 2 WHEN 'BK' THEN 3 WHEN 'QN' THEN 4
               WHEN 'SI' THEN 5 END AS boro,
          left(zipcode, 5) AS zip, {INT('unitsres')} AS homes,
          NULLIF({INT('yearbuilt')}, 0) AS year_built,
          NULLIF(TRY_CAST(numfloors AS DOUBLE), 0) AS floors, bldgclass AS building_class
        FROM r_pluto""")

    # --- one row per building ID ---
    con.execute(f"""
        CREATE TEMP TABLE b AS SELECT
          buildingid::INTEGER AS buildingid, {good_bin()} AS bin, boroid::TINYINT AS boro,
          housenumber, lowhousenumber, highhousenumber, streetname, left(zip, 5) AS zip,
          CASE WHEN {INT('block')} > 0 AND {INT('lot')} > 0 THEN
            (boroid || lpad(block, 5, '0') || lpad(lot, 4, '0'))::BIGINT END AS bbl,
          {INT('legalstories')} AS stories, {INT('legalclassa')} AS a, {INT('legalclassb')} AS b,
          recordstatus AS status
        FROM r_buildings""")

    # --- city records, still with the IDs they came with ---
    con.execute(f"""
        CREATE TEMP TABLE v AS SELECT violationid::INTEGER AS violation_id,
          buildingid::INTEGER AS buildingid, {good_bin()} AS bin,
          class, {DATE('inspectiondate')} AS inspected, violationstatus = 'Open' AS is_open,
          {DATE('currentstatusdate')} AS status_date, currentstatus AS status,
          rentimpairing = 'Y' AS rent_impairing, NULLIF(trim(apartment), '') AS apartment,
          CASE WHEN {PAPERWORK_SQL} THEN 'paperwork' WHEN {HEAT_SQL} THEN 'heat'
               WHEN {BEDBUG_SQL} THEN 'bedbugs' WHEN {PESTS_SQL} THEN 'pests'
               ELSE 'other' END AS topic,
          {TEXT_SQL} AS description
        FROM {raw('violations')}""")
    step("violations read")
    con.execute(f"""
        CREATE TEMP TABLE c AS SELECT problem_id::INTEGER AS problem_id,
          complaint_id::INTEGER AS complaint_id, building_id::INTEGER AS buildingid,
          {good_bin()} AS bin,
          {DATE('received_date')} AS received, major_category AS major, minor_category AS minor,
          problem_code AS problem, type, problem_status = 'OPEN' AS is_open,
          problem_duplicate_flag = 'Y' AS is_duplicate
        FROM {raw('complaints')}""")
    con.execute(f"""
        CREATE TEMP TABLE bb AS SELECT building_id::INTEGER AS buildingid, {good_bin()} AS bin, {DATE('filing_date')} AS filed,
          {DATE('filing_period_start_date')} AS period_start,
          {DATE('filling_period_end_date')} AS period_end, {INT('of_dwelling_units')} AS homes,
          {INT('infested_dwelling_unit_count')} AS infested,
          {INT('eradicated_unit_count')} AS eradicated,
          {INT('re_infested_dwelling_unit')} AS reinfested
        FROM {raw('bedbugs')}""")
    # Court numbers, addresses and marshal names are left out on purpose.
    con.execute(f"""
        CREATE TEMP TABLE ev AS SELECT {good_bin()} AS bin, {DATE('executed_date')} AS executed,
          residential_commercial_ind = 'Residential' AS residential
        FROM {raw('evictions')}""")
    # --- agree on one ID per building ---
    # The same building can have different `bin`s in different datasets (rebuilt or
    # re-numbered buildings). The housing department's own building number is in all
    # of its datasets, so records are linked through that, not through `bin`.
    con.execute("""
        CREATE TEMP TABLE seen AS SELECT DISTINCT buildingid, bin FROM (
          SELECT buildingid, bin FROM v UNION ALL SELECT buildingid, bin FROM c
          UNION ALL SELECT buildingid, bin FROM bb) WHERE bin IS NOT NULL""")
    con.execute("""
        UPDATE b SET bin = s.bin FROM (  -- listed without an ID, but its records have one
          SELECT buildingid, min(bin) AS bin FROM seen GROUP BY buildingid HAVING count(*) = 1) s
        WHERE b.bin IS NULL AND b.buildingid = s.buildingid
          AND s.bin NOT IN (SELECT bin FROM b WHERE bin IS NOT NULL)""")
    con.execute("""
        CREATE TABLE bin_alias AS  -- other IDs the city uses for a listed building
        SELECT s.bin AS other_bin, min(b.bin) AS bin FROM seen s JOIN b USING (buildingid)
        WHERE b.bin IS NOT NULL AND s.bin NOT IN (SELECT bin FROM b WHERE bin IS NOT NULL)
        GROUP BY s.bin HAVING count(DISTINCT b.bin) = 1 ORDER BY 1""")
    for table in ("v", "c", "bb"):
        con.execute(f"""
            CREATE OR REPLACE TEMP TABLE {table} AS
            SELECT t.* REPLACE (coalesce(b.bin, a.bin, t.bin) AS bin)
            FROM {table} t LEFT JOIN b USING (buildingid) LEFT JOIN bin_alias a ON a.other_bin = t.bin""")
    con.execute("CREATE OR REPLACE TEMP TABLE ev AS SELECT ev.* REPLACE (coalesce(a.bin, ev.bin) AS bin) "
                "FROM ev LEFT JOIN bin_alias a ON a.other_bin = ev.bin")
    step("building IDs reconciled")

    con.execute("""
        CREATE TABLE buildings AS
        WITH ranked AS (  -- Active records win over Inactive ones for the same building
          SELECT *, dense_rank() OVER (PARTITION BY bin ORDER BY
                      CASE status WHEN 'Active' THEN 0 WHEN 'Pending' THEN 1 ELSE 2 END) AS k
          FROM b WHERE bin IS NOT NULL),
        one AS (
          SELECT bin, min(boro) AS boro, arg_min(housenumber, buildingid) AS house,
            arg_min(streetname, buildingid) AS street, arg_min(zip, buildingid) AS zip,
            arg_min(bbl, buildingid) AS bbl, max(stories) AS stories,
            NULLIF(sum(coalesce(a, 0) + coalesce(b, 0)), 0)::INTEGER AS homes_hpd,
            min(status) AS record_status, count(*)::INTEGER AS city_records
          FROM ranked WHERE k = 1 GROUP BY bin),
        per_lot AS (SELECT bbl, count(*) AS n FROM one WHERE record_status = 'Active' GROUP BY bbl)
        SELECT o.bin, o.boro, o.house || ' ' || o.street AS address, o.zip, o.bbl,
          -- The tax lot's unit count is only usable when the lot has one building
          coalesce(o.homes_hpd, CASE WHEN p.n = 1 THEN NULLIF(l.homes, 0) END) AS homes,
          CASE WHEN o.homes_hpd IS NOT NULL THEN 'HPD'
               WHEN p.n = 1 AND l.homes > 0 THEN 'PLUTO' END AS homes_source,
          o.stories, l.year_built, l.building_class, coalesce(p.n, 0)::INTEGER AS buildings_on_lot,
          o.record_status, o.city_records
        FROM one o LEFT JOIN lots l USING (bbl) LEFT JOIN per_lot p USING (bbl)
        ORDER BY bin""")
    step("buildings table")

    # --- address index ---
    names = [r[0] for r in con.execute(
        "SELECT DISTINCT streetname FROM b WHERE streetname IS NOT NULL").fetchall()]
    rows = con.execute("SELECT buildingid, boro, housenumber, lowhousenumber, highhousenumber, "
                       "streetname, zip, bin, bbl FROM b WHERE status = 'Active'").fetchall()
    norm = {n: normalize_street(n) for n in names}
    out, skipped = [], 0
    for _, boro, main, low, high, street, zip_, bin_, bbl in rows:
        h = parse_house_number(main)
        if h is None or not street:
            skipped += 1
            continue
        lo, hi = parse_house_number(low), parse_house_number(high)
        ok = (lo and hi and lo.prefix == hi.prefix == h.prefix and lo.number <= h.number <= hi.number)
        a, z = (lo.number, hi.number) if ok else (h.number, h.number)
        out.append((boro, norm[street], street, main, h.prefix, a, z, h.number, h.suffix, bin_,
                    bbl, zip_, "hpd"))
    for bbl, address, boro, zip_ in con.execute(
            "SELECT bbl, address, boro, zip FROM lots WHERE address IS NOT NULL").fetchall():
        number, _, street = address.partition(" ")
        h = parse_house_number(number)
        if h and street:
            out.append((boro, normalize_street(street), street, number, h.prefix, h.number,
                        h.number, h.number, h.suffix, None, bbl, zip_, "pluto"))
    write_rows(con, out)
    step(f"address index: {len(out):,} rows, {skipped} city addresses without a usable number")

    # --- violations ---
    con.execute("""
        CREATE TABLE violation_text AS
        SELECT row_number() OVER (ORDER BY n DESC, description)::INTEGER AS text_id, description
        FROM (SELECT description, count(*) AS n FROM v WHERE bin IS NOT NULL
              AND description IS NOT NULL GROUP BY 1)""")
    for column in ("class", "topic", "status"):
        con.execute(f"CREATE TYPE v_{column} AS ENUM (SELECT DISTINCT {column} FROM v "
                    f"WHERE {column} IS NOT NULL ORDER BY 1)")
    con.execute("""
        CREATE TABLE violations AS
        SELECT bin, inspected, class::v_class AS class, topic::v_topic AS topic, is_open,
          rent_impairing, status::v_status AS status, status_date, apartment, violation_id, text_id
        FROM v LEFT JOIN violation_text USING (description)
        WHERE bin IS NOT NULL ORDER BY bin, inspected DESC""")
    step("violations table")

    # --- complaints: one row per problem, duplicates left out ---
    for column in ("major", "minor", "problem", "type"):
        con.execute(f"CREATE TYPE c_{column} AS ENUM (SELECT DISTINCT {column} FROM c "
                    f"WHERE {column} IS NOT NULL ORDER BY 1)")
    con.execute("""
        CREATE TABLE complaints AS
        SELECT bin, received, complaint_id, major::c_major AS major, minor::c_minor AS minor,
          problem::c_problem AS problem, type::c_type AS type, is_open,
          CASE WHEN major IN ('HEAT/HOT WATER', 'HEATING') THEN 'heat'
               WHEN minor = 'PESTS' THEN 'pests' ELSE 'other' END::VARCHAR AS topic
        FROM c WHERE bin IS NOT NULL AND NOT is_duplicate ORDER BY bin, received DESC""")
    step("complaints table")

    # --- bedbug filings and evictions ---
    con.execute("CREATE TABLE bedbugs AS SELECT * EXCLUDE (buildingid) FROM bb WHERE bin IS NOT NULL "
                "ORDER BY bin, filed DESC")
    con.execute("CREATE TABLE evictions AS SELECT * FROM ev WHERE bin IS NOT NULL "
                "ORDER BY bin, executed DESC")
    step("bedbugs and evictions tables")

    # --- one summary row per building ---
    con.execute("""
        CREATE TABLE building_summary AS
        SELECT b.bin,
          coalesce(v.total, 0)::INTEGER AS violations, coalesce(v.paperwork, 0)::INTEGER AS paperwork_violations,
          coalesce(v.class_c, 0)::INTEGER AS class_c, coalesce(v.class_b, 0)::INTEGER AS class_b,
          coalesce(v.class_a, 0)::INTEGER AS class_a, coalesce(v.class_i, 0)::INTEGER AS class_i,
          coalesce(v.open_total, 0)::INTEGER AS open_violations, coalesce(v.open_c, 0)::INTEGER AS open_class_c,
          coalesce(v.heat, 0)::INTEGER AS heat_violations, coalesce(v.pests, 0)::INTEGER AS pest_violations,
          coalesce(c.complaints, 0)::INTEGER AS complaints, coalesce(c.problems, 0)::INTEGER AS problems,
          coalesce(c.heat, 0)::INTEGER AS heat_complaints, coalesce(c.pests, 0)::INTEGER AS pest_complaints,
          coalesce(bb.filings, 0)::INTEGER AS bedbug_filings,
          coalesce(bb.with_infestation, 0)::INTEGER AS bedbug_filings_with_infestation,
          coalesce(e.n, 0)::INTEGER AS residential_evictions
        FROM buildings b
        LEFT JOIN (SELECT bin, count(*) total, count(*) FILTER (topic = 'paperwork') paperwork,
            count(*) FILTER (class = 'C') class_c, count(*) FILTER (class = 'B') class_b,
            count(*) FILTER (class = 'A') class_a, count(*) FILTER (class = 'I') class_i,
            count(*) FILTER (is_open) open_total, count(*) FILTER (is_open AND class = 'C') open_c,
            count(*) FILTER (topic = 'heat') heat, count(*) FILTER (topic = 'pests') pests
          FROM violations GROUP BY bin) v USING (bin)
        LEFT JOIN (SELECT bin, count(DISTINCT complaint_id) complaints, count(*) problems,
            count(DISTINCT complaint_id) FILTER (topic = 'heat') heat,
            count(DISTINCT complaint_id) FILTER (topic = 'pests') pests
          FROM complaints GROUP BY bin) c USING (bin)
        LEFT JOIN (SELECT bin, count(*) filings, count(*) FILTER (infested > 0) with_infestation
          FROM bedbugs GROUP BY bin) bb USING (bin)
        LEFT JOIN (SELECT bin, count(*) FILTER (residential) n FROM evictions GROUP BY bin) e USING (bin)
        ORDER BY bin""")
    step("summary table")

    # --- where the data came from ---
    con.execute("""CREATE TABLE data_info (dataset VARCHAR, dataset_id VARCHAR, title VARCHAR,
        downloaded DATE, rows_downloaded INTEGER, rows_in_city_api INTEGER, rows_kept INTEGER,
        first_date DATE, last_date DATE, rows_without_building_id INTEGER, duplicates_left_out INTEGER)""")
    detail = {
        "violations": ("v", "inspected", "0", "violations"),
        "complaints": ("c", "received", "count(*) FILTER (is_duplicate AND bin IS NOT NULL)", "complaints"),
        "bedbugs": ("bb", "filed", "0", "bedbugs"),
        "evictions": ("ev", "executed", "0", "evictions"),
        "buildings": ("b", "NULL::DATE", "0", "buildings"),
        "pluto": ("lots", "NULL::DATE", "0", "lots"),
    }
    for name, (table, day, dup, kept) in detail.items():
        notes = [json.loads(p.read_text()) for p in (RAW_DIR / name).glob("*.json")]
        # Read back from the files, so a parsing problem would show up here
        total, first, last, no_bin, dups = con.execute(
            f"SELECT count(*), min({day}), max({day}), "
            f"count(*) FILTER ({'bbl' if name == 'pluto' else 'bin'} IS NULL), {dup} FROM {table}"
        ).fetchone()
        n_kept = con.execute(f"SELECT count(*) FROM {kept}").fetchone()[0]
        con.execute("INSERT INTO data_info VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    [name, SOURCES[name].dataset_id, SOURCES[name].title,
                     min(n["downloaded_at"] for n in notes)[:10], total,
                     sum(n["expected"] for n in notes), n_kept, first, last, no_bin, dups])
    con.close()

    # Copy into a fresh file: the working file keeps free space from the build.
    final = DB_PATH.with_suffix(".new")
    final.unlink(missing_ok=True)
    con = duckdb.connect()
    con.execute(f"ATTACH '{tmp}' AS a (READ_ONLY); ATTACH '{final}' AS z; COPY FROM DATABASE a TO z")
    con.close()
    tmp.unlink()
    final.replace(DB_PATH)
    step(f"done: {DB_PATH.name}, {DB_PATH.stat().st_size / 1e6:.0f} MB")


def write_rows(con, rows: list[tuple]) -> None:
    """Load the address rows through a CSV, much faster than row-by-row inserts."""
    import csv
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "addresses.csv"
        with open(f, "w", newline="") as h:
            csv.writer(h).writerows(rows)
        con.execute(f"""
            CREATE TABLE addresses AS SELECT * FROM read_csv('{f}', header=false, nullstr='',
              columns={{'boro':'TINYINT','street':'VARCHAR','street_shown':'VARCHAR','house':'VARCHAR',
                'prefix':'INTEGER','lo':'INTEGER','hi':'INTEGER','main':'INTEGER','suffix':'VARCHAR',
                'bin':'INTEGER','bbl':'BIGINT','zip':'VARCHAR','source':'VARCHAR'}})
            ORDER BY street, prefix, lo""")
        con.execute("UPDATE addresses SET suffix = '' WHERE suffix IS NULL")


if __name__ == "__main__":
    build()
