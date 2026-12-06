import json
import os
from dataclasses import replace
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

import pytest

from scripts.m1a_inputs import Action
from scripts.m2_evaluation import evaluate, match_events
from scripts.m2_features import (
    Observation,
    Settings,
    candidate_rows,
    feature_rows,
    load_panel,
    point_in_time_panel,
    rule_scores,
)
from scripts.m2_labels import label, regime_labels, window_labels

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("ETF_LAB_ROOT", ROOT.parent))
FIXTURE = LAB / "datasets" / "dev" / "m2-v2"


@pytest.fixture
def settings():
    return Settings.parse(json.loads((ROOT / "config/m2/synthetic.json").read_text()))


@pytest.fixture
def input_panel(settings):
    return load_panel(FIXTURE, settings)


@pytest.fixture
def oracle():
    return json.loads((FIXTURE / "oracle.json").read_text())


def build(symbol, sessions, bars, actions, settings):
    panel = list(point_in_time_panel(symbol, sessions, bars, actions))
    features = list(feature_rows(symbol, sessions, panel, settings))
    labels = regime_labels(symbol, sessions, features, settings)
    labels.extend(window_labels(symbol, sessions, panel, settings))
    return features, labels


def test_frozen_oracle_events_and_unknowns(input_panel, settings, oracle):
    by_symbol = {
        symbol: build(symbol, *input_panel, settings)[1] for symbol in settings.symbols
    }
    for expected in oracle["must_include"]:
        matched = next(
            row
            for row in by_symbol[expected["symbol"]]
            if row["type"] == expected["type"]
            and row["date"].isoformat() == expected["event_at"]
        )
        assert matched["status"] == "event"
        assert matched["direction"] == expected["direction"]
        assert matched["event_at"].isoformat() == expected["event_at"]
        assert matched["confirmed_at"].isoformat() == expected["confirmed_at"]
        assert matched["label_available_through"] == matched["confirmed_at"]

    for expected in oracle["unknown_pivots"]:
        pivot = next(
            row
            for row in by_symbol[expected["symbol"]]
            if row["type"] == "local_peak_trough"
            and row["date"].isoformat() == expected["date"]
        )
        assert pivot["status"] == "unknown"
        assert pivot["label_available_through"] is None


def test_frozen_oracle_no_events(input_panel, settings, oracle):
    for symbol in oracle["no_events_for_symbol"]:
        _, labels = build(symbol, *input_panel, settings)
        found = [
            (row["type"], row["event_at"].isoformat())
            for row in labels
            if row["event_at"]
        ]
        assert not found, f"{symbol} has unexpected events: {found}"


def test_frozen_oracle_features(input_panel, settings, oracle):
    mismatches = []
    for expected in oracle["feature_checks"]:
        features, _ = build(expected["symbol"], *input_panel, settings)
        row = next(
            row for row in features if row["date"].isoformat() == expected["date"]
        )
        for key in ("ma_deviation", "displacement"):
            if row[key] != expected[key]:
                mismatches.append(
                    (expected["symbol"], expected["date"], key, row[key], expected[key])
                )
    assert not mismatches, f"frozen feature discrepancies: {mismatches}"


def test_prefix_invariance(input_panel, settings):
    sessions, bars, actions = input_panel
    for symbol in settings.symbols:
        features, labels = build(symbol, sessions, bars, actions, settings)
        candidates = list(candidate_rows(features, settings))
        for i, cutoff in enumerate(sessions):
            prefix_bars = {
                key: value for key, value in bars.items() if key[1] <= cutoff
            }
            prefix_actions = {
                key: value for key, value in actions.items() if key[1] <= cutoff
            }
            short_features, short_labels = build(
                symbol, sessions[: i + 1], prefix_bars, prefix_actions, settings
            )
            assert short_features == features[: i + 1]
            assert list(candidate_rows(short_features, settings)) == [
                row for row in candidates if row["date"] <= cutoff
            ]
            expected = [
                row
                for row in labels
                if row["label_available_through"] is not None
                and row["label_available_through"] <= cutoff
            ]
            assert [
                row for row in short_labels if row["status"] != "unknown"
            ] == expected


def test_split_and_gap_semantics_independent_of_oracle(settings):
    sessions = [date(2026, 1, 1) + timedelta(days=i) for i in range(8)]
    symbol = "0050"
    prices = (100, 100, 50, 50, 50, None, 50, 50)
    bars = {
        (symbol, session): Observation(Fraction(price), Fraction(price), Fraction(100))
        for session, price in zip(sessions, prices, strict=True)
        if price is not None
    }
    split = Action(symbol, "split", sessions[2], None, Fraction(2))
    actions = {(symbol, sessions[2], "split"): split}
    settings = replace(
        settings, ma_window=2, displacement_window=2, pivot_window=1, reversal_window=1
    )
    features, labels = build(symbol, sessions, bars, actions, settings)
    assert features[2]["basis_close"] == 100 and bars[symbol, sessions[2]].close == 50
    assert features[2]["ma_deviation"] == features[2]["displacement"] == 0
    assert features[5]["feature_available_at"] is None
    assert features[6]["ma_deviation"] is None
    assert features[7]["ma_deviation"] == 0 and features[7]["displacement"] is None
    assert not [row for row in labels if row["status"] == "event"]
    pivot = [row for row in labels if row["type"] == "local_peak_trough"]
    assert [row["status"] for row in pivot] == [
        "unknown",
        "negative",
        "negative",
        "negative",
        "unknown",
        "unknown",
        "unknown",
        "unknown",
    ]


def test_symbol_replacement(input_panel, settings):
    sessions, bars, actions = input_panel
    source, target = "SYN-GAP", "0050"
    features, labels = build(source, sessions, bars, actions, settings)
    renamed_bars = {
        (target, d): bar for (symbol, d), bar in bars.items() if symbol == source
    }
    renamed_actions = {
        (target, d, kind): replace(action, symbol=target)
        for (symbol, d, kind), action in actions.items()
        if symbol == source
    }
    changed_features, changed_labels = build(
        target,
        sessions,
        renamed_bars,
        renamed_actions,
        replace(settings, symbols=(target,)),
    )
    assert features == [row | {"symbol": source} for row in changed_features]
    for original, renamed in zip(labels, changed_labels, strict=True):
        assert original == renamed | {
            "symbol": source,
            "event_id": renamed["event_id"].replace(target, source, 1)
            if renamed["event_id"]
            else None,
        }


def test_regime_initialization_pending_confirmation_and_gap(settings):
    sessions = [date(2026, 1, 1) + timedelta(days=i) for i in range(15)]
    ret = [0, 0, 0, 2, 3, 0, 3, 3, None, 3, 3, 3, -3, -3, -3]
    features = [
        {"regime_return": Fraction(value, 100) if value is not None else None}
        for value in ret
    ]
    labels = regime_labels("0050", sessions, features, settings)
    assert [row["status"] for row in labels[:3]] == ["unknown"] * 3
    assert all(row["label_available_through"] is None for row in labels[:3])
    assert labels[3]["status"] == "negative"  # Exactly +2% remains FLAT.
    assert labels[4]["label_available_through"] == sessions[5]
    assert [labels[i]["status"] for i in (6, 7, 8)] == ["unknown"] * 3
    assert [row["status"] for row in labels[9:12]] == ["unknown"] * 3
    assert (labels[12]["direction"], labels[12]["confirmed_at"]) == (
        "BULL->BEAR",
        sessions[14],
    )


def test_rule_ablation_thresholds_and_zero_denominators(settings):
    features = {
        "volume_ratio": Fraction(4, 5),
        "low_above_prior_min": False,
        "ma_deviation": Fraction(-1, 100),
        "ma_sensitivity_deviation": Fraction(1, 100),
        "displacement": Fraction(-1, 50),
        "prior_variance": Fraction(1, 2500),
    }
    assert rule_scores(features, settings) == ((1, 0, 0), (0, 0, 0), (-1, -1, 0))
    features["low_above_prior_min"] = True
    assert rule_scores(features, settings)[1] == (1, 0, 1)
    features["volume_ratio"] = Fraction(9, 10)
    features["prior_variance"] = Fraction(0)
    assert rule_scores(features, settings) == ((0, 0, 1), (0, 0, 0), (-1, None, 0))


def test_matching_cardinality_distance_and_stable_ties(oracle):
    sanity = oracle["matching_sanity"]
    result = match_events(
        [(i, str(i)) for i in sanity["actual"]],
        [(i, str(i)) for i in sanity["predicted"]],
        sanity["tolerance"],
    )
    assert [[a[0], b[0]] for a, b in result] == sanity["expected_pairs"]
    assert match_events([(2, "b"), (2, "a")], [(3, "b"), (1, "a"), (1, "b")], 1) == (
        ((2, "a"), (1, "a")),
        ((2, "b"), (1, "b")),
    )
    assert match_events([(0, "a"), (2, "b")], [(2, "x"), (4, "y")], 2) == (
        ((0, "a"), (2, "x")),
        ((2, "b"), (4, "y")),
    )
    assert match_events([(0, "a")], [(2, "x"), (1, "y")], 2) == (((0, "a"), (1, "y")),)


def test_metrics_exclude_unknown_and_report_signed_delays(settings):
    sessions = [date(2026, 1, 1) + timedelta(days=i) for i in range(4)]
    symbol, event_type = "0050", "trend_reversal"
    labels = [
        label(symbol, event_type, sessions[0], sessions[0]),
        label(symbol, event_type, sessions[1], sessions[2], "up"),
        label(symbol, event_type, sessions[2], sessions[2]),
        label(symbol, event_type, sessions[3]),
    ]
    features = [
        {
            "symbol": symbol,
            "date": session,
            "volume_ratio": Fraction(4, 5) if i in (0, 3) else Fraction(1),
            "low_above_prior_min": True,
            "ma_deviation": None,
            "ma_sensitivity_deviation": None,
            "displacement": None,
            "prior_variance": None,
        }
        for i, session in enumerate(sessions)
    ]
    candidates = list(candidate_rows(features, settings))
    metrics, matches = evaluate(
        sessions, labels, candidates, replace(settings, symbols=(symbol,))
    )
    selection = next(
        row
        for row in metrics
        if (row["type"], row["direction"], row["experiment"], row["variant"])
        == (event_type, "up", "E01", "volume_only")
    )
    assert selection["unknown_dates"] == selection["excluded_predictions"] == 1
    assert selection["precision"] == selection["recall"] == selection["f1"] == 1
    assert selection["coverage"] == 1
    assert (
        matches[0]["event_delay_sessions"],
        matches[0]["confirmation_delay_sessions"],
    ) == (-1, -2)
    no_denominator = next(row for row in metrics if row["type"] == "local_peak_trough")
    for key in ("precision", "recall", "f1", "coverage"):
        assert no_denominator[key] is None and no_denominator[f"{key}_na_reason"]


def test_e03_preceding_returns_exclude_same_session_shock(settings):
    sessions = [date(2026, 1, 1) + timedelta(days=i) for i in range(13)]
    prices = [100] * 11 + [110, 110]
    panel = [Observation(Fraction(p), Fraction(p), Fraction(100)) for p in prices]
    rows = list(feature_rows("0050", sessions, panel, settings))
    shock, after = rows[-2:]
    assert shock["displacement"] == Fraction(1, 10)
    assert shock["prior_variance"] == 0
    assert rule_scores(shock, settings)[2] == (1, None, 1)
    assert after["prior_variance"] == Fraction(9, 10000)


def test_ablation_variants_share_observable_dates(settings):
    sessions = [date(2026, 1, 1) + timedelta(days=i) for i in range(3)]
    symbol = "0050"
    labels = [label(symbol, "trend_reversal", session, session) for session in sessions]
    features = [
        {
            "symbol": symbol,
            "date": session,
            "volume_ratio": Fraction(4, 5),
            "low_above_prior_min": True,
            "ma_deviation": Fraction(1, 10),
            "ma_sensitivity_deviation": Fraction(1, 10) if i else None,
            "displacement": None,
            "prior_variance": None,
        }
        for i, session in enumerate(sessions)
    ]
    metrics, _ = evaluate(
        sessions,
        labels,
        list(candidate_rows(features, settings)),
        replace(settings, symbols=(symbol,)),
    )
    selected = [
        row
        for row in metrics
        if (row["type"], row["direction"], row["experiment"])
        == ("trend_reversal", "up", "E02")
    ]
    assert len(selected) == 3
    assert all(
        row["evaluated_dates"] == 2 and row["predictions"] == 2 for row in selected
    )
