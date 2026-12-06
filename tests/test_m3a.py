import csv
import json
import os
import subprocess
import sys
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from scripts.m1a_inputs import Bar, load_bars
from scripts.m2_features import Settings, feature_rows, load_panel, point_in_time_panel
from scripts.m2_labels import label, regime_labels, window_labels
from scripts.m3a import config_values, scores_for, simulation_config
from scripts.m3a_folds import expanding_folds, training_status
from scripts.m3a_oracle import verify_oracle
from scripts.m3a_rules import RULES, execute_policy, next_state, state_transitions

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("ETF_LAB_ROOT", ROOT.parent))
M3_ORACLE = LAB / "datasets/dev/m3a-v1/oracle.json"
M2_FIXTURE = LAB / "datasets/dev/m2-v2"
CONFIG = ROOT / "config/m3a/synthetic.json"
M2_CONFIG = ROOT / "config/m2/synthetic.json"


@pytest.fixture
def oracle():
    return json.loads(M3_ORACLE.read_text())


@pytest.fixture
def setup():
    return config_values(CONFIG)


def trading_days(count):
    return [date(2026, 1, 5) + timedelta(days=index) for index in range(count)]


@pytest.mark.parametrize("rule", RULES)
def test_frozen_state_path(oracle, setup, rule):
    _, entry, exit_threshold = setup
    actual = []
    previous = "unknown"
    for raw in oracle["score_path"]:
        score = Fraction(raw) if raw is not None else None
        previous = next_state(rule, previous, score, entry, exit_threshold)
        actual.append(previous)
    assert actual == oracle[rule]


def oracle_execution(oracle, setup):
    values, entry, exit_threshold = setup
    case = oracle["execution_case"]
    sessions = trading_days(len(case["open"]))
    bars = {
        ("0050", session): Bar(Decimal(opening), Decimal(close), True)
        for session, opening, close in zip(
            sessions, case["open"], case["close"], strict=True
        )
        if opening is not None
    }
    scores = [
        (Fraction(value), None) if value is not None else (None, "missing_bar")
        for value in case["hysteresis_score"]
    ]
    config = simulation_config(
        values | {"starting_cash": case["starting_cash"]}, "0050"
    )
    return sessions, bars, scores, config, entry, exit_threshold


def test_frozen_suspension_execution(oracle, setup):
    sessions, bars, scores, config, entry, exit_threshold = oracle_execution(
        oracle, setup
    )
    rows, fills = execute_policy(
        "hysteresis", sessions, scores, bars, {}, config, entry, exit_threshold
    )
    expected = oracle["execution_case"]
    assert [
        [
            sessions.index(date.fromisoformat(fill["date"])) + 1,
            fill["side"],
            fill["quantity"],
            str(fill["price"]),
        ]
        for fill in fills
    ] == expected["expected_open_fills"]
    assert [row["shares"] for row in rows] == expected["expected_end_of_day_shares"]
    assert [row["nav"] for row in rows] == list(map(Decimal, expected["expected_nav"]))
    assert rows[3]["stale_mark"] and rows[4]["deferred_open"]
    assert rows[5]["open_target"] == 0 and rows[5]["target_after_close"] == 1
    assert [fill["delay_sessions"] for fill in fills] == [1, 2, 1]
    for stop in range(1, len(sessions) + 1):
        prefix, prefix_fills = execute_policy(
            "hysteresis",
            sessions[:stop],
            scores[:stop],
            bars,
            {},
            config,
            entry,
            exit_threshold,
        )
        assert prefix == rows[:stop]
        assert prefix_fills == [
            fill for fill in fills if fill["date"] <= sessions[stop - 1].isoformat()
        ]


def test_deferred_exit_cannot_be_overridden_before_tradable_open(oracle, setup):
    sessions, bars, scores, config, entry, exit_threshold = oracle_execution(
        oracle, setup
    )
    bars["0050", sessions[4]] = Bar(Decimal(9), Decimal(9), False)
    scores[4] = Fraction("0.03"), None
    rows, fills = execute_policy(
        "hysteresis", sessions, scores, bars, {}, config, entry, exit_threshold
    )
    assert rows[4]["state"] == "BULL" and rows[4]["target_after_close"] == 0
    assert fills[1]["date"] == sessions[5].isoformat()
    assert fills[1]["side"] == "sell"


def test_missing_score_cancels_pending_entry_and_costs_apply(setup):
    values, entry, exit_threshold = setup
    config = simulation_config(
        values | {"commission_per_fill": "1", "slippage": "0.01"}, "0050"
    )
    sessions = trading_days(4)
    bars = {
        ("0050", session): Bar(Decimal(10), Decimal(10), True)
        for i, session in enumerate(sessions)
        if i != 1
    }
    scores = [(Fraction("0.03"), None), (None, "missing_bar")] + [
        (Fraction("0.03"), None)
    ] * 2
    daily, fills = execute_policy(
        "three_state", sessions, scores, bars, {}, config, entry, exit_threshold
    )
    assert [row["shares"] for row in daily] == [0, 0, 0, 98]
    assert fills[0]["target_at"] == sessions[2]
    assert fills[0]["commission"] == 1 and fills[0]["slippage_cost"] == Decimal("9.80")


def test_whipsaw_window_and_unknown_disconnect():
    states = [
        "BULL",
        "FLAT",
        "BEAR",
        "BEAR",
        "BEAR",
        "BEAR",
        "BULL",
        "FLAT",
        "unknown",
        "BULL",
    ]
    rows = [
        {"symbol": "0050", "strategy": "hysteresis", "state": state, "date": session}
        for state, session in zip(states, trading_days(len(states)), strict=True)
    ]
    transitions = state_transitions(rows, 5)
    assert (
        transitions[0]["whipsaw"] and transitions[0]["return_date"] == rows[6]["date"]
    )
    assert transitions[0]["whipsaw_elapsed_sessions"] == 5
    assert not transitions[-1]["whipsaw"]
    assert all(row["date"] != rows[-1]["date"] for row in transitions)
    assert not state_transitions(rows, 4)[0]["whipsaw"]


def test_frozen_fold_eligibility_and_invalid_times(oracle):
    oracle_fold = oracle["walk_forward_case"]
    calendar = {index: index for index in range(1, 9)}
    start = oracle_fold["validation_start_session"]
    rows = [
        label(
            "0050",
            "trend_reversal",
            row["event_at"],
            row["label_available_through"],
            None,
        )
        for row in oracle_fold["candidate_training_rows"]
    ]
    outcomes = [training_status(row, calendar, start) for row in rows]
    assert outcomes == [
        "eligible",
        "eligible",
        "cross_boundary",
        "cross_boundary",
        "unknown_label",
    ]
    assert [
        row["date"]
        for row, status in zip(rows, outcomes, strict=True)
        if status == "eligible"
    ] == oracle_fold["expected_eligible_training_sessions"]
    assert (
        training_status(rows[0] | {"label_available_through": 1}, calendar, start)
        == "invalid_availability"
    )
    assert (
        training_status(label("0050", "trend_reversal", 4, 3, "up"), calendar, start)
        == "invalid_availability"
    )
    assert (
        training_status(
            label("0050", "trend_reversal", 4, 5, "up") | {"confirmed_at": 8},
            calendar,
            start,
        )
        == "invalid_confirmation"
    )
    assert (
        training_status(label("0050", "trend_reversal", 7, 8, "down"), calendar, start)
        == "outside_training"
    )


def test_expanding_fold_future_invariance():
    sessions = trading_days(8)
    labels = [label("0050", "trend_reversal", d, d) for d in sessions]
    labels[1] = label("0050", "trend_reversal", sessions[1], sessions[3], "up")
    future = trading_days(12)
    changed = labels[:3] + [
        label("0050", "trend_reversal", d, d, "down") for d in future[3:]
    ]
    folds, evidence = expanding_folds(sessions, labels, 3, 2)
    extended, revised = expanding_folds(future, changed, 3, 2)
    assert folds[0] == extended[0]
    assert folds[0]["train_start"] == folds[1]["train_start"]
    assert folds[0]["train_end"] < folds[1]["train_end"]
    assert [row for row in evidence if row["fold"] == 1] == [
        row for row in revised if row["fold"] == 1
    ]


def test_m2_panel_warmup_split_gap_and_symbol_replacement(setup):
    values, entry, exit_threshold = setup
    settings = Settings.parse(json.loads(M2_CONFIG.read_text()))
    sessions, observations, actions = load_panel(M2_FIXTURE, settings)
    symbol = "SYN-GAP"
    panel = list(point_in_time_panel(symbol, sessions, observations, actions))
    features = list(feature_rows(symbol, sessions, panel, settings))
    scores = list(scores_for(features))
    assert scores[:5] == [(None, "warmup")] * 5 and scores[5] == (0, None)
    split = next(
        index for index, d in enumerate(sessions) if (symbol, d, "split") in actions
    )
    assert scores[split] == (0, None)
    gap = panel.index(None)
    assert scores[gap] == (None, "missing_bar")
    assert scores[gap + 1 : gap + 6] == [(None, "warmup")] * 5
    assert scores[gap + 6] == (0, None)
    for length in range(1, len(sessions) + 1):
        sub_panel = list(
            point_in_time_panel(symbol, sessions[:length], observations, actions)
        )
        assert (
            list(
                scores_for(feature_rows(symbol, sessions[:length], sub_panel, settings))
            )
            == scores[:length]
        )

    bars = load_bars(M2_FIXTURE / "bars.csv", set(sessions))
    target = "0050"
    new_bars = {(target, d): bar for (s, d), bar in bars.items() if s == symbol}
    new_obs = {(target, d): bar for (s, d), bar in observations.items() if s == symbol}
    new_actions = {
        (target, d, kind): replace(action, symbol=target)
        for (s, d, kind), action in actions.items()
        if s == symbol
    }
    replacement = list(point_in_time_panel(target, sessions, new_obs, new_actions))
    renamed_features = list(feature_rows(target, sessions, replacement, settings))
    assert list(scores_for(renamed_features)) == scores
    assert len(regime_labels(target, sessions, renamed_features, settings)) == len(
        sessions
    )
    assert len(list(window_labels(target, sessions, replacement, settings))) == 2 * len(
        sessions
    )
    original, _ = execute_policy(
        "two_state",
        sessions,
        scores,
        bars,
        actions,
        simulation_config(values, symbol),
        entry,
        exit_threshold,
    )
    renamed, _ = execute_policy(
        "two_state",
        sessions,
        scores,
        new_bars,
        new_actions,
        simulation_config(values, target),
        entry,
        exit_threshold,
    )
    assert [row | {"symbol": target} for row in original] == renamed


def test_offline_export_matches_schema():
    output = ROOT / ".output"
    output.mkdir(exist_ok=True)
    schema = json.loads((ROOT / "schemas/m3a-artifacts.json").read_text())
    with TemporaryDirectory(dir=output) as path:
        run = Path(path)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.m3a",
                "--input-dir",
                str(M2_FIXTURE),
                "--config",
                str(CONFIG),
                "--m2-config",
                str(M2_CONFIG),
                "--oracle",
                str(M3_ORACLE),
                "--output",
                str(run),
            ],
            cwd=ROOT,
            check=True,
        )
        manifest = json.loads((run / "manifest.json").read_text())
        assert not manifest["model_fitted"] and manifest["data_class"] == "synthetic"
        assert set(manifest) == set(schema["manifest_required"])
        for filename, contract in schema["csv"].items():
            with (run / filename).open(newline="") as stream:
                reader = csv.DictReader(stream)
                assert reader.fieldnames == contract["columns"]
                assert len(list(reader)) == manifest["rows"][filename]
        assert manifest["rows"]["states.csv"] == 432
        assert manifest["rows"]["baselines.csv"] == 432
        assert manifest["rows"]["folds.csv"] == 3
        oracle_result = json.loads((run / "oracle-check.json").read_text())
        assert oracle_result == {
            "oracle_verified": True,
            "state_checks": 36,
            "fill_checks": 3,
            "nav_checks": 7,
            "eligible_training_sessions": [2, 3],
        }
        assert "oracle-check.json" in manifest["artifact_sha256"]
        assert "m3a_oracle.json" in manifest["input_sha256"]


def test_m2_future_bars_do_not_change_earlier_eligible_training_rows():
    settings = Settings.parse(json.loads(M2_CONFIG.read_text()))
    sessions, observations, actions = load_panel(M2_FIXTURE, settings)

    def run_folds(calendar, bars):
        labels = []
        for symbol in settings.symbols:
            panel = list(point_in_time_panel(symbol, calendar, bars, actions))
            features = list(feature_rows(symbol, calendar, panel, settings))
            labels.extend(regime_labels(symbol, calendar, features, settings))
            labels.extend(window_labels(symbol, calendar, panel, settings))
        return expanding_folds(calendar, labels, 24, 8)

    original_folds, evidence = run_folds(sessions, observations)
    cutoff = sessions[24]
    perturbed = {
        key: replace(bar, close=bar.close * 3) if key[1] >= cutoff else bar
        for key, bar in observations.items()
    }
    changed_folds, changed = run_folds(sessions, perturbed)
    prefix_folds, prefix = run_folds(sessions[:32], observations)

    def first_eligible(entries):
        return [
            row
            for row in entries
            if row["fold"] == 1 and row["training_status"] == "eligible"
        ]

    assert first_eligible(evidence) == first_eligible(changed) == first_eligible(prefix)
    for key in ("train_start", "train_end", "validation_start", "validation_end"):
        assert original_folds[0][key] == changed_folds[0][key] == prefix_folds[0][key]


def test_oracle_self_check_rejects_wrong_execution_result(tmp_path, oracle, setup):
    values, entry, exit_threshold = setup
    oracle["execution_case"]["expected_nav"][-1] = "801"
    path = tmp_path / "incorrect-oracle.json"
    path.write_text(json.dumps(oracle))
    with pytest.raises(ValueError, match="oracle suspension execution mismatch"):
        verify_oracle(path, simulation_config(values, "0050"), entry, exit_threshold)
