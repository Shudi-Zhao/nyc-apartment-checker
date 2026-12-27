"""The map page, at /map: every building in our data that the city gives a place for."""

import sys
from pathlib import Path

import numpy as np
import streamlit as st

try:
    from app import hosting
except ModuleNotFoundError:  # started by a host, with only the app folder on the path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from app import hosting
from app.parts import address_form, scroll_to, search, show_building, style
from nyc_checker.mcp_server import load_building, store

APP = Path(__file__).resolve().parents[1]
st.set_page_config(page_title="Building map, NYC Apartment Checker", page_icon=":material/map:")
style()
hosting.prepare()
state = st.session_state
for name in ("map_lot", "map_building", "map_found"):
    state.setdefault(name, None)


@st.cache_resource
def points() -> dict:
    with np.load(APP / "map.npz") as f:
        p = {k: f[k] for k in f.files}
    lonlat = np.column_stack([p["lon"], p["lat"]]).astype("<f4")
    p["packed"] = np.uint32(len(lonlat)).tobytes() + lonlat.tobytes() + p["status"].astype("u1").tobytes()
    p["order"] = np.argsort(p["bbl"])
    return p


def place_of(bbl: int | None) -> int | None:
    """The number of a lot's point on the map."""
    p = points()
    i = int(np.searchsorted(p["bbl"], bbl or 0, sorter=p["order"]))
    return int(p["order"][i]) if i < len(p["order"]) and p["bbl"][p["order"][i]] == bbl else None


@st.cache_data(max_entries=500)
def on_lot(bbl: int) -> list[dict]:
    with store().session() as db:
        found = db.rows("SELECT bin FROM buildings WHERE bbl = ? ORDER BY homes DESC NULLS LAST, address, bin", [bbl])
        return [load_building(db, r["bin"])[0].model_dump(mode="json") for r in found]


def picked() -> None:
    i = state.city_map.picked
    if isinstance(i, int) and 0 <= i < len(points()["bbl"]):
        state.update(map_lot=int(points()["bbl"][i]), map_building=None, map_found=None)


def look_up() -> None:
    state.map_found = search(state.map_address, state.map_borough)
    b = state.map_found["building"] if state.map_found else None
    if state.map_found and len(state.map_found["candidates"]) == 1 and state.map_found["candidates"][0]["bin"] is None:
        return choose(state.map_found["candidates"][0])  # nothing to choose between: say why it has no records
    state.map_building, state.map_lot = b, b["bbl"] if b else None


def choose(b: dict) -> None:
    state.update(map_building=b, map_lot=b["bbl"], map_found=None)


# Two components, so that a click does not send all the points again.
send_points = st.components.v2.component("building_points", js="""
    if (!window.nycPoints) { const p = window.nycPoints = {}; p.promise = new Promise((done) => { p.resolve = done; }); }
    export default function ({ data }) { window.nycPoints.resolve(data); }""")
city_map = st.components.v2.component("building_map", html='<div class="map" role="region" aria-label="Map of buildings"></div>',
                                      css=".map { height: min(62vh, 640px); border-radius: 14px; overflow: hidden; background: #edf3f0; }",
                                      js=(APP / "map.js").read_text(), isolate_styles=False)

st.page_link("main.py", label="Ask a question", icon=":material/arrow_back:")
with st.container(key="top"):
    st.title("Explore buildings on the map")
    st.markdown(f"The {int(points()['placed']):,} buildings you can look up here. Zoom in and click a dot to see its records.")
address_form(look_up, "map_")
if state.map_found and not state.map_building:
    if state.map_found["candidates"]:
        st.markdown("**Which one do you mean?**")
        with st.container(horizontal=True):
            for n, c in enumerate(state.map_found["candidates"]):
                st.button(f"{c['address'].title()}, {c['borough'].title()}", key=f"map-pick-{n}", on_click=choose, args=(c,))
    else:
        st.warning("No building found at that address. Check the house number, or add the borough.",
                   icon=":material/search_off:")

st.html("""<ul class="legend"><li class="open-c">Open violation, immediately hazardous</li><li class="open">Other open violation</li>
<li>No open violation on record</li></ul>""")
send_points(data=points()["packed"], key="building_points", height=1)
city_map(data={"selected": place_of(state.map_lot)}, key="city_map", on_picked_change=picked)

if state.map_lot or state.map_building:
    with st.container(key="picked"):
        here = on_lot(state.map_lot) if state.map_lot else []
        building = state.map_building or (here[0] if here else None)
        if not state.map_building and len(here) > 1:
            building = st.selectbox(f"{len(here)} buildings share this place", here, key=f"lot-{state.map_lot}",
                                    format_func=lambda b: b["address"].title())
        if building:
            show_building(building)
            if place_of(building["bbl"]) is None:
                st.caption("The city gives no place for this building, so it is not on the map.")
            if building["bin"] and st.button("Ask about this building", type="primary", icon=":material/chat:"):
                state.from_map = building
                st.switch_page("main.py")
    scroll_to("picked", "nearest")

st.divider()
st.caption("Colors show violations the city lists as open on the day the data was downloaded. They are not a rating: large "
           "buildings collect more violations, and some problems are never reported. Buildings on one tax lot share a dot. "
           f"{int(points()['buildings'] - points()['placed']):,} buildings have no place in the city's data and are not shown. "
           "Records and places: [NYC Open Data](https://opendata.cityofnewyork.us). The City of New York does not run or "
           "endorse this page.")
