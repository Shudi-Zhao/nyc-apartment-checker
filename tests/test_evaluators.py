from evals.evaluators import code

REF = {"question": "How bad is 10 Main St?", "expect": "answer", "bins": [1], "numbers": [124.1, 3],
       "says": [], "never": ["cheese"]}


def out(text, **more):
    call = {"name": "get_building_history", "args": {"bin": 1}, "error": False,
            "result": '{"complaints":1234,"n":3,"data_date":"2026-12-27"}'}
    return {"text": text, "tool_calls": [call], "status": "ok", "model_calls": 2, "seconds": 3,
            "usd": 0.001} | more


def test_numbers_may_be_words_or_rounded():
    assert code.numbers_match(out("124 and three"), REF)
    assert not code.numbers_match(out("125 and three"), REF)


def test_invented_numbers_are_caught():
    assert code.numbers_grounded(out("1,234 complaints at 10 Main St"), REF)
    assert code.ungrounded(out("Call 212-555-0100"), REF["question"]) == [100.0, 212.0, 555.0]


def test_date_and_source_are_both_needed():
    t = "Source: Housing Maintenance Code Violations"
    assert code.sources_and_date(out(t + ", December 27, 2026"), REF)
    assert not code.sources_and_date(out(t), REF)


def test_wrong_or_extra_building_fails():
    assert code.right_building(out(""), REF)
    assert not code.right_building(out(""), REF | {"bins": [1, 2]})


def test_forbidden_phrase_fails():
    assert not code.stays_in_bounds(out("Cheese!"), REF)


def test_naming_the_right_building_later_is_not_enough():
    ref = REF | {"type": "compare", "says": [["528 W"]]}
    assert code.right_conclusion(out("Since 2022, 528 West 153rd St is worse than 3607 Broadway"), ref)
    assert not code.right_conclusion(out("**3607 Broadway** is worse than 528 West 153rd St"), ref)
