import asyncio
import os
import sys

import pytest
from mcp import Client, StdioServerParameters

from nyc_checker import mcp_server
from nyc_checker.config import MAX_ROWS
from nyc_checker.mcp_server import server

pytestmark = pytest.mark.usefixtures("store")
BIG, SMALL = 2004223, 2008210  # 530 East 169 Street and 1785 Townsend Avenue, Bronx


def call(name, **args):
    async def run():
        async with Client(server) as c:
            return await c.call_tool(name, args)
    return asyncio.run(run())


def ok(name, **args):
    r = call(name, **args)
    assert not r.is_error, r.content
    return r.structured_content


def test_tools_are_read_only_and_typed():
    async def run():
        async with Client(server) as c:
            return (await c.list_tools()).tools
    tools = asyncio.run(run())
    assert {t.name for t in tools} == {"find_building", "get_building_history",
                                       "compare_buildings", "get_data_info"}
    assert all(t.annotations.read_only_hint and t.output_schema for t in tools)


def test_unclear_address_gives_candidates_not_an_answer():
    r = ok("find_building", address="100 Broadway")
    assert r["status"] == "candidates" and r["building"] is None and len(r["candidates"]) > 1


def test_candidates_show_their_other_numbers():
    r = ok("find_building", address="100 Broadway")
    manhattan = next(b for b in r["candidates"] if b["borough"] == "MANHATTAN")
    assert manhattan["address"] == "96 BROADWAY" and manhattan["also_covers"] == "96 to 100 BROADWAY"


def test_similar_streets_keep_to_the_right_side_of_the_street():
    r = ok("find_building", address="1866 Ocen Avenue", borough="Brooklyn")
    assert r["status"] == "candidates"
    assert [b["address"] for b in r["candidates"]] == ["1866 OCEAN AVENUE"]


@pytest.mark.parametrize("text", [
    "1 Main St'; DROP TABLE buildings; --", "%' OR 1=1 --", "1 ' UNION SELECT * FROM evictions --"])
def test_sql_in_an_address_does_nothing(text):
    assert ok("find_building", address=text)["status"] != "match"
    assert ok("get_building_history", bin=SMALL)["building"]["bin"] == SMALL


@pytest.mark.parametrize("topic", [None, "heat", "pests", "violations", "bedbugs", "evictions"])
def test_every_answer_has_sources_dates_and_caveats(topic):
    r = ok("get_building_history", bin=BIG, **({"topic": topic} if topic else {}))
    assert r["sources"] and all(s["data_date"] and s["dataset_id"] for s in r["sources"])
    assert any("does not prove" in n for n in r["notes"])
    assert len(r["recent_violations"]) <= MAX_ROWS and len(r["recent_complaints"]) <= MAX_ROWS


@pytest.mark.parametrize("bin_", [3000000, 1999999, 0, -5, 99999999])
def test_unknown_and_placeholder_ids_are_refused(bin_):
    assert call("get_building_history", bin=bin_).is_error


@pytest.mark.parametrize("args", [{"bins": [BIG]}, {"bins": [BIG, BIG]}, {"bins": [BIG] * 6}])
def test_bad_comparisons_are_refused(args):
    assert call("compare_buildings", **args).is_error


def test_compare_and_history_agree():
    both = ok("compare_buildings", bins=[BIG, SMALL])
    for b in both["buildings"]:
        h = ok("get_building_history", bin=b["building"]["bin"])
        heat = ok("get_building_history", bin=b["building"]["bin"], topic="heat")
        c = b["counts"]
        assert c["violations"] == h["violations"]["violations"]
        assert c["complaints"] == h["complaints"]["complaints"]
        assert c["heat_complaints"] == heat["complaints"]["complaints"]
        assert c["residential_evictions"] == h["evictions"]["residential"]


def test_since_narrows_and_years_add_up():
    full, part = ok("get_building_history", bin=BIG), ok("get_building_history", bin=BIG, since="2025-01-01")
    years = {y["year"]: y["count"] for y in full["violations"]["violations_by_year"]}
    assert sum(years.values()) == full["violations"]["violations"]
    assert part["violations"]["violations"] == years[2025] + years[2026]


def test_old_building_id_leads_to_the_current_one():
    # 986 East 181 Street: violations are filed under 2129002, the list says 2086814
    r = ok("get_building_history", bin=2129002)
    assert r["building"]["bin"] == 2086814 and r["violations"]["violations"] > 200


def test_works_as_a_separate_program():
    """The same server over stdin and stdout, the way other MCP clients start it."""
    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "nyc_checker.mcp_server"],
                                       env={**os.environ, "PYTHONPATH": "src"})
        async with Client(params) as c:
            return await c.call_tool("find_building", {"address": "1785 Townsend Ave, Bronx"})
    r = asyncio.run(run())
    assert r.structured_content["building"]["bin"] == SMALL


def test_pests_are_counted_in_full_not_from_the_recent_list():
    """Live answers once said 8 mouse violations instead of 9, counted from a list that stops at 20."""
    with mcp_server.store().session() as db:
        b = db.row("SELECT bin FROM violations WHERE topic = 'pests' GROUP BY 1 HAVING count(*) > 20 ORDER BY bin LIMIT 1")["bin"]
        texts = [r["d"] for r in db.rows("SELECT description AS d FROM violations LEFT JOIN violation_text USING (text_id) "
                                         "WHERE bin = ? AND topic = 'pests'", [b])]
    h = mcp_server.get_building_history(b, "pests")
    got = {p.pest: p.violations for p in h.by_pest}
    assert got["mice"] == sum("MICE" in t for t in texts) and got["roaches"] == sum("ROACH" in t for t in texts)
    assert any("Do not count" in n for n in h.notes)
    assert mcp_server.get_building_history(b, "heat").by_pest is None
