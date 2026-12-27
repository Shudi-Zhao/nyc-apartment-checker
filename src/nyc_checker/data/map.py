"""Where the buildings are, for the map page. Run: make map

One point per tax lot, from the city's coordinates (PLUTO). A lot can hold several buildings, and then shares one point.
The result has no names, apartments or notes: only places, lot numbers and whether violations are open.
"""

from pathlib import Path

import duckdb
import httpx
import numpy as np

from nyc_checker import config

URL = "https://data.cityofnewyork.us/resource/64uk-42ks.csv?$select=bbl,latitude,longitude&$limit=2000000"
OUT = Path(__file__).resolve().parents[3] / "app" / "map.npz"


def main() -> None:
    lots = config.LOCAL_DIR / "map" / "lots.csv"
    if not lots.exists():
        lots.parent.mkdir(parents=True, exist_ok=True)
        with httpx.stream("GET", URL, timeout=300) as r, open(lots, "wb") as f:
            r.raise_for_status()
            for part in r.iter_bytes():
                f.write(part)
    with duckdb.connect(str(config.DB_PATH), read_only=True) as db:
        all_, placed = db.execute("""SELECT count(*), count(l.bbl) FROM buildings b LEFT JOIN
            (SELECT CAST(bbl AS DOUBLE)::BIGINT bbl FROM read_csv(?) WHERE latitude IS NOT NULL) l USING (bbl)""",
                                  [str(lots)]).fetchall()[0]
        # Mixed order: with the serious ones drawn last, they covered the others and the whole city looked red.
        points = db.execute("""
            WITH l AS (SELECT CAST(bbl AS DOUBLE)::BIGINT bbl, latitude, longitude FROM read_csv(?) WHERE latitude IS NOT NULL)
            SELECT bbl, any_value(longitude)::FLOAT lon, any_value(latitude)::FLOAT lat,
                   max(CASE WHEN s.open_class_c > 0 THEN 2 WHEN s.open_violations > 0 THEN 1 ELSE 0 END)::UTINYINT status
            FROM buildings JOIN l USING (bbl) JOIN building_summary s USING (bin)
            GROUP BY bbl ORDER BY hash(bbl)""", [str(lots)]).fetchnumpy()
    np.savez_compressed(OUT, buildings=all_, placed=placed, **{k: np.asarray(v) for k, v in points.items()})
    print(f"{placed:,} of {all_:,} buildings are on the map, as {len(points['bbl']):,} points. {OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
