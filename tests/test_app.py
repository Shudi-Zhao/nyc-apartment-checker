import re

import pytest

from app.evidence import panel, safe
from evals.online import code_checks, sampled
from nyc_checker.limits import Limits, LocalCounter
from nyc_checker.mcp_server import compare_buildings, get_building_history

def call(name, result, **args):
    return {"name": name, "args": args, "result": result.model_dump_json(), "error": False}


def test_visit_limit_then_day_limit(tmp_path):
    limits = Limits(LocalCounter(tmp_path / "n.json"), per_visit=2, per_day=3)
    assert [limits.take("a") for _ in range(3)] == [None, None, "visit"]
    assert [limits.take("b") for _ in range(2)] == [None, "day"]


def test_counter_can_be_swapped():
    class Fake(dict):
        def add(self, day, key):
            self[key] = self.get(key, 0) + 1
            return self[key]
    assert Limits(Fake(), per_visit=1, per_day=9).take("a") is None


def test_links_and_pictures_from_records_are_not_shown():
    text = safe("![x](http://bad.example/a.png) [go](http://bad.example) https://bad.example/b $5 "
                "[data](https://data.cityofnewyork.us/d/wvxf-dwi5)")
    assert "bad.example" not in text
    assert "(https://data.cityofnewyork.us/d/wvxf-dwi5)" in text and "\\$5" in text


@pytest.mark.parametrize("text", [
    "[a](https://bad.example)", "[a](//bad.example)", "[a [b]](//bad.example)", "<https://bad.example>", "HTTPS://BAD.EXAMPLE/x",
    "ftp://bad.example", "www.bad.example", "me@bad.example", "[a][1]\n\n[1]: https://bad.example", "[a][1]\n\n[1]: //bad.example",
    "![a][1]\n\n[1]: //bad.example/x.png", "[a][1]\n\n[1]: javascript:alert(1)", "[a](javascript:alert(1))",
    "[a](https://data.cityofnewyork.us.bad.example/)", "[a](https://data.cityofnewyork.us@bad.example/)",
    "[![x][1]](https://data.cityofnewyork.us/d)\n\n[1]: //bad.example/x.png", "<img src=//bad.example/x>", "[a]\n\n[a]: /bad"])
def test_no_form_of_outside_link_survives(text):
    """Without a bare bracket, "<" or web address, Markdown has nothing left to make a link or picture from."""
    shown = safe(text)
    assert "bad.example" not in shown.lower() and "javascript:" not in shown
    rest = re.sub(r"(?<!\\)\[(?:\\.|[^\[\]\\])*\]\(https://data\.cityofnewyork\.us/[^)\s]*\)", "", shown)  # links to the city's data
    assert not re.search(r"(?<!\\)[\[\]<]", rest), rest


def test_ordinary_answers_are_left_alone():
    text = "**7 complaints** (2022-01-01 to 2026-12-27): 4 of 9 open.\n\n- Class C: 58\n- See https://data.cityofnewyork.us/d/wvxf-dwi5"
    assert safe(text) == text


@pytest.fixture
def bins():
    from nyc_checker.mcp_server import store
    with store().session() as db:
        return [r["bin"] for r in db.rows("SELECT bin FROM buildings WHERE homes > 5 ORDER BY bin LIMIT 2")]


def test_panel_shows_only_what_was_looked_up(bins):
    heat = panel([call("get_building_history", get_building_history(bins[0], "heat"), bin=bins[0])])[0]
    assert {r["Record"] for r in heat["table"]} >= {"Tenant complaints", "Violations"}
    assert not any("vict" in r["Record"] or "edbug" in r["Record"] for r in heat["table"])
    both = panel([call("compare_buildings", compare_buildings(bins, "heat"), bins=bins)])[0]
    assert both["title"] == "Side by side" and len(both["table"][0]) == 3
    assert heat["sources"] and both["sources"]


def answer(calls, text="", status="ok"):
    return {"text": text, "status": status, "tool_calls": calls, "model_calls": 2, "seconds": 3, "usd": 0.0005}


def test_live_checks_need_no_expected_facts(bins):
    one = [call("get_building_history", get_building_history(b, "heat"), bin=b) for b in bins]
    got = code_checks("Which is warmer?", answer(one, "It had 987654 complaints."))
    assert got["compared_by_size"] is False and got["numbers_grounded"] is False and got["finished"] is True
    assert code_checks("hello", answer([], "I can help with buildings.")).keys() == {
        "finished", "within_limits", "numbers_grounded"}


def test_sampling_is_steady_and_near_the_share():
    ids = [f"run-{i}" for i in range(4000)]
    assert 0.08 < sum(sampled(i, 0.1) for i in ids) / 4000 < 0.12
    assert sampled("a", 1.0) and not sampled("a", 0.0)


def test_a_follow_up_may_repeat_a_number_from_earlier():
    earlier = [{"question": "q", "text": "There are 96 open violations.", "tool_calls": []}]
    follow_up = answer([], "96 are still open.")
    assert code_checks("How many are open?", follow_up)["numbers_grounded"] is False
    assert code_checks("How many are open?", follow_up, earlier)["numbers_grounded"] is True


def test_monitor_raises_an_alert_only_past_a_limit():
    from evals.monitor import measure, trouble
    fine = measure([3, 4, 5], 0, [0.0004], {"live_finished": (20, 20), "live_judge_useful": (9, 10), "user_thumbs": (4, 5)})
    assert trouble(fine) == []
    bad = measure([3, 4, 50], 1, [0.0004], {"live_finished": (18, 20), "live_judge_useful": (5, 10), "user_thumbs": (1, 5)})
    assert set(trouble(bad)) == {"Failed or unfinished answers, share", "Slowest seconds", "Lowest code check, share passed",
                                 "Lowest judge score, share passed", "Thumbs up, share"}


def redis(handler):
    import httpx
    from nyc_checker.limits import RedisCounter
    return RedisCounter("https://counter.example", "secret-token", httpx.MockTransport(handler))


def test_hosted_counter_adds_in_one_step_and_expires():
    import json
    import httpx
    seen = []

    def handler(request):
        seen.append((request.url.path, json.loads(request.content), request.headers["authorization"]))
        return httpx.Response(200, json=[{"result": 7}, {"result": 1}])
    assert redis(handler).add("2027-01-01", "everyone") == 7
    path, commands, auth = seen[0]
    assert path == "/multi-exec" and auth == "Bearer secret-token"
    assert commands == [["INCR", "nyc:2027-01-01:everyone"], ["EXPIRE", "nyc:2027-01-01:everyone", 259200]]


@pytest.mark.parametrize("status, body", [(500, []), (200, {"error": "x"}), (200, [{"error": "WRONGTYPE"}])])
def test_no_answers_when_the_counter_is_broken(status, body, monkeypatch):
    import httpx
    from app import service
    from nyc_checker.agent import Conversation
    monkeypatch.setattr(service, "ask", lambda *a, **k: pytest.fail("the model was called"))
    limits = Limits(redis(lambda r: httpx.Response(status, json=body)))
    assert service.respond("Is it warm?", Conversation(), "v", limits).status == "limit_counter"


def test_hosted_without_a_counter_answers_nothing(monkeypatch):
    from app import service
    from nyc_checker.agent import Conversation
    monkeypatch.setenv("NYC_DB_URL", "https://example.com/db.gz")
    monkeypatch.delenv("UPSTASH_REDIS_REST_URL", raising=False)
    monkeypatch.setattr(service, "ask", lambda *a, **k: pytest.fail("the model was called"))
    assert service.respond("Is it warm?", Conversation(), "v", lambda: Limits()).status == "limit_counter"


def test_invited_and_public_questions_are_counted_apart(tmp_path):
    limits = Limits(LocalCounter(tmp_path / "n.json"), per_visit=1, per_day=1, invites=frozenset({"friend-code-1", "friend-code-2"}),
                    per_invite=2, invited_per_day=3)
    assert [limits.take("a") for _ in range(2)] == [None, "visit"] and limits.take("b") == "day"
    assert [limits.take("a", "friend-code-1") for _ in range(3)] == [None, None, "invite"]
    assert [limits.take("a", "friend-code-2") for _ in range(2)] == [None, "day"]
    assert limits.take("c", "wrong-code-99") == "day"  # a wrong code is an ordinary visit
    assert "friend-code" not in (tmp_path / "n.json").read_text()


def test_short_invite_codes_are_ignored(monkeypatch):
    from nyc_checker.limits import invites_from_settings
    monkeypatch.setenv("NYC_INVITE_CODES", "abc, long-enough-code ,")
    assert invites_from_settings() == {"long-enough-code"}


def test_database_download_is_checked(tmp_path, monkeypatch):
    import gzip
    import hashlib
    from contextlib import contextmanager

    import httpx
    from app import hosting
    data = b"pretend database" * 1000

    @contextmanager
    def stream(*a, **k):
        yield httpx.Response(200, content=gzip.compress(data), request=httpx.Request("GET", "https://example.com"))
    monkeypatch.setattr(hosting.httpx, "stream", stream)
    with pytest.raises(RuntimeError):
        hosting.fetch_database("https://example.com", tmp_path / "a/db", "0" * 64)
    assert not (tmp_path / "a/db").exists()
    hosting.fetch_database("https://example.com", tmp_path / "a/db", hashlib.sha256(data).hexdigest())
    assert (tmp_path / "a/db").read_bytes() == data


def test_notes_lose_names_but_keep_pests():
    from nyc_checker.data.public import clean
    common = set("DISCONTINUE THE ROOMING UNIT OCCUPIED BY ONE ADULT ABATE INFESTATION OF VERMIN AT YARD CALL TO SUPER WILL".split())
    assert clean("DISCONTINUE THE ROOMING UNIT OCCUPIED BY MR. WILL", common) == "DISCONTINUE THE ROOMING UNIT …"
    assert clean("OCCUPIED BY ONE ADULT ( XAVIERA 718-555-0100 )", common) == "OCCUPIED BY ONE ADULT ( … )"
    assert clean("CALL TO SUPER 7185550100 AT APT 3B YARD", common) == "CALL TO SUPER … AT … YARD"
    assert clean("ABATE THE INFESTATION OF MICEAT YARD", common) == "ABATE THE INFESTATION OF MICE YARD"
    assert clean("DISCONTINUE THE UNIT, TENANT NAME: WILL", common | {"TENANT", "NAME"}) == "DISCONTINUE THE UNIT, TENANT …"


@pytest.fixture
def page():
    from pathlib import Path

    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(Path(__file__).parents[1] / "app/main.py"), default_timeout=30).run()


@pytest.fixture
def ask(page):
    return page.switch_page("pages/ask.py").run()


def check(page, address, where=""):
    page.text_input(key=f"{where}address").set_value(address)
    next(b for b in page.button if b.label == "Check").click()
    return page.run()


def test_page_shows_the_building_and_its_counts(ask):
    page = ask
    check(page, "1410 Prospect Ave")
    assert not page.exception
    shown = " ".join(h.proto.body for h in page.get("html"))
    assert "1410 Prospect Avenue" in shown and '<dd class="n">151</dd>' in shown and "34 still open" in shown


def test_page_shows_a_saved_example(ask):
    page = ask
    page.button(key="example-1").click().run()
    assert not page.exception and len(page.chat_message) == 2


@pytest.mark.parametrize("where", ["", "map_"])
def test_address_without_records_says_why(page, monkeypatch, where):
    if not where:
        page.switch_page("pages/ask.py").run()
    from nyc_checker import mcp_server
    b = mcp_server.Building(bin=None, address="473 73 STREET", borough="BROOKLYN")
    monkeypatch.setattr("app.parts.find_building", lambda *a: mcp_server.FoundBuilding(
        status="candidates", reason="", notes=[], building=None, candidates=[b], sources=[]))
    check(page, "473 73rd street", where)
    assert not page.exception and "not in the housing department's building list" in page.info[0].value
    assert not any("73 Street" in b.label for b in page.button)


def test_building_html_escapes_text():
    from app.evidence import building_html
    assert "<script" not in building_html({"address": "<script>x", "borough": "BRONX", "homes": None, "year_built": None}).lower()


def test_first_page_is_the_map_and_hands_a_building_to_the_chat(page):
    assert not page.exception
    check(page, "1410 Prospect Ave", "map_")
    assert not page.exception
    assert "1410 Prospect Avenue" in " ".join(h.proto.body for h in page.get("html"))
    next(b for b in page.button if b.label == "Ask about this building").click().run()
    assert not page.exception and page.session_state.building["address"] == "1410 PROSPECT AVENUE"


def test_map_file_is_complete_and_in_the_city():
    from pathlib import Path

    import numpy as np
    with np.load(Path(__file__).parents[1] / "app/map.npz") as p:
        assert len(p["bbl"]) == len(p["lon"]) == len(p["lat"]) == len(p["status"]) == len(set(p["bbl"].tolist()))
        assert p["placed"] <= p["buildings"] and set(p["status"].tolist()) == {0, 1, 2}
        assert 40.4 < p["lat"].min() and p["lat"].max() < 41 and -74.3 < p["lon"].min() and p["lon"].max() < -73.6
        assert set(p.files) == {"bbl", "lon", "lat", "status", "buildings", "placed"}  # nothing else gets published
