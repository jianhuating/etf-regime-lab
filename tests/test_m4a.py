import csv
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from scripts.m1a import sha256
from scripts.m1a_inputs import Action, Bar, load_bars
from scripts.m1a_ledger import signals
from scripts.m2_features import Settings, load_panel
from scripts.m3a import simulation_config
from scripts.m3b import read_settings
from scripts.m3b_policy import execute, scenario_config
from scripts.m4a import evaluate_fold, fixed_targets, validated_daily
from scripts.m4a_ledger import reconcile, train_exposure
from scripts.m4a_stress import market_flags, stress_summary

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("ETF_LAB_ROOT", ROOT.parent))
M2_FIXTURE = LAB / "datasets/dev/m2-v2"
VALUES = {
    "starting_cash": "1000",
    "commission_per_fill": "20",
    "slippage": "0.001",
    "b2_sma_window": 5,
}


def dates(count):
    return [date(2026, 1, 5) + timedelta(days=i) for i in range(count)]


def flat_bars(symbol, sessions, price="10"):
    value = Decimal(price)
    return {(symbol, d): Bar(value, value, True) for d in sessions}


@pytest.mark.parametrize("scenario", ("zero", "base", "extra_delay"))
def test_hand_calculated_oracle(scenario):
    oracle = json.loads((LAB / "datasets/dev/m4a-v1/oracle.json").read_text())
    symbol = oracle["symbol"]
    sessions = [date.fromisoformat(row[0]) for row in oracle["sessions"]]
    bars = {
        (symbol, d): Bar(Decimal(row[1]), Decimal(row[2]), row[3])
        for d, row in zip(sessions, oracle["sessions"], strict=True)
        if row[1] is not None
    }
    actions = {}
    for ex, pay, amount in oracle["dividends"]:
        ex_date, pay_date = date.fromisoformat(ex), date.fromisoformat(pay)
        actions[symbol, ex_date, "dividend"] = Action(
            symbol, "dividend", ex_date, pay_date, Decimal(amount)
        )
    targets = [row[4] for row in oracle["sessions"]]
    config, delay = scenario_config(
        simulation_config(VALUES | {"starting_cash": oracle["starting_cash"]}, symbol),
        scenario,
    )
    daily, fills = execute(
        sessions, targets, bars, actions, config, "fixed", delay, audit=True
    )
    reconcile(daily, fills, actions, config)
    for end in range(1, len(sessions) + 1):
        prefix_days, prefix_fills = execute(
            sessions[:end],
            targets[:end],
            bars,
            actions,
            config,
            "fixed",
            delay,
            audit=True,
        )
        assert prefix_days == daily[:end]
        assert prefix_fills == [
            fill for fill in fills if fill["date"] <= sessions[end - 1].isoformat()
        ]
    expected = oracle["expected"][scenario]
    assert [
        [
            sessions.index(date.fromisoformat(row["date"])) + 1,
            row["side"],
            row["quantity"],
        ]
        for row in fills
    ] == expected["fills"]
    assert [[row["shares"], row["cash"], row["nav"]] for row in daily] == [
        [shares, Decimal(cash), Decimal(nav)] for shares, cash, nav in expected["tape"]
    ]
    assert daily[5]["dividend_at_close"] == Decimal(expected["dividend_on_session_6"])
    if scenario == "base":
        assert fills[2]["price"] == Decimal("9.009") and fills[2]["commission"] == 20
        assert daily[2]["stale_mark"] and not daily[3]["open_available"]


def test_exposure_budget_counts_cost_and_only_tries_once():
    symbol = "0050"
    calendar = dates(4)
    bars = flat_bars(symbol, calendar)
    bars[symbol, calendar[0]] = Bar(Decimal(10), Decimal(10), False)
    config = simulation_config(VALUES, symbol)
    for scenario, fill_day, price, commission in (
        ("base", 1, "10.010", 20),
        ("double", 1, "10.020", 40),
        ("extra_delay", 2, "10.010", 20),
    ):
        costs, delay = scenario_config(config, scenario)
        budget = Decimal(115)
        daily, fills = execute(
            calendar,
            [True] * 4,
            bars,
            {},
            costs,
            "exposure_matched",
            delay,
            buy_budget=budget,
            audit=True,
        )
        reconcile(daily, fills, {}, costs)
        assert len(fills) == 1
        [fill] = fills
        assert fill["date"] == calendar[fill_day].isoformat()
        assert fill["price"] == Decimal(price) and fill["commission"] == commission
        assert Decimal(0) < -fill["cash_change"] <= budget
        assert -fill["cash_change"] + fill["price"] > budget
        assert daily[-1]["cash"] == costs.starting_cash + fill["cash_change"]

    bars[symbol, calendar[2]] = Bar(Decimal(1), Decimal(1), True)
    daily, fills = execute(
        calendar,
        [True] * 4,
        bars,
        {},
        config,
        "exposure_matched",
        1,
        buy_budget=Decimal(25),
        audit=True,
    )
    assert not fills and all(row["cash"] == 1000 for row in daily)


def test_training_averages_all_sessions_and_handles_na():
    symbol = "0050"
    sessions = dates(4)
    bars = flat_bars(symbol, sessions)
    config, delay = scenario_config(simulation_config(VALUES, symbol), "zero")
    weight, reason = train_exposure(
        sessions, [None, True, True, True], bars, {}, config, delay
    )
    assert weight == Decimal("0.5") and reason is None
    assert train_exposure(sessions, [False] * 4, bars, {}, config, delay) == (0, None)
    assert train_exposure(sessions, [None] * 4, bars, {}, config, delay) == (
        None,
        "no_valid_training_signals",
    )
    assert train_exposure(sessions, [True] * 4, {}, {}, config, delay) == (
        None,
        "no_tradable_training_open",
    )


def test_stress_uses_prior_returns_gaps_and_effective_split():
    symbol = "0050"
    calendar = dates(27)
    bars = flat_bars(symbol, calendar)
    del bars[symbol, calendar[22]]
    actions = {
        (symbol, calendar[23], "split"): Action(
            symbol, "split", calendar[23], None, Decimal(2)
        )
    }
    bars[symbol, calendar[21]] = Bar(Decimal("10.2"), Decimal(10), True)
    bars[symbol, calendar[23]] = Bar(Decimal(5), Decimal(5), False)
    bars[symbol, calendar[24]] = Bar(Decimal("5.1"), Decimal(5), True)
    flags = list(market_flags(symbol, calendar, bars, actions))
    assert (
        flags[20]["high_volatility"] is None and flags[21]["high_volatility"] is False
    )
    assert flags[21]["overnight_gap"] is True  # Inclusive 2% threshold.
    assert flags[22]["missing_price"] and flags[22]["untradable_open"]
    assert flags[23]["overnight_gap"] is False and flags[23]["untradable_open"]
    assert flags[23]["high_volatility"] is None and flags[24]["overnight_gap"] is True
    for end in range(1, len(calendar) + 1):
        assert list(market_flags(symbol, calendar[:end], bars, actions)) == flags[:end]


def test_high_volatility_threshold_excludes_present_close():
    symbol = "0050"
    calendar = dates(23)
    price = Decimal(100)
    bars = {}
    for i, session in enumerate(calendar):
        bars[symbol, session] = Bar(price, price, True)
        if i < 20:
            price *= Decimal("1.021") if i % 2 else Decimal("0.979")
    flags = list(market_flags(symbol, calendar, bars, {}))
    assert flags[20]["high_volatility"] is None
    assert flags[21]["high_volatility"] is True


def test_daily_reconciliation_and_stress_denominators():
    symbol = "0050"
    calendar = dates(4)
    bars = flat_bars(symbol, calendar)
    del bars[symbol, calendar[2]]
    config = simulation_config(VALUES, symbol)
    daily, fills = execute(
        calendar, [True, True, None, False], bars, {}, config, "fixed", 1, audit=True
    )
    enriched = list(
        validated_daily(
            daily, fills, market_flags(symbol, calendar, bars, {}), {}, config
        )
    )
    assert enriched[2]["stale_mark"] and enriched[2]["missing_price"]
    assert enriched[1]["nav"] == enriched[1]["cash"] + enriched[1]["market_value"]
    assert enriched[1]["nav_daily_return"] < 0
    for kind in {row["kind"] for row in stress_summary(enriched)}:
        assert (
            sum(
                row["sessions"]
                for row in stress_summary(enriched)
                if row["kind"] == kind
            )
            == 4
        )
    damaged = [row.copy() for row in daily]
    damaged[1]["cash"] += 1
    with pytest.raises(ValueError, match="cash flows"):
        reconcile(damaged, fills, {}, config)


def test_m2_symbol_replacement_and_training_exposure_is_frozen():
    settings = Settings.parse(
        json.loads((ROOT / "config/m2/synthetic.json").read_text())
    )
    calendar, observations, actions = load_panel(M2_FIXTURE, settings)
    bars = load_bars(M2_FIXTURE / "bars.csv", set(calendar))
    _, folds = read_settings(ROOT / "config/m3b/synthetic.json")
    fold = folds[0]
    source, target = "SYN-REGIME", "0050"
    start = calendar.index(fold["validation_start"])

    def results(symbol, source_bars, source_observations):
        config = simulation_config(VALUES, symbol)
        fixed = fixed_targets(symbol, calendar, source_observations, {}, settings)
        b2 = list(signals(calendar, source_bars, {}, config))
        flags = list(market_flags(symbol, calendar, source_bars, {}))
        return fixed, evaluate_fold(
            fold, calendar, (source_bars, {}, flags), (fixed, b2), config
        )

    original, (_, _, summary, _) = results(source, bars, observations)
    renamed_bars = {(target, d): bar for (s, d), bar in bars.items() if s == source}
    renamed_observations = {
        (target, d): bar for (s, d), bar in observations.items() if s == source
    }
    renamed, (_, _, renamed_summary, _) = results(
        target, renamed_bars, renamed_observations
    )
    assert renamed == original
    assert renamed_summary == [row | {"symbol": target} for row in summary]
    changed = {
        key: type(obs)(obs.close * 2, obs.low * 2, Fraction(obs.volume))
        if key[1] >= calendar[start]
        else obs
        for key, obs in renamed_observations.items()
    }
    _, (_, _, disturbed_summary, _) = results(target, renamed_bars, changed)
    assert [row["training_exposure"] for row in summary] == [
        row["training_exposure"] for row in disturbed_summary
    ]
    assert (
        fixed_targets(source, calendar[:start], observations, actions, settings)
        == original[:start]
    )


def test_offline_artifacts_have_unique_keys_and_verified_provenance():
    output = ROOT / ".output"
    output.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output) as path:
        run = Path(path)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.m4a",
                "--input-dir",
                str(M2_FIXTURE),
                "--config",
                "config/m4a/synthetic.json",
                "--output",
                str(run),
            ],
            cwd=ROOT,
            check=True,
        )
        manifest = json.loads((run / "manifest.json").read_text())
        assert manifest["data_class"] == "synthetic"
        assert {
            name: sha256(run / name) for name in manifest["artifact_sha256"]
        } == manifest["artifact_sha256"]
        for name in ("daily.csv", "fills.csv"):
            with (run / name).open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            keys = [
                tuple(
                    row[key]
                    for key in ("symbol", "fold", "scenario", "strategy", "date")
                )
                for row in rows
            ]
            assert len(keys) == len(set(keys)) == manifest["rows"][name]
            assert all(
                row["tax_status"] == "unmodeled" and Decimal(row["tax_cost"]) == 0
                for row in rows
            )
        summary = json.loads((run / "summary.json").read_text())
        assert {row["strategy"] for row in summary["runs"]} == {
            "B0",
            "B1",
            "B2",
            "fixed",
            "exposure_matched",
        }
        assert summary["worst_folds"]
