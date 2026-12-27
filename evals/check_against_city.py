"""Compare 10 buildings: our tools against direct queries to the city API.

Eight are picked by a fixed pseudo-random order among buildings with records, two
are known hard cases whose records carry a different `bin` than the building list.
"""

import asyncio
import logging
import sys
import time

import duckdb
import httpx
from mcp import Client

from nyc_checker.config import API_BASE, DB_PATH, START_DATE
from nyc_checker.mcp_server import server

HARD = [3343252, 1084333]  # 790 Eldert Lane, 123 East 129 Street
HEAT = ("(novdescription like '%SUPPLY OF HEAT%' or novdescription like '%SUPPLY OF HOT WATER%' "
        "or novdescription like '%PROVIDE HOT WATER%')")
logging.getLogger("httpx").setLevel(logging.WARNING)
http = httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=4))


async def api(dataset: str, select: str, where: str) -> dict:
    for attempt in range(5):
        r = await http.get(f"{API_BASE}/resource/{dataset}.json",
                           params={"$select": select, "$where": where})
        if r.status_code == 200:
            return r.json()[0]
        await asyncio.sleep(2 ** attempt)
    r.raise_for_status()


async def from_city(ids: list[int], bins: list[int], end: str) -> dict:
    ids_sql = ", ".join(str(i) for i in ids)
    text_ids, text_bins = (", ".join(f"'{i}'" for i in x) for x in (ids, bins))
    days = lambda c: f"{c} >= '{START_DATE}' and {c} <= '{end}T23:59:59'"  # noqa: E731
    v = f"buildingid in ({ids_sql}) and {days('inspectiondate')}"
    c = f"building_id in ({ids_sql}) and {days('received_date')} and problem_duplicate_flag = 'N'"
    calls = {
        "violations": ("wvxf-dwi5", "count(*) as n", v),
        "class C": ("wvxf-dwi5", "count(*) as n", v + " and class = 'C'"),
        "open": ("wvxf-dwi5", "count(*) as n", v + " and violationstatus = 'Open'"),
        "heat violations": ("wvxf-dwi5", "count(*) as n", f"{v} and {HEAT}"),
        "complaints": ("ygpa-z7cr", "count(distinct complaint_id) as n", c),
        "problems": ("ygpa-z7cr", "count(*) as n", c),
        "heat complaints": ("ygpa-z7cr", "count(distinct complaint_id) as n",
                            c + " and major_category = 'HEAT/HOT WATER'"),
        "pest complaints": ("ygpa-z7cr", "count(distinct complaint_id) as n",
                            c + " and minor_category = 'PESTS'"),
        "bedbug filings": ("wz6d-d3jb", "count(*) as n",
                           f"building_id in ({text_ids}) and {days('filing_date')}"),
        "evictions": ("6z8x-wfk4", "count(*) as n",
                      f"bin in ({text_bins}) and {days('executed_date')} "
                      "and residential_commercial_ind = 'Residential'"),
    }
    got = await asyncio.gather(*[api(*a) for a in calls.values()])
    return {k: int(g["n"]) for k, g in zip(calls, got)}


async def from_tools(client: Client, bin_: int) -> dict:
    async def ask(topic=None):
        r = await client.call_tool("get_building_history",
                                   {"bin": bin_} | ({"topic": topic} if topic else {}))
        assert not r.is_error, r.content
        return r.structured_content
    a, heat, pests = await ask(), await ask("heat"), await ask("pests")
    return {
        "violations": a["violations"]["violations"],
        "class C": a["violations"]["class_c_immediately_hazardous"],
        "open": a["violations"]["still_open"],
        "heat violations": heat["violations"]["violations"],
        "complaints": a["complaints"]["complaints"], "problems": a["complaints"]["problems"],
        "heat complaints": heat["complaints"]["complaints"],
        "pest complaints": pests["complaints"]["complaints"],
        "bedbug filings": a["bedbugs"]["filings"], "evictions": a["evictions"]["residential"],
        "_name": f"{a['building']['address']}, {a['building']['borough'].title()}",
    }


async def main() -> None:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    end = str(con.execute("SELECT min(downloaded) FROM data_info").fetchone()[0])
    picked = [r[0] for r in con.execute(
        """SELECT bin FROM (SELECT b.bin, b.boro, row_number() OVER (
             PARTITION BY b.boro ORDER BY hash(b.bin + 7)) AS k
           FROM buildings b JOIN building_summary s USING (bin)
           WHERE s.violations >= 10 AND s.complaints >= 5 AND record_status = 'Active')
         WHERE k <= CASE WHEN boro IN (1, 3) THEN 1 ELSE 2 END ORDER BY boro, k""").fetchall()]
    bins = HARD + picked
    aliases = {b: [r[0] for r in con.execute(
        "SELECT other_bin FROM bin_alias WHERE bin = ?", [b]).fetchall()] for b in bins}
    con.close()
    started, same, total, bad = time.time(), 0, 0, 0
    async with Client(server) as client:
        for b in bins:
            # The housing department's own building numbers, asked from the city, not from us
            r = await http.get(f"{API_BASE}/resource/kj4p-ruqc.json",
                               params={"bin": b, "recordstatus": "Active", "$select": "buildingid"})
            ids = [int(x["buildingid"]) for x in r.json()]
            city, ours = await asyncio.gather(from_city(ids, [b, *aliases[b]], end), from_tools(client, b))
            name = ours.pop("_name")
            diff = {k: (ours[k], city[k]) for k in city if ours[k] != city[k]}
            same, total, bad = same + len(city) - len(diff), total + len(city), bad + bool(diff)
            print(f"{'DIFFERENT' if diff else 'same'}  {name}: "
                  + ", ".join(f"{k} {v}" for k, v in ours.items()))
            if diff:
                print(f"    (ours, city): {diff}")
    print(f"{len(bins) - bad} of {len(bins)} buildings identical, {same} of {total} numbers, "
          f"data to {end}, {time.time() - started:.0f}s")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    asyncio.run(main())
