"""Parts that both pages show."""

from pathlib import Path

import streamlit as st

from app.evidence import building_html
from nyc_checker.mcp_server import find_building, get_building_history

BOROUGHS = ["Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island"]


def style() -> None:
    st.html(Path(__file__).parent / "style.css")


@st.cache_data(max_entries=500)
def overview(bin_: int) -> dict:
    return get_building_history(bin_).model_dump(mode="json")


def search(typed: str, borough: str | None) -> dict | None:
    """The address box. Uses the database only, so it costs nothing and is not limited."""
    typed = typed.strip()
    return find_building(typed[:200], borough).model_dump(mode="json") if typed else None


def address_form(on_click, prefix: str = "") -> None:
    with st.form(f"{prefix}find", border=False):
        address, borough, go = st.columns([5, 3, 2], vertical_alignment="bottom")
        address.text_input("Address", key=f"{prefix}address", placeholder="1866 Ocean Avenue", max_chars=200)
        borough.selectbox("Borough", BOROUGHS, index=None, key=f"{prefix}borough", placeholder="Any borough")
        go.form_submit_button("Check", on_click=on_click, type="primary", width="stretch")


def show_building(b: dict) -> None:
    if b["bin"]:
        seen = overview(b["bin"])
        st.html(building_html(b, seen))
        st.caption(f"City records from {seen['period_start']} to {seen['period_end']}. Few records does not prove a building "
                   "is problem-free: some problems are never reported.")
        return
    st.html(building_html(b))
    st.info("This address exists, but it is not in the housing department's building list, so its records "
            "cannot be looked up here. That is common for one and two family homes. It can also be a side entrance of a "
            "building listed under another address. It does not mean the building is problem-free.", icon=":material/info:")


def scroll_to(target: str, block: str = "start") -> None:
    """Bring a part of the page into view, once it is laid out. Only our own fixed names are passed in,
    never visitors' text."""
    st.html(f"""<script>
        setTimeout(() => {{
            const part = document.querySelector(".st-key-{target}");
            if (part) {{ part.style.scrollMargin = "1.5rem"; part.scrollIntoView({{behavior: "smooth", block: "{block}"}}); }}
        }}, 300);
        </script>""", unsafe_allow_javascript=True)
