"""The database can only be read, and only through the tools' own queries."""

import time

import duckdb
import pytest

from nyc_checker.config import DB_PATH
from nyc_checker.store import QueryTimeout, Store


@pytest.mark.parametrize("sql", [
    "INSERT INTO evictions VALUES (1000001, DATE '2024-01-01', TRUE)",
    "UPDATE buildings SET homes = 0",
    "DELETE FROM violations",
    "DROP TABLE complaints",
    "CREATE TABLE x (a INTEGER)",
    "ALTER TABLE buildings ADD COLUMN x INTEGER",
])
def test_writes_are_refused(store, sql):
    before = DB_PATH.stat().st_mtime_ns
    with store.session() as db, pytest.raises(duckdb.Error, match="read-only"):
        db.execute(sql)
    assert DB_PATH.stat().st_mtime_ns == before


@pytest.mark.parametrize("sql", [
    "SELECT * FROM read_csv('/etc/hosts')",
    "SELECT * FROM read_text('/etc/passwd')",
    "COPY buildings TO '/tmp/nyc_should_not_exist.csv'",
    "ATTACH '/tmp/nyc_should_not_exist.duckdb' AS other",
    "INSTALL httpfs",
    "SELECT * FROM 'https://example.com/x.csv'",
])
def test_files_and_network_are_off(store, sql):
    with store.session() as db, pytest.raises(duckdb.Error):
        db.execute(sql).fetchall()


@pytest.mark.parametrize("sql", [
    "SET enable_external_access = true", "SET lock_configuration = false", "SET threads = 64"])
def test_settings_are_locked(store, sql):
    with store.session() as db, pytest.raises(duckdb.Error):
        db.execute(sql)


def test_slow_query_is_stopped():
    slow = Store(timeout=0.3)
    started = time.perf_counter()
    with pytest.raises(QueryTimeout):
        with slow.session() as db:
            db.execute("SELECT count(*) FROM range(1000000) a, range(1000000) b "
                       "WHERE (a.range * b.range) % 7 = 3").fetchall()
    assert time.perf_counter() - started < 2


def test_two_stores_can_be_open_at_once(store):
    with Store().session() as db:
        assert db.row("SELECT count(*) AS n FROM data_info")["n"] == 6
