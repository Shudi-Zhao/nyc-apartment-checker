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
