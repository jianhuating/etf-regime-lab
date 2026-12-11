from decimal import Decimal

import pytest

from scripts.r03a_actions import quality
from scripts.r03a_core import (
    admit_ohlc,
    calendar_state,
    field_comparison,
    official_cash,
    unique,
)
from scripts.r03a_windows import exclusion_state, nonoverlap, pair_window


def test_crosschecked_prices_have_exact_reporting_precision():
    assert field_comparison("close", "30.50", "30.5")[:2] == (
        "EXACT_MATCH",
        Decimal("30.5"),
    )
    assert field_comparison("close", "30.51", "30.5")[:2] == (
        "UNEXPLAINED_DIFFERENCE",
        None,
    )


def test_volume_scope_is_separate():
    assert field_comparison("volume", "1,000", 1000)[0] == "EXACT_MATCH"
    assert (
        field_comparison("volume", "1,000", 1000, volume_scope=False)[0]
        == "NOT_COMPARABLE"
    )
    assert field_comparison("volume", "1000.5", 1000)[0] == "UNAVAILABLE"


def test_unilateral_value_is_not_a_match():
    assert field_comparison("open", None, "7")[0] == "VENDOR_ONLY"
    assert field_comparison("open", "7", None)[0] == "OFFICIAL_ONLY"


def test_market_calendar_is_independent_of_missing_bar():
    assert calendar_state(None, False) == "UNKNOWN"
    assert calendar_state(False, False) == "MARKET_CLOSED"
    assert calendar_state(False, True) == "UNKNOWN"
    assert calendar_state(True, False) == "TRADABLE_MISSING"
    assert calendar_state(True, False, suspended=True) == "SUSPENDED"
    assert calendar_state(True, True, price=None) == "NO_EXECUTION"


def test_quarantine_does_not_lose_close_for_missing_volume():
    row = {"open": 10, "close": 11, "high": 9, "low": 10, "volume": None}
    assert admit_ohlc(row)["high"] is None
    assert row["close"] == 11


def test_duplicate_keys_and_announcements_fail():
    with pytest.raises(ValueError, match="duplicate"):
        unique([{"date": "d"}, {"date": "d"}], "date")
    html = "<tr><td>0050</td><td>fund</td><td>2017/07/31</td><td>2017/08/31</td><td>0.7</td><td>2017</td></tr>"
    assert official_cash(html)["2017-07-31"]["cash"] == Decimal("0.7")
    with pytest.raises(ValueError, match="duplicate"):
        official_cash(html * 2)


def test_c3_can_pass_while_provisional_history_missing():
    assert quality(True, True, "verified", False) == {
        "C1": True,
        "C2": True,
        "C3": True,
        "C4": False,
    }
    assert not quality(True, True, None, False)["C3"]


@pytest.mark.parametrize("h", [5, 20, 60])
def test_actual_window_phases_and_boundaries(h):
    assert pair_window(10, h, "close_risk") == (10, 10 + h, "13:30", "13:30")
    assert pair_window(10, h, "open_return") == (11, 11 + h, "09:00", "09:00")
    assert pair_window(10, h, "economic_open_risk") == (11, 10 + h, "09:00", "13:30")


def test_closed_interval_and_tie_break():
    assert (
        nonoverlap([("1", "4", "b"), ("0", "2", "a"), ("2", "3", "c"), ("3", "4", "d")])
        == 2
    )


@pytest.mark.parametrize("warmup", [27, 60, 120])
def test_exclusions_keep_overlap_and_waterfall(warmup):
    assert exclusion_state(warmup - 1 >= warmup, False, False, True, False) == [
        "warmup",
        "calendar_unknown_or_missing",
        "feature_close_missing",
        "dependent_open_missing",
    ]
