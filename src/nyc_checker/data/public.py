"""Make the copy of the database that may be published.

Usage: make public-db   (needs the full database)

Some city notes name tenants or give phone numbers. The city publishes them, but this project does not
pass them on. In the public copy:
- apartment numbers are empty
- any word seen in fewer than 20 buildings is replaced with "…", which covers nearly all names
- notes are cut where a name usually follows ("TENANT NAME:", "OCCUPIED BY MR."), and long numbers go
Counts, topics and dates stay the same, and that is checked. A new file is written, so nothing removed is left in it.
"""

import gzip
import hashlib
import json
import re
import shutil

import duckdb
import pyarrow as pa

from nyc_checker.config import DB_PATH, LOCAL_DIR
from nyc_checker.mcp_server import PESTS

OUT = LOCAL_DIR / "public/nyc-public.duckdb"
MIN_BUILDINGS = 20
WORD = re.compile(r"[^\W\d_]{2,}")
LONG_NUMBER = re.compile(r"\(?\d{3}\)?[-. ]*\d{3}[-. ]*\d{4}|\d{7,}")
APARTMENT = re.compile(r"\b(?:APT|APARTMENT)S?\b\.?\s*(?:NO\.?|#)?\s*#?\s*(?:\d+[A-Z]?|[A-Z]\d+|[A-Z])\b", re.I)
NAME_FOLLOWS = re.compile(
    r"\bNAMED?\s*[:;]|\b(?:MR|MRS|MS|MISS)\b\.?\s|\bPAYING RENT TO\b|\bJ(?:OH|A)NE? DOE\b"
    r"|\bOCCUPIED BY (?:TENANTS? )?(?!ONE|TWO|THREE|FOUR|FIVE|SIX|A |AN |THE |OTHER|MORE|\d|TENANT|ADULT|FAMIL|PERSON|UN)", re.I)
PEST = re.compile(r"mice|mouse|roach", re.I)  # misspelled, as in "MICEAT": keep the pest, the tools count it
MASK = "…"


def mask(word: str, common: set[str]) -> str:
    if word.upper() in common:
        return word
    pest = PEST.search(word)
    return pest[0] if pest else MASK


def clean(text: str, common: set[str]) -> str:
    if m := NAME_FOLLOWS.search(text):
        text = text[: m.start()] + MASK
    text = APARTMENT.sub(MASK, LONG_NUMBER.sub(MASK, text))
    text = WORD.sub(lambda m: mask(m[0], common), text)
    return re.sub(rf"{MASK}(?:[\s,.'-]*{MASK})+", MASK, text).strip()


def common_words(con) -> set[str]:
    """Words used in at least MIN_BUILDINGS different buildings."""
    seen: dict[str, set[int]] = {}
    for text, bins in con.execute(
            f"SELECT description, list(DISTINCT bin)[1:{MIN_BUILDINGS}] FROM full_db.violations "
            "JOIN full_db.violation_text USING (text_id) GROUP BY text_id, description").fetchall():
        for word in {w.upper() for w in WORD.findall(text)}:
            have = seen.setdefault(word, set())
            if len(have) < MIN_BUILDINGS:
                have.update(bins)
    return {w for w, bins in seen.items() if len(bins) >= MIN_BUILDINGS}


def main() -> None:
    OUT.parent.mkdir(exist_ok=True)
    OUT.unlink(missing_ok=True)
    con = duckdb.connect(str(OUT))
    con.execute(f"ATTACH '{DB_PATH}' AS full_db (READ_ONLY)")
    con.execute(f"COPY FROM DATABASE full_db TO \"{OUT.stem}\" (SCHEMA)")
    common = common_words(con)
    texts = con.execute("SELECT text_id, description FROM full_db.violation_text ORDER BY text_id").fetchall()
    ids: dict[str, int] = {}
    moved = [(old, ids.setdefault(clean(text, common), len(ids) + 1)) for old, text in texts]
    changed = sum(clean(t, common) != t for _, t in texts)

    con.register("moved", pa.table({"old": [a for a, _ in moved], "new": [b for _, b in moved]}))
    con.register("notes", pa.table({"text_id": list(ids.values()), "description": list(ids)}))
    for (table,) in con.execute("SELECT table_name FROM duckdb_tables() WHERE database_name = 'full_db'").fetchall():
        if table == "violation_text":
            con.execute("INSERT INTO violation_text SELECT text_id, description FROM notes")
        elif table == "violations":
            con.execute("INSERT INTO violations SELECT v.* REPLACE (NULL AS apartment, new AS text_id) "
                        "FROM full_db.violations v LEFT JOIN moved ON old = v.text_id ORDER BY v.rowid")
        else:
            con.execute(f"INSERT INTO {table} SELECT * FROM full_db.{table} ORDER BY rowid")
    check(con)
    con.close()

    packed = OUT.with_suffix(".duckdb.gz")
    with open(OUT, "rb") as f, gzip.GzipFile(packed, "wb", compresslevel=6, mtime=0) as g:
        shutil.copyfileobj(f, g)
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()
    print(json.dumps({"notes": len(texts), "notes_changed": changed, "common_words": len(common),
                      "mb": round(OUT.stat().st_size / 1e6), "packed_mb": round(packed.stat().st_size / 1e6), "sha256": digest}))


def check(con) -> None:
    """The public copy must give the same counts as the full one, for every building."""
    pests = ", ".join(f"count(*) FILTER (topic = 'pests' AND regexp_matches(description, '{words}', 'i')) AS {pest}"
                      for pest, (words, _) in PESTS.items())
    same = f"bin, topic, class, is_open, rent_impairing, status, count(*) AS n, min(inspected), max(inspected), {pests}"
    for a, b in (("full_db.", ""), ("", "full_db.")):
        n = con.execute(f"SELECT count(*) FROM (SELECT {same} FROM {a}violations LEFT JOIN {a}violation_text USING (text_id) GROUP BY ALL "
                        f"EXCEPT SELECT {same} FROM {b}violations LEFT JOIN {b}violation_text USING (text_id) GROUP BY ALL)").fetchone()[0]
        assert n == 0, f"{n} counts differ"
    for table in ("buildings", "building_summary", "addresses", "bin_alias", "complaints", "bedbugs", "evictions", "data_info"):
        a, b = (con.execute(f"SELECT count(*) FROM {p}{table}").fetchone() for p in ("", "full_db."))
        assert a == b, table
    assert con.execute("SELECT count(*) FROM violations WHERE apartment IS NOT NULL").fetchone()[0] == 0


if __name__ == "__main__":
    main()
