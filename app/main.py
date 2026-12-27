"""The page. Run: make app"""

import json
import logging
import re
import sys
import uuid
from pathlib import Path

import streamlit as st

try:
    from app import hosting
except ModuleNotFoundError:  # started by a host, with only this folder on the path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app import hosting
from app.evidence import history_rows, panel, safe
from app.service import respond, thumbs
from nyc_checker import config
from nyc_checker.agent import Conversation
from nyc_checker.limits import Limits, invites_from_settings
from nyc_checker.mcp_server import find_building, get_building_history

st.set_page_config(page_title="NYC Apartment Checker", page_icon=":material/apartment:", layout="wide")
hosting.prepare()
state = st.session_state
if "conversation" not in state:
    state.update(visit=uuid.uuid4().hex, conversation=Conversation(), turns=[], building=None, told=None, found=None)


@st.cache_data
def examples() -> list[dict]:
    return json.loads((Path(__file__).parent / "examples.json").read_text())


@st.cache_resource
def limits() -> Limits:
    return Limits(invites=invites_from_settings())


@st.cache_data
def overview(bin_: int) -> dict:
    return get_building_history(bin_).model_dump(mode="json")


def look_up() -> None:
    """The address box. Uses the database only, so it costs nothing and is not limited."""
    typed = state.address.strip()
    state.found = find_building(typed[:200], state.borough).model_dump(mode="json") if typed else None
    state.building = state.found["building"] if state.found else None


def choose(building: dict) -> None:
    state.building, state.found = building, None


def show_example(e: dict) -> None:
    state.turns.append({**e, "saved": True})


def start_over() -> None:
    state.update(conversation=Conversation(), turns=[], told=None)


def on_thumbs(run_id: str) -> None:
    if state[f"thumbs-{run_id}"] is not None:
        thumbs(run_id, bool(state[f"thumbs-{run_id}"]))


def with_building(question: str) -> str:
    """Adds the building from the address box, once, unless the question names an address itself."""
    b = state.building
    if not b or state.told == b["bin"] or re.search(r"\b\d+[\d-]*\s+[A-Za-z]", question):
        return question
    state.told = b["bin"]
    return f"{question}\n\n(The building I mean: {b['address'].title()}, {b['borough'].title()})"


def scroll_to(target: str) -> None:
    """Bring a part of the page to the top of the window, once it is laid out. Only our own fixed names are passed in,
    never visitors' text."""
    st.html(f"""<script>
        setTimeout(() => {{
            const part = document.querySelector(".st-key-{target}");
            if (part) {{ part.style.scrollMarginTop = "5rem"; part.scrollIntoView({{behavior: "smooth", block: "start"}}); }}
        }}, 300);
        </script>""", unsafe_allow_javascript=True)


def records(cards: list[dict]) -> None:
    for card in cards:
        st.markdown(f"**{card['title']}**  \n{card['topic']}, {card['period']}")
        st.table(card["table"], hide_index=True)
    sources = {s["dataset_id"]: s for card in cards for s in card["sources"]}
    for s in sources.values():
        st.caption(f"[{s['dataset']}]({s['url']}), downloaded {s['data_date']}")


with st.container(key="top"):
    st.title("NYC Apartment Checker")
st.markdown("Ask what the city's records say about a building before you rent there.")
chat, side = st.columns([5, 3], gap="large")

with side:
    st.subheader("Building")
    with st.form("find", border=False):
        st.text_input("Address", key="address", placeholder="1866 Ocean Avenue", max_chars=200)
        st.selectbox("Borough", ["Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island"], index=None,
                     key="borough", placeholder="Any borough")
        st.form_submit_button("Find building", on_click=look_up, width="stretch")
    if state.found and not state.building:
        if state.found["candidates"]:
            st.markdown("Which one do you mean?")
            for i, c in enumerate(state.found["candidates"]):
                st.button(f"{c['address'].title()}, {c['borough'].title()}", key=f"pick-{i}", on_click=choose, args=(c,),
                          disabled=c["bin"] is None, width="stretch")
        else:
            st.markdown("No building found at that address. Check the house number, or add the borough.")
    if state.building:
        b = state.building
        st.markdown(f"**{b['address'].title()}, {b['borough'].title()}**  \n" + ", ".join(filter(None, [
            f"{b['homes']} homes" if b["homes"] else None, f"built {b['year_built']}" if b["year_built"] else None])))
        if b["bin"]:
            seen = overview(b["bin"])
            st.table([{"Record": k, "Count": v} for k, v in history_rows(seen)], hide_index=True)
            st.caption(f"{seen['period_start']} to {seen['period_end']}. Few records does not prove a building is "
                       "problem-free: some problems are never reported.")
        else:
            st.caption("The city lists this address without a building ID, so its records cannot be looked up.")
    if invites_from_settings():
        with st.expander("Have an invite code?"):
            code = st.text_input("Invite code", type="password", max_chars=60, label_visibility="collapsed")
            state.invite = code.strip() if code.strip() in invites_from_settings() else None
            if code:
                st.caption(f"Accepted. You have {config.QUESTIONS_PER_INVITE} questions a day." if state.invite
                           else "That code is not on the list.")

with chat:
    if not state.turns:
        st.subheader("Saved examples")
        for i, e in enumerate(examples()):
            st.button(e["question"], key=f"example-{i}", on_click=show_example, args=(e,), width="stretch")
    for n, t in enumerate(state.turns):
        with st.container(key=f"turn-{n}"):
            with st.chat_message("user", avatar=":material/person:"):
                st.markdown(safe(t["question"]))
            with st.chat_message("assistant", avatar=":material/apartment:"):
                st.markdown(safe(t["text"]))
                if t.get("saved"):
                    st.caption(f"Saved example, answered {t['answered']} by version {t['version']}")
                if cards := panel(t["tool_calls"]):
                    with st.expander("Records behind this answer"):
                        records(cards)
                if t.get("run_id"):
                    st.feedback("thumbs", key=f"thumbs-{t['run_id']}", on_change=on_thumbs, args=(t["run_id"],))
    waiting = st.empty()
    scroll_to(f"turn-{len(state.turns) - 1}" if state.turns else "top")
    # Inside the column on purpose: at the end of the page Streamlit pins the box to the window and keeps pulling the
    # page down, so on a phone people missed the title and the start of answers.
    question = st.chat_input("Ask about heat, pests, violations, bedbugs or evictions",
                             max_chars=config.MAX_QUESTION_CHARS - 200)
    if state.turns:
        st.button("Start over", on_click=start_over, icon=":material/restart_alt:")

if question:
    with waiting, st.container(key=f"turn-{len(state.turns)}"):
        with st.chat_message("user", avatar=":material/person:"):
            st.markdown(safe(question))
        scroll_to(f"turn-{len(state.turns)}")
        with st.chat_message("assistant", avatar=":material/apartment:"), st.spinner("Looking up city records"):
            try:
                a = respond(with_building(question), state.conversation, state.visit, limits, code=state.get("invite"))
                turn = {"text": a.text, "tool_calls": a.tool_calls, "run_id": a.run_id}
            except Exception:  # shown in plain words here; the details are in the log and the trace
                logging.exception("The app could not answer")
                turn = {"text": "Something went wrong on our side. Please try again.", "tool_calls": [], "run_id": ""}
    state.turns.append({"question": question, **turn})
    st.rerun()

st.caption("Questions are recorded to check quality, so leave out names and personal details. Answers are written by "
           "AI from [NYC Open Data](https://opendata.cityofnewyork.us) and can be wrong. This is not legal advice, and "
           "the City of New York does not run or endorse this page.")
