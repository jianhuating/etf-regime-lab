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
from random import Random
from tempfile import TemporaryDirectory

import pytest

from scripts.e09 import freeze_weights, load_settings, scenario_replay, target_signals
from scripts.e09_metrics import (
    bootstrap,
    completed_round_trips,
    daily_returns,
    evaluate_gate,
    paired_days,
)
from scripts.m1a import sha256
from scripts.m1a_inputs import Bar
from scripts.m2_features import Settings, load_panel
from scripts.m4b import statistics
from scripts.m4b_actions import Dividend
from scripts.m4b_ledger import CASH

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("ETF_LAB_ROOT", ROOT.parent))
FIXTURE = LAB / "datasets/dev/e09-v1"
M2 = LAB / "datasets/dev/m2-v2"
CONFIG = ROOT / "config/e09/synthetic.json"


@pytest.fixture
def oracle():
    return json.loads((FIXTURE / "oracle.json").read_text())


def dates(n):
    return [date(2026, 1, 5) + timedelta(days=i) for i in range(n)]


def test_nav_and_gate_oracle(oracle):
    _, _, config = load_settings(CONFIG)
    case = oracle["nav_case"]
    start = Decimal(case["initial_nav"])
    closes = list(map(Decimal, case["closes"]))
    assert list(daily_returns(closes, start)) == list(
        map(Decimal, case["daily_returns"])
    )
    rows = [
        {
            "date": d,
            "risk_market_value": 0,
            "long_shares": 0,
            "inverse_shares": 0,
            "dividend_paid": 0,
            "fractional_paid": 0,
            "fractional_receivable": 0,
            "nav": value,
        }
        for d, value in zip(dates(len(closes)), closes, strict=True)
    ]
    metrics = statistics(rows, [], replace(config, starting_cash=start))
    assert metrics["max_drawdown"] == Decimal(case["max_drawdown"])
    assert metrics["net_return"] == Decimal(case["cumulative_return"])
    for case in oracle["gate_cases"]:
        result = evaluate_gate(oracle["gate_inputs"] | case["override"])
        assert result["decision"] == case["expected"], case["id"]
        assert result["reasons"] or result["decision"] == "go"


def test_bootstrap_constant_paired_oracle(oracle):
    case = oracle["bootstrap_constant_gap"]
    pairs = case["paired_returns_repeat"] * 125
    result = bootstrap([Decimal(a) - Decimal(b) for a, b in pairs])
    for key in ("seed", "block_length", "draws", "sessions"):
        assert result[key] == case[key]
    assert result["annualized_delta"] == Decimal(case["annualized_delta"])
    assert result["ci95"] == list(map(Decimal, case["ci95"]))


@pytest.mark.parametrize("sample_size", [37, 250])
def test_nonconstant_bootstrap_matches_circular_reference_and_seed(sample_size):
    returns = [Fraction((i * i) % 13 - 5, 1000) for i in range(sample_size)]
    draws, block, seed = 2000, 20, 1326
    rng = Random(seed)
    samples = []
    for _ in range(draws):
        selection = []
        while len(selection) < len(returns):
            start = rng.randrange(len(returns))
            selection.extend(
                returns[(start + offset) % len(returns)] for offset in range(block)
            )
        samples.append(sum(selection[: len(returns)]) * 252 / len(returns))
    samples.sort()
    low = (samples[49] + 39 * samples[50]) / 40
    high = (39 * samples[1949] + samples[1950]) / 40
    result = bootstrap(returns)
    assert result == bootstrap(returns, seed=seed)
    assert result["ci95"] == [
        Decimal(q.numerator) / Decimal(q.denominator) for q in (low, high)
    ]
    assert result["ci95"][0] < result["ci95"][1]
    assert bootstrap(returns, seed=7)["ci95"] != result["ci95"]
    assert bootstrap([])["reason"] == "no_paired_returns"


def test_alignment_rejects_duplicates_and_incomplete_tapes():
    calendar = dates(2)
    tape = [{"date": d, "daily_return": Decimal(0)} for d in calendar]
    assert len(paired_days(tape, tape, calendar)) == 2
    with pytest.raises(ValueError, match="unique and chronological"):
        paired_days(tape, tape, [calendar[0]] * 2)
    with pytest.raises(ValueError, match="same|match"):
        paired_days(tape, tape[1:], calendar)


def test_replay_cash_dividend_tax_and_stale_mark():
    _, _, config = load_settings(CONFIG)
    calendar, symbol = dates(7), config.traded_symbol
    bars = {
        (symbol, d): Bar(Decimal(10), Decimal(10), True)
        for d in calendar
        if d != calendar[2]
    }
    actions = {(symbol, calendar[2], "dividend"): Dividend(Decimal(1), calendar[4])}
    targets = [symbol, symbol, None, CASH, CASH, symbol, symbol]
    weights = {"buy_budget": Decimal(50000), "reason": None}
    daily, fills, stats, pairs = scenario_replay(
        calendar,
        targets,
        targets,
        (bars, actions, (symbol, None)),
        config,
        "base",
        weights,
    )
    assert len(pairs) == len(calendar)
    candidate = daily["fixed"]
    # The missed session keeps the stale mark and cannot execute the exit.
    assert candidate[2]["shares"] > 0 and candidate[2]["stale"]
    assert [row["date"] for row in fills["fixed"]] == [calendar[i] for i in (1, 3, 6)]
    assert (
        candidate[3]["shares"] == 0
        and candidate[4]["dividend_at_close"] == candidate[2]["shares"]
    )
    assert fills["fixed"][1]["sell_tax"] == fills["fixed"][1]["quantity"] * fills[
        "fixed"
    ][1]["price"] * Decimal("0.001")
    assert fills["fixed"][0]["sell_tax"] == fills["fixed"][-1]["sell_tax"] == 0
    assert (
        stats["fixed"]["completed_round_trips"]
        == completed_round_trips(fills["fixed"])
        == 1
    )
    assert all(
        row["nav"] == row["cash"] + row["market_value"] + row["fractional_receivable"]
        for row in candidate
    )
    assert (
        candidate[0]["nav"] == config.starting_cash
        and candidate[0]["daily_return"] == 0
    )
    assert len(fills["exposure_matched"]) == 1
    assert -fills["exposure_matched"][0]["cash_change"] <= weights["buy_budget"]
    for length in range(1, len(calendar) + 1):
        prior, prior_fills, _, _ = scenario_replay(
            calendar[:length],
            targets[:length],
            targets[:length],
            (bars, actions, (symbol, None)),
            config,
            "base",
            weights,
        )
        assert prior["fixed"] == candidate[:length]
        assert prior_fills["fixed"] == [
            row for row in fills["fixed"] if row["date"] <= calendar[length - 1]
        ]
    delayed, delayed_fills, _, _ = scenario_replay(
        calendar,
        targets,
        targets,
        (bars, actions, (symbol, None)),
        config,
        "extra_delay",
        weights,
    )
    assert (
        delayed["fixed"][2]["cash"] == config.starting_cash
        and not delayed_fills["fixed"]
    )


def test_weights_and_signals_remain_frozen_at_training_cutoff():
    _, _, config = load_settings(CONFIG)
    settings = Settings.parse(
        json.loads((ROOT / "config/m2/synthetic.json").read_text())
    )
    calendar, observations, actions = load_panel(M2, settings)
    symbol = config.traded_symbol
    cutoff = calendar.index(date(2026, 2, 13))
    training = calendar[:cutoff]
    baseline = target_signals(symbol, calendar, observations, actions, settings)
    changed = {
        key: type(bar)(bar.close * 2, bar.low * 2, bar.volume)
        if key[1] >= calendar[cutoff]
        else bar
        for key, bar in observations.items()
    }
    assert baseline[:cutoff] == target_signals(
        symbol, training, observations, actions, settings
    )
    assert (
        baseline[:cutoff]
        == target_signals(symbol, calendar, changed, actions, settings)[:cutoff]
    )
    bars = {(symbol, d): Bar(Decimal(10), Decimal(10), True) for d in calendar}
    before = freeze_weights(
        training, baseline[:cutoff], (bars, {}, (symbol, None)), config
    )
    changed_quotes = bars | {
        (symbol, calendar[-1]): Bar(Decimal(1000), Decimal(1000), True)
    }
    assert before == freeze_weights(
        training, baseline[:cutoff], (changed_quotes, {}, (symbol, None)), config
    )
    incomplete = freeze_weights(
        training, [None] * len(training), (bars, {}, (symbol, None)), config
    )
    assert all(
        row["weight"] is None and row["reason"] == "no_valid_training_signals"
        for row in incomplete.values()
    )


def test_synthetic_cli_full_window_and_disallows_other_data():
    output = ROOT / ".output"
    output.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output) as path:
        root = Path(path)
        bad_config = root / "historical.json"
        values = json.loads(CONFIG.read_text())
        bad_config.write_text(json.dumps(values | {"data_class": "historical"}))
        run = root / "result"
        command = [sys.executable, "-m", "scripts.e09", "--output", str(run)]
        denied = subprocess.run(
            [*command, "--config", str(bad_config)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert (
            denied.returncode == 2 and "synthetic configuration only" in denied.stderr
        )
        assert not run.exists()
        denied = subprocess.run(
            [*command, "--input-dir", "unused"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert denied.returncode == 2 and not run.exists()
        subprocess.run(command, cwd=ROOT, check=True)
        summary = json.loads((run / "summary.json").read_text())
        manifest = json.loads((run / "manifest.json").read_text())
        assert summary["overall_status"] == "engineering_diagnostic"
        assert summary["gate"]["decision"] == "insufficient_evidence"
        assert summary["evaluation_sessions"] == 19
        assert summary["evaluation_date_list"][0] == "2026-02-13"
        assert summary["evaluation_date_list"][-1] == "2026-03-11"
        assert manifest["rows"]["daily.csv"] == 19 * 3 * 5
        weights = json.loads((run / "weights.json").read_text())["scenarios"]
        assert all(row["training_end"] == "2026-02-12" for row in weights.values())
        assert all(
            sha256(run / name) == digest
            for name, digest in manifest["artifact_sha256"].items()
        )
        with (run / "daily.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
            assert len(
                {
                    tuple(r[key] for key in ("symbol", "scenario", "strategy", "date"))
                    for r in rows
                }
            ) == len(rows)

        alternate = root / "alternate.json"
        alternate.write_text(
            json.dumps(
                values
                | {
                    "symbol": "SYN-GAP",
                    "training_end": "2026-02-11",
                    "evaluation_start": "2026-02-12",
                }
            )
        )
        alternate_output = root / "alternate"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.e09",
                "--config",
                str(alternate),
                "--output",
                str(alternate_output),
            ],
            cwd=ROOT,
            check=True,
        )
        alternate_summary = json.loads((alternate_output / "summary.json").read_text())
        assert alternate_summary["symbol"] == "SYN-GAP"
        assert alternate_summary["evaluation_date_list"] == [
            "2026-02-12",
            *summary["evaluation_date_list"],
        ]
        assert alternate_summary["evidence"]["missing_price_dates"] == ["2026-02-12"]
