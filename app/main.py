"""Starts the app and picks the page: the map at /, questions at /ask. Run: make app"""

import sys
from pathlib import Path

import streamlit as st

try:
    from app import hosting
except ModuleNotFoundError:  # started by a host, with only this folder on the path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app import hosting
from app.parts import style

hosting.prepare()
home = st.Page("pages/home.py", title="NYC Apartment Checker", icon=":material/apartment:", default=True)
ask = st.Page("pages/ask.py", title="Ask about a building, NYC Apartment Checker", icon=":material/apartment:", url_path="ask")
# The map was first published at /map, and that link was shared.
old_link = st.Page(lambda: st.switch_page(home), title="NYC Apartment Checker", url_path="map")
page = st.navigation([home, ask, old_link], position="hidden")
style()
page.run()
