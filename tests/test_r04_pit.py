"""Independent Stage A evidence and clock cases."""

from datetime import timedelta

import pytest

from scripts.r04_pit import (
    applies,
    classify,
    common_mask,
    compatible,
    conservative_bound,
    decision,
    greedy_windows,
    local_at,
    maturity,
    observable,
    utc_iso,
)
from scripts.r04_stage_a import groups_for_partition


def test_dated_rule_does_not_apply_backwards_or_without_end():
    assert not applies("2020-03-22", "2020-03-23", "2024-12-31")
    assert applies("2020-03-23", "2020-03-23", "2024-12-31")
    assert not applies("2014-01-01", "", "")


def test_delayed_close_and_distinct_production_receipt():
    day = "2024-07-12"
    formation = local_at(day, "13:33")
    produced = local_at(day, "14:33")
    publish = local_at(day, "18:03")
    receipt = local_at(day, "18:09")
    assert not observable(formation, produced, publish, receipt, local_at(day, "18:00"))
    assert not observable(formation, produced, publish, None, local_at(day, "22:00"))
    assert observable(formation, produced, publish, receipt, local_at(day, "22:00"))


@pytest.mark.parametrize("precision", ["T0", "T1"])
def test_missing_publication_cannot_be_invented(precision):
    assert conservative_bound(precision, local_at("2023-01-01", "01:00"), []) is None


def test_date_only_uses_next_known_eligible_decision():
    friday = local_at("2024-07-12", "18:00")
    monday = local_at("2024-07-15", "18:00")
    assert conservative_bound("T2", friday, [friday, monday]) == monday
    assert conservative_bound("T2", friday, [friday]) is None
    assert (
        conservative_bound("T3", friday, [], prior_receipt := monday) == prior_receipt
    )


@pytest.mark.parametrize("route", ["PITA", "PITB"])
def test_route_and_each_gate(route):
    assert classify([True] * 6, route) == route
    for i in range(6):
        missing = [True] * 6
        missing[i] = None
        assert classify(missing, route) == "PITC"
    assert classify([True] * 6, route, missing_or_conflicting=True) == "PITX"


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [
        ("DC0", "2024-07-12T05:30:00+00:00"),
        ("DC1", "2024-07-12T10:00:00+00:00"),
        ("DC2", "2024-07-12T14:00:00+00:00"),
        ("DC3", "2024-07-15T00:30:00+00:00"),
    ],
)
def test_utc_and_next_market_clock(candidate, expected):
    ts = decision(candidate, "2024-07-12", "2024-07-15", True)
    assert utc_iso(ts) == expected
    assert compatible(ts, local_at("2024-07-15", "09:00"))
    assert not compatible(ts, ts)


def test_unknown_session_cannot_produce_new_cutoff():
    assert decision("DC3", "2024-07-12", None, True) is None
    assert decision("DC1", "2024-07-12", "2024-07-15", False) is None


def test_archived_amount_maturity_not_just_outcome_end():
    t = local_at("2024-07-15", "13:30")
    after = t + timedelta(hours=6)
    assert maturity(t, [after]) == after
    assert maturity(t, [None]) is None


def test_interval_selection_and_missing_common_evidence():
    assert (
        greedy_windows(
            [("0", "4", "a"), ("2", "3", "b"), ("3", "4", "c"), ("4", "6", "d")]
        )
        == 2
    )
    assert common_mask(["A", "B"], ["B", "C"], ["C", "B"]) == {"B"}
    assert not common_mask(["B"], [])


@pytest.mark.parametrize("horizon", [5, 20, 60])
def test_fold_end_excludes_equal_end_and_keeps_calendar_positions(horizon):
    days = {"01": ("01", f"{horizon:02}"), "02": ("02", f"{horizon + 1:02}")}
    anchored, valid = groups_for_partition(days, "01", f"{horizon + 1:02}")
    assert set(anchored) == {"01", "02"}
    assert set(valid) == {"01"}
