"""Time every tool through the MCP client, including the buildings with most records."""

import asyncio
import statistics
import sys
import time

import duckdb
from mcp import Client

from nyc_checker.config import DB_PATH
from nyc_checker.mcp_server import server


async def main() -> None:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    heavy = [r[0] for r in con.execute("SELECT bin FROM building_summary ORDER BY violations + "
                                       "problems DESC LIMIT 25").fetchall()]
    normal = con.execute("SELECT bin, address, boro FROM buildings WHERE record_status = 'Active' "
                         "ORDER BY hash(bin) LIMIT 75").fetchall()
    con.close()
    bins = heavy + [r[0] for r in normal]
    calls = [("find_building", {"address": a, "borough": str(b)}) for _, a, b in normal]
    calls += [("find_building", {"address": f"{n} Brodway"}) for n in range(100, 1100, 50)]
    for topic in (None, "heat", "pests", "violations", "bedbugs", "evictions"):
        calls += [("get_building_history", {"bin": b} | ({"topic": topic} if topic else {}))
                  for b in bins]
    calls += [("compare_buildings", {"bins": bins[i:i + 5]}) for i in range(0, 100, 5)]
    calls += [("get_data_info", {})] * 20
    times: dict[str, list[float]] = {}
    started = time.perf_counter()
    async with Client(server) as client:
        await client.call_tool("find_building", {"address": calls[0][1]["address"]})
        print(f"first call, including opening the database: {(time.perf_counter() - started) * 1000:.0f} ms")
        for name, args in calls:
            t = time.perf_counter()
            r = await client.call_tool(name, args)
            assert not r.is_error, (name, args, r.content)
            times.setdefault(name, []).append((time.perf_counter() - t) * 1000)
    for name, ms in times.items():
        ms.sort()
        print(f"{name}: {len(ms)} calls, typical {statistics.median(ms):.0f} ms, "
              f"95% under {ms[int(len(ms) * .95)]:.0f} ms, slowest {ms[-1]:.0f} ms")
    sys.exit(1 if max(max(m) for m in times.values()) >= 1000 else 0)


if __name__ == "__main__":
    asyncio.run(main())
