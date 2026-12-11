"""Automated positive, boundary, and fail-closed negative tests for ADR-032 CRE."""

from pathlib import Path

import pytest

from scripts.r04_cre import (
    ALLOWED_CRE_PRICE_FIELDS,
    EVIDENCE_TIER,
    build_cre_admission_tag,
    check_cre1_session_finality,
    check_cre2_calendar_and_warmup,
    check_cre3_price_and_stitch,
    check_cre4_field_isolation,
    check_cre5_corporate_actions,
    check_cre6_clock_and_execution_proxy,
    compute_fold_capacities,
    economic_label_mature,
    resolve_event_availability,
    verify_frozen_admission_matrix,
)
from scripts.r04_pit import local_at


def _sample_bars():
    return [
        {
            "date": "2017-12-28",
            "open": "81.90",
            "high": "82.30",
            "low": "81.80",
            "close": "82.10",
            "calendar_status": "TRADABLE_VALID",
            "market_status": "OPEN",
        },
        {
            "date": "2017-12-29",
            "open": "82.10",
            "high": "82.35",
            "low": "82.00",
            "close": "82.15",
            "calendar_status": "TRADABLE_VALID",
            "market_status": "OPEN",
        },
        {
            "date": "2018-01-02",
            "open": "82.15",
            "high": "82.60",
            "low": "82.15",
            "close": "82.60",
            "calendar_status": "TRADABLE_VALID",
            "market_status": "OPEN",
        },
    ]


def _exact_recon(*dates):
    return {d: {f: "EXACT_MATCH" for f in ALLOWED_CRE_PRICE_FIELDS} for d in dates}


def test_frozen_admission_matrix_is_untouched():
    digest = verify_frozen_admission_matrix()
    assert len(digest) == 64


def test_frozen_admission_matrix_tamper_fails_closed(tmp_path: Path):
    fake = tmp_path / "dataset-admission-matrix.csv"
    fake.write_text("tampered\n")
    with pytest.raises(
        ValueError, match="frozen dataset-admission-matrix.csv modified"
    ):
        verify_frozen_admission_matrix(fake)


def test_cre1_session_finality_and_prohibitions():
    assert check_cre1_session_finality("DC1") == (True, [])
    assert check_cre1_session_finality("DC0", legacy_h5_control=True) == (True, [])
    ok, reasons = check_cre1_session_finality("DC0", legacy_h5_control=False)
    assert not ok and "unsupported_cre_primary_contract:DC0" in reasons
    ok, reasons = check_cre1_session_finality("DC3")
    assert not ok and "unsupported_cre_primary_contract:DC3" in reasons
    ok, reasons = check_cre1_session_finality("DC1", uses_indicative_quote=True)
    assert not ok and "pre_close_indicative_quote_prohibited" in reasons
    ok, reasons = check_cre1_session_finality("DC1", backdates_post2020_rule=True)
    assert not ok and "backdated_continuous_matching_rule_prohibited" in reasons


def test_cre2_accepts_hybrid_and_core_provenance_honestly():
    bars = _sample_bars()
    recon = _exact_recon("2017-12-28", "2017-12-29")
    ok, prov, reasons = check_cre2_calendar_and_warmup(bars, recon)
    assert ok and not reasons
    assert prov == "HYBRID_TWSE_EXACT_2015_2017_PLUS_LEGACY_CORE_2018_2024"

    ok_core, prov_core, _ = check_cre2_calendar_and_warmup(bars[2:], recon)
    assert ok_core
    assert prov_core == "LEGACY_CORE_VENDOR_OHLC_UNRECONCILED"


def test_cre2_fails_closed_on_pitx_vendor_only_or_warmup_borrow():
    bars = _sample_bars()
    recon = _exact_recon("2017-12-28", "2017-12-29")

    # 1. Inject 1-day PITX / UNKNOWN market status
    pitx_bars = [dict(b) for b in bars]
    pitx_bars[0]["market_status"] = "UNKNOWN"
    ok, _, reasons = check_cre2_calendar_and_warmup(pitx_bars, recon)
    assert not ok and any("calendar_or_pitx_invalid" in r for r in reasons)

    # 2. Inject 1 VENDOR_ONLY row in extension segment
    bad_recon = _exact_recon("2017-12-28", "2017-12-29")
    bad_recon["2017-12-28"]["close"] = "VENDOR_ONLY"
    ok, _, reasons = check_cre2_calendar_and_warmup(bars, bad_recon)
    assert not ok and "extension_vendor_only_present:1" in reasons

    # 3. Warmup borrows before 2015-05-04
    ok, _, reasons = check_cre2_calendar_and_warmup(
        bars, recon, warmup_borrow_before_min=True
    )
    assert not ok and "warmup_borrows_excluded_prefix" in reasons

    pre_boundary = [{"date": "2015-04-30", **bars[0]}]
    pre_boundary[0]["date"] = "2015-04-30"
    ok, _, reasons = check_cre2_calendar_and_warmup(
        pre_boundary, _exact_recon("2015-04-30")
    )
    assert not ok and "date_before_cre_boundary:2015-05-04" in reasons


def test_cre3_price_basis_geometry_and_stitch_audit():
    bars = _sample_bars()
    ok, stitch, reasons = check_cre3_price_and_stitch(
        bars, series_basis="P0", expect_stitch=True
    )
    assert ok and stitch["valid"] and not reasons

    # P2 is strictly AUDIT_ONLY
    ok, _, reasons = check_cre3_price_and_stitch(bars, series_basis="P2")
    assert not ok and "p2_economic_index_audit_only" in reasons

    # OHLC geometry violation
    bad_ohlc = [dict(b) for b in bars]
    bad_ohlc[0]["high"] = "80.00"
    ok, _, reasons = check_cre3_price_and_stitch(bad_ohlc)
    assert not ok and any("ohlc_geometry_invalid" in r for r in reasons)

    # Stitch discontinuity (>10% unadjusted jump)
    jumped = [dict(b) for b in bars]
    jumped[2]["open"] = "20.50"
    jumped[2]["low"] = "20.40"
    jumped[2]["close"] = "20.60"
    jumped[2]["high"] = "20.70"
    ok, stitch, reasons = check_cre3_price_and_stitch(jumped, expect_stitch=True)
    assert not ok and not stitch["valid"]
    assert any("stitch_scale_discontinuity" in r for r in reasons)


@pytest.mark.parametrize(
    ("bad_field", "expected_reason"),
    [
        ("volume", "volume_excluded_from_cre_primary_features"),
        ("p2_economic_index", "p2_audit_only_excluded_from_features"),
        ("dividend_yield_estimate", "dividend_feature_prohibited"),
        ("cash_final_amount", "dividend_feature_prohibited"),
    ],
)
def test_cre4_rejects_volume_p2_and_dividend_features(bad_field, expected_reason):
    assert check_cre4_field_isolation(ALLOWED_CRE_PRICE_FIELDS) == (True, [])
    ok, reasons = check_cre4_field_isolation(("close", bad_field))
    assert not ok and any(expected_reason in r for r in reasons)


def test_dc1_timestamp_boundaries_inclusive_exclusive_and_t2_deferral():
    d_thu = local_at("2019-01-17", "18:00")
    d_fri = local_at("2019-01-18", "18:00")
    clocks = [d_thu, d_fri]

    # Actual tightest historical MOPS filing: 17:57:49+08:00 (2m 11s margin)
    assert (
        resolve_event_availability("2019-01-17T17:57:49+08:00", "T3", clocks) == d_thu
    )
    # Exact boundary 18:00:00+08:00 is inclusive (<= DC1)
    assert (
        resolve_event_availability("2019-01-17T18:00:00+08:00", "T3", clocks) == d_thu
    )
    # 1 second past DC1 (18:00:01+08:00) defers to next session DC1(t+1)
    assert (
        resolve_event_availability("2019-01-17T18:00:01+08:00", "T3", clocks) == d_fri
    )
    # Date-only T2 or missing timezone defers to next session DC1(t+1)
    assert resolve_event_availability("2019-01-17", "T2", clocks) == d_fri
    assert resolve_event_availability("2019-01-17T15:00:00", "T3", clocks) == d_fri
    # T0 / T1 cannot invent availability
    assert resolve_event_availability("2019-01-17T15:00:00+08:00", "T0", clocks) is None


def test_cre5_c4_feature_ban_c3_requirement_and_label_maturity():
    act = [
        {
            "action_id": "0050-dividend-2019-01-22",
            "C1": "True",
            "C2": "True",
            "C3": "True",
        }
    ]
    vint = {"0050-dividend-2019-01-22": "2019-01-17T17:57:49+08:00"}
    assert check_cre5_corporate_actions(act, vint, ALLOWED_CRE_PRICE_FIELDS) == (
        True,
        [],
    )

    # Rejects dividend feature when C4 is incomplete
    ok, reasons = check_cre5_corporate_actions(
        act, vint, ("close", "ex_dividend_countdown"), c4_complete=False
    )
    assert not ok and "dividend_feature_prohibited_when_c4_incomplete" in reasons

    # Rejects missing C3 (like 2010-2014 dividends)
    missing_c3 = [
        {
            "action_id": "0050-dividend-2014-10-24",
            "C1": "True",
            "C2": "True",
            "C3": "False",
        }
    ]
    ok, reasons = check_cre5_corporate_actions(missing_c3, {}, ALLOWED_CRE_PRICE_FIELDS)
    assert not ok and any("action_missing_c3_timestamp" in r for r in reasons)

    # Label maturity inequality: max(obs_end, max(event.available_at)) <= train_cutoff
    obs_end = local_at("2019-01-25", "09:00")
    ev_early = local_at("2019-01-17", "17:57")
    ev_late = local_at("2019-01-28", "16:00")
    cutoff = local_at("2019-01-25", "18:00")
    assert economic_label_mature(obs_end, [ev_early], cutoff) == (True, obs_end)
    assert economic_label_mature(obs_end, [ev_late], cutoff) == (False, ev_late)
    assert economic_label_mature(obs_end, [None], cutoff) == (False, None)


def test_cre6_dc1_requires_open_anchor_and_known_next_session():
    ok, cutoff, reasons = check_cre6_clock_and_execution_proxy(
        "DC1", "2024-07-12", "2024-07-15", True, outcome_anchor="open"
    )
    assert ok and cutoff is not None and not reasons

    # Close-anchored outcomes are market-context only under DC1
    ok, _, reasons = check_cre6_clock_and_execution_proxy(
        "DC1", "2024-07-12", "2024-07-15", True, outcome_anchor="close"
    )
    assert not ok and "close_anchored_target_context_only_after_dc0" in reasons

    # Unknown next session fails closed
    ok, _, reasons = check_cre6_clock_and_execution_proxy(
        "DC1", "2024-07-12", None, True, outcome_anchor="open"
    )
    assert not ok and "missing_next_eligible_session" in reasons


def test_cre7_anti_conflation_tag_never_grants_strict_pit():
    tag = build_cre_admission_tag(True)
    assert tag["evidence_tier"] == EVIDENCE_TIER
    assert tag["strict_pit_certified"] is False
    assert tag["cre_admitted"] is True


def test_defensive_hardening_nan_partial_recon_malformed_ts_and_unverified_fold_event():
    bars = _sample_bars()

    # NaN / Inf OHLC fails closed
    nan_bars = [dict(b) for b in bars]
    nan_bars[0]["close"] = "nan"
    ok, _, reasons = check_cre3_price_and_stitch(nan_bars)
    assert not ok and any("ohlc_geometry_invalid" in r for r in reasons)

    # Partial reconciliation dict (missing 'open' key) fails closed & sets partial provenance
    partial_recon = {"2017-12-28": {"close": "EXACT_MATCH"}}
    ok, prov, reasons = check_cre2_calendar_and_warmup(bars[:1], partial_recon)
    assert not ok and "extension_unreconciled_present:1" in reasons
    assert prov == "PARTIAL_TWSE_OVERLAP_WITH_GAPS_AND_VENDOR_ONLY"

    # Malformed date or unsupported precision in resolve_event_availability fails closed
    clocks = [local_at("2019-01-17", "18:00")]
    assert resolve_event_availability("0000-badT12:00:00", "T3", clocks) is None
    assert (
        resolve_event_availability("2019-01-17T12:00:00+08:00", "UNKNOWN", clocks)
        is None
    )

    # Standalone compute_fold_capacities fails closed on economic maturity when C3 is missing
    long_panel = [
        {
            "date": f"2020-{(i // 20) + 1:02d}-{(i % 20) + 1:02d}",
            "open": "80.0",
            "high": "81.0",
            "low": "79.0",
            "close": "80.5",
            "calendar_status": "TRADABLE_VALID",
            "market_status": "OPEN",
        }
        for i in range(100)
    ]
    unverified_act = [
        {
            "action_id": "div-1",
            "effective_ex_date": long_panel[65]["date"],
            "C3": "False",
        }
    ]
    rows = compute_fold_capacities(
        long_panel,
        unverified_act,
        {},
        "SYNTH",
        long_panel[0]["date"],
        [(long_panel[80]["date"], long_panel[99]["date"])],
    )
    h5_row = next(r for r in rows if r["horizon"] == 5)
    assert (
        h5_row["train_mature_price_windows"] > h5_row["train_mature_economic_windows"]
    )
