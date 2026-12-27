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
from app.evidence import panel, safe
from app.parts import address_form, scroll_to, search, show_building, style
from app.service import respond, thumbs
from nyc_checker import config
from nyc_checker.agent import Conversation
from nyc_checker.limits import Limits, invites_from_settings

st.set_page_config(page_title="NYC Apartment Checker", page_icon=":material/apartment:")
style()
hosting.prepare()
state = st.session_state
if "conversation" not in state:
    state.update(visit=uuid.uuid4().hex, conversation=Conversation(), turns=[], building=None, told=None, found=None)
if "from_map" in state:  # chosen on the map page
    state.update(building=state.pop("from_map"), found=None)


SUGGESTED = ["Has the heat been a problem?", "Any mice or roaches?", "Any bedbugs?", "What is still not fixed?"]


@st.cache_data
def examples() -> list[dict]:
    return json.loads((Path(__file__).parent / "examples.json").read_text())


@st.cache_resource
def limits() -> Limits:
    return Limits(invites=invites_from_settings())


def look_up() -> None:
    state.found = search(state.address, state.borough)
    state.building = state.found["building"] if state.found else None
    if state.found and len(state.found["candidates"]) == 1 and state.found["candidates"][0]["bin"] is None:
        choose(state.found["candidates"][0])  # nothing to choose between: say why it has no records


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
    name = f"{b['address'].title()}, {b['borough'].title()}" if b else None
    if not b or state.told == name or re.search(r"\b\d+[\d-]*\s+[A-Za-z]", question):
        return question
    state.told = name
    return f"{question}\n\n(The building I mean: {name})"


def ask(question: str) -> None:
    state.asked = question


def records(cards: list[dict]) -> None:
    for card in cards:
        st.markdown(f"**{card['title']}**  \n{card['topic']}, {card['period']}")
        st.table(card["table"], hide_index=True)
    sources = {s["dataset_id"]: s for card in cards for s in card["sources"]}
    for s in sources.values():
        st.caption(f"[{s['dataset']}]({s['url']}), downloaded {s['data_date']}")


with st.container(key="top"):
    st.title("Check a building before you rent")
    st.markdown("See what New York City has on record about heat, pests, violations, bedbugs and evictions.")

address_form(look_up)
st.page_link("pages/map.py", label="Or find it on the map", icon=":material/map:")

if state.building:
    show_building(state.building)
elif state.found and state.found["candidates"]:
    st.markdown("**Which one do you mean?**")
    with st.container(horizontal=True):
        for i, c in enumerate(state.found["candidates"]):
            st.button(f"{c['address'].title()}, {c['borough'].title()}", key=f"pick-{i}", on_click=choose, args=(c,))
elif state.found:
    st.warning("No building found at that address. Check the house number, or add the borough.", icon=":material/search_off:")

with st.container(key="talk"):
    for n, t in enumerate(state.turns):
        with st.container(key=f"turn-{n}"):
            with st.container(key=f"q-{n}"), st.chat_message("user"):
                st.markdown(safe(t["question"]))
            with st.chat_message("assistant"):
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

    if not state.turns:
        st.subheader("Ask about this building" if state.building else "Ask a question")
    # Inside a container on purpose: at the end of the page Streamlit pins the box to the window and keeps pulling the
    # page down, so on a phone people missed the title and the start of answers.
    question = st.chat_input("Ask a follow-up" if state.turns else "Is the heat reliable? Any mice?",
                             max_chars=config.MAX_QUESTION_CHARS - 200) or state.pop("asked", None)
    if state.building and state.building["bin"] and not state.turns:
        with st.container(horizontal=True, gap="small"):
            for i, q in enumerate(SUGGESTED):
                st.button(q, key=f"ask-{i}", on_click=ask, args=(q,))
    if state.turns:
        st.button("Start over", on_click=start_over, icon=":material/restart_alt:", type="tertiary")
    if invites_from_settings():
        with st.expander("Have an invite code?"):
            code = st.text_input("Invite code", type="password", max_chars=60, label_visibility="collapsed")
            state.invite = code.strip() if code.strip() in invites_from_settings() else None
            if code:
                st.caption(f"Accepted. You have {config.QUESTIONS_PER_INVITE} questions a day." if state.invite
                           else "That code is not on the list.")

if question:
    with waiting, st.container(key=f"turn-{len(state.turns)}"):
        with st.container(key=f"q-{len(state.turns)}"), st.chat_message("user"):
            st.markdown(safe(question))
        scroll_to(f"turn-{len(state.turns)}")
        with st.chat_message("assistant"), st.spinner("Looking up city records"):
            try:
                a = respond(with_building(question), state.conversation, state.visit, limits, code=state.get("invite"))
                turn = {"text": a.text, "tool_calls": a.tool_calls, "run_id": a.run_id}
            except Exception:  # shown in plain words here; the details are in the log and the trace
                logging.exception("The app could not answer")
                turn = {"text": "Something went wrong on our side. Please try again.", "tool_calls": [], "run_id": ""}
    state.turns.append({"question": question, **turn})
    st.rerun()

if not state.turns and not state.building:
    st.subheader("See example answers")
    for i, e in enumerate(examples()):
        if i % 2 == 0:
            pair = st.columns(2)
        pair[i % 2].button(e["question"], key=f"example-{i}", on_click=show_example, args=(e,), width="stretch")

st.divider()
st.caption("**NYC Apartment Checker.** Questions are recorded to check quality, so leave out names and personal details. "
           "Answers are written by AI from [NYC Open Data](https://opendata.cityofnewyork.us) and can be wrong. This is not "
           "legal advice, and the City of New York does not run or endorse this page.")
