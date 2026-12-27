import asyncio
import json
from types import SimpleNamespace

from langchain_core.messages import HumanMessage, ToolMessage

from nyc_checker.agent import CompareFirst, ConfirmBuilding


def found(match=None, candidates=()):
    return ToolMessage(json.dumps({"building": match and {"bin": match},
                                   "candidates": [{"bin": b} for b in candidates]}),
                       name="find_building", tool_call_id="1")


def looks_up(messages, check=ConfirmBuilding, **args):
    async def handler(_):
        return "done"
    request = SimpleNamespace(tool_call={"name": "get_building_history", "args": args, "id": "2"},
                              state={"messages": messages})
    return asyncio.run(check().awrap_tool_call(request, handler)) == "done"


def test_certain_match_is_looked_up():
    assert looks_up([HumanMessage("q"), found(match=1)], bin=1)


def test_suggested_building_is_refused_alone_or_in_a_comparison():
    messages = [HumanMessage("q"), found(match=1), found(candidates=[2, 3])]
    assert not looks_up(messages, bin=2)
    assert not looks_up(messages, bins=[1, 3])


def test_suggested_building_is_allowed_once_the_user_has_replied():
    assert looks_up([HumanMessage("q"), found(candidates=[2]), HumanMessage("yes, that one")], bin=2)


def test_two_buildings_must_be_compared_before_single_look_ups():
    two = [HumanMessage("q"), found(match=1), found(match=2)]
    compared = ToolMessage("{}", name="compare_buildings", tool_call_id="3")
    refused = ToolMessage("no", name="compare_buildings", tool_call_id="3", status="error")
    assert not looks_up(two, CompareFirst, bin=1)
    assert not looks_up([*two, refused], CompareFirst, bin=1)
    assert looks_up([*two, compared], CompareFirst, bin=1)


def test_one_building_or_a_new_question_needs_no_comparison():
    assert looks_up([HumanMessage("q"), found(match=1), found(match=1)], CompareFirst, bin=1)
    assert looks_up([HumanMessage("q"), found(match=1), HumanMessage("and this one?"), found(match=2)], CompareFirst, bin=2)
