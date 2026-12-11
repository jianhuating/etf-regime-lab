"""Expected values independent of the report generator."""

from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest

from scripts.r03_pit import (
    Version,
    as_of,
    causal_dependencies,
    close_at,
    mature,
    overlap_fraction,
    scale_dependencies,
    span,
    supported_bar,
)

TZ = ZoneInfo("Asia/Taipei")
FRIDAY = close_at(date(2024, 3, 8), "Asia/Taipei", 13, 30)
MONDAY = close_at(date(2024, 3, 11), "Asia/Taipei", 13, 30)
TUESDAY = close_at(date(2024, 3, 12), "Asia/Taipei", 13, 30)


def version(key, precision, published=None, supersedes=None):
    return Version(
        key,
        FRIDAY,
        FRIDAY,
        TUESDAY,
        "source",
        precision,
        "archived original",
        published,
        supersedes_id=supersedes,
    )


@pytest.mark.parametrize("precision", ["T0", "T1"])
def test_unknown_is_not_invented(precision):
    assert as_of([version("init", precision)], TUESDAY, [MONDAY], TZ) is None


def test_date_only_and_revision_as_of():
    a = version("original", "T2", FRIDAY)
    b = version("corrected", "T3", TUESDAY, "original")
    assert as_of([a, b], FRIDAY, [FRIDAY, MONDAY, TUESDAY], TZ) is None
    assert as_of([a, b], MONDAY, [FRIDAY, MONDAY, TUESDAY], TZ) == a
    assert as_of([a, b], TUESDAY, [FRIDAY, MONDAY, TUESDAY], TZ) == b


def test_prospective_actual_retrieval_and_conflict():
    a = version("original", "T4")
    assert as_of([a], MONDAY, [MONDAY, TUESDAY], TZ) is None
    with pytest.raises(ValueError, match="conflicting"):
        as_of([a, version("dup", "T4")], TUESDAY, [TUESDAY], TZ)


def test_early_close_dst_and_holiday_reuse():
    pre_dst = close_at(date(2024, 3, 8), "America/New_York", 16)
    post_dst = close_at(date(2024, 3, 11), "America/New_York", 16)
    assert pre_dst.hour == 21 and post_dst.hour == 20
    assert pre_dst > FRIDAY and post_dst > MONDAY
    assert close_at(date(2024, 11, 29), "America/New_York", 13).hour == 18
    assert MONDAY - pre_dst == timedelta(hours=56, minutes=30)


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        ({}, True),
        ({"volume": "-1"}, False),
        ({"volume": "1.5"}, False),
        ({"open": "11"}, False),
        ({"high": "NaN"}, False),
    ],
)
def test_bar_structure(edit, expected):
    example = {"open": "8", "high": "9", "low": "6", "close": "7", "volume": "500"}
    assert supported_bar(example | edit) is expected
    assert not supported_bar({"open": 1})


def test_maturity():
    assert mature(MONDAY, []) == MONDAY
    assert mature(MONDAY, [FRIDAY, TUESDAY]) == TUESDAY
    assert mature(MONDAY, [None]) is None


def test_scale_cancellation_and_conservative_regime():
    ids = {1: {"a"}, 3: {"b"}}
    assert scale_dependencies(ids, 1, 3) == {"b"}
    assert scale_dependencies(ids, 3, 4) == set()
    assert list(
        causal_dependencies([{"a"}, set(), {"b"}, set()], [True, True, False, True], 3)
    ) == [{"a"}, {"a"}, set(), set()]


@pytest.mark.parametrize("horizon", [5, 20, 60])
def test_widest_actual_closed_intervals_and_boundary(horizon):
    candidates = [
        (0, horizon),
        (1, horizon + 1),
        (horizon, 2 * horizon),
        (horizon + 1, 2 * horizon + 1),
    ]
    assert span(reversed(candidates)) == [(0, horizon), (horizon + 1, 2 * horizon + 1)]
    assert overlap_fraction(candidates) == 1.0


def test_membership_and_reserved_rules():
    from scripts.r03_pit import membership_as_of, permitted_access

    membership = version("original", "T3", TUESDAY)
    assert membership_as_of([membership], MONDAY, [MONDAY, TUESDAY], TZ) is None
    assert membership_as_of([membership], TUESDAY, [MONDAY, TUESDAY], TZ) == membership
    assert not permitted_access("reserved", "audit")
    assert not permitted_access("unknown", "engineering")
    assert permitted_access("synthetic", "engineering")


def test_backward_join_preserves_staleness_and_repeat():
    from scripts.r03_pit import backward_join

    item = version("original", "T3", FRIDAY)
    decisions = [MONDAY, TUESDAY]
    sessions = [FRIDAY, MONDAY]
    assert backward_join([item], MONDAY, decisions, TZ, sessions) == (
        item,
        timedelta(days=3),
        1,
    )
    assert backward_join([item], TUESDAY, decisions, TZ, sessions) == (
        item,
        timedelta(days=4),
        1,
    )


def test_filing_requires_matching_ex_day_identity_and_final_amount():
    from scripts.r03_announcements import verified_final

    text = """
    <th>發言日期</th><td>2022.07.14</td><th>發言時間</th><td>14:50:38</td>
    元大台灣卓越50 實際配發金額為新臺幣1.8元。除息交易日：111年07月18日。
    """
    assert (
        verified_final(text, "2022-07-18", "9/5").isoformat()
        == "2022-07-14T14:50:38+08:00"
    )
    assert verified_final(text, "2022-07-18", "19/10") is None
    assert verified_final(text, "2022-07-19", "9/5") is None
