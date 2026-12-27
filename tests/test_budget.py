import pytest

from nyc_checker.budget import Budget, BudgetExceeded, cost

LUNA = "gpt-6-luna"


def test_cost_counts_cached_and_written_tokens_at_their_own_price():
    usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000,
             "input_token_details": {"cache_read": 400_000, "cache_creation": 200_000}}
    assert cost(LUNA, usage) == pytest.approx(0.4 * 0.10 + 0.4 * 0.01 + 0.2 * 0.125 + 0.50)


def test_stops_before_the_limit(tmp_path):
    b = Budget(tmp_path / "log", limit=0.01)
    b.reserve(LUNA, 0.006, "test")
    with pytest.raises(BudgetExceeded):
        b.reserve(LUNA, 0.006, "test")
    assert b.spent() == pytest.approx(0.006)


def test_real_cost_replaces_the_reservation(tmp_path):
    b = Budget(tmp_path / "log", limit=0.01)
    key = b.reserve(LUNA, 0.009, "test")
    b.settle(key, LUNA, "test", {"input_tokens": 1000, "output_tokens": 100})
    assert b.spent() == pytest.approx(0.00015)
    assert Budget(tmp_path / "log", limit=0.01).spent() == b.spent()  # survives a restart
