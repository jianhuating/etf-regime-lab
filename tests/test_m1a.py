import csv
import json
import os
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from scripts.m1a_inputs import Action, Config, day, load_bars, load_inputs
from scripts.m1a_ledger import reconcile, simulate

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("ETF_LAB_ROOT", ROOT.parent))
FIXTURE = LAB / "datasets" / "dev" / "m1a-v1"


@pytest.fixture
def oracle():
    return json.loads((FIXTURE / "oracle.json").read_text())


def setup_case(case):
    config = Config.parse(
        json.loads((ROOT / "config" / "m1a" / f"{case}.json").read_text())
    )
    return config, load_inputs(FIXTURE, config)


def strategy_rows(records, strategy):
    return [row for row in records if row["strategy"] == strategy]


@pytest.mark.parametrize(
    ("case", "strategies"),
    [("initial", ("B0", "B1", "B2")), ("alternate", ("B2",)), ("cost", ("B2",))],
)
def test_frozen_oracle(case, strategies, oracle):
    config, inputs = setup_case(case)
    daily, fills = simulate(*inputs, config)
    expected = oracle[f"{case}_case"]
    assert config.currency == oracle["currency"]
    assert config.starting_cash == oracle["starting_cash"]
    assert config.sma_window == oracle["sma_window"]
    for field in (
        "signal_symbol",
        "traded_symbol",
        "comparison_symbol",
        "commission_per_fill",
        "slippage",
    ):
        if field in expected:
            assert getattr(config, field) == expected[field]
    for strategy in strategies:
        assert [row["nav"] for row in strategy_rows(daily, strategy)] == expected[
            strategy
        ]["nav"]
        assert [
            [row[key] for key in ("date", "side", "quantity", "raw_price")]
            for row in strategy_rows(fills, strategy)
        ] == expected[strategy]["fills"]


def test_corporate_oracle(oracle):
    config, inputs = setup_case("corporate")
    daily, fills = simulate(*inputs, config)
    expected = oracle["corporate_case"]
    baseline = strategy_rows(daily, "B1")
    assert baseline[-1]["date"] == expected["sessions_end"]
    assert [row["nav"] for row in baseline] == expected["B1"]["nav"]
    assert baseline[-1]["cash"] == expected["B1"]["final_cash"]
    assert baseline[-1]["shares"] == expected["B1"]["final_shares"]
    assert baseline[1]["split_share_change"] == 100
    assert baseline[2]["dividend_entitlement"] == baseline[2]["dividend_paid"] == 100
    assert (
        strategy_rows(daily, "B2")[1]["close_signal"]
        == expected["B2_signal_after_split_day_close"]
    )
    assert len(strategy_rows(fills, "B1")) == 1


@pytest.mark.parametrize("case", ("initial", "alternate", "cost", "corporate"))
def test_every_prefix(case):
    config, (sessions, bars, actions) = setup_case(case)
    full_daily, full_fills = simulate(sessions, bars, actions, config)
    for count in range(1, len(sessions) + 1):
        prefix = sessions[:count]
        limited_bars = {key: bar for key, bar in bars.items() if key[1] in prefix}
        limited_actions = {
            key: action for key, action in actions.items() if key[1] in prefix
        }
        daily, fills = simulate(prefix, limited_bars, limited_actions, config)
        end = prefix[-1].isoformat()
        assert daily == [row for row in full_daily if row["date"] <= end]
        assert fills == [row for row in full_fills if row["date"] <= end]


@pytest.mark.parametrize("missing_bar", (False, True))
def test_pending_buy_superseded_on_unavailable_open(missing_bar):
    config, (sessions, bars, actions) = setup_case("initial")
    key = config.traded_symbol, sessions[2]
    if missing_bar:
        del bars[key]
    else:
        bars[key] = replace(bars[key], open_available=False)
    daily, fills = simulate(sessions, bars, actions, config)
    timing = strategy_rows(daily, "B2")
    assert [row["nav"] for row in timing] == [1000] * 4
    assert [row["target_after_close"] for row in timing] == [0, 1, 0, 0]
    assert timing[2]["close_signal"] == (None if missing_bar else 0)
    assert not timing[2]["open_available"]
    assert strategy_rows(fills, "B2") == []
    assert strategy_rows(daily, "B1")[2]["stale_mark"] == int(missing_bar)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("duplicate", "out-of-order"),
        ("reverse", "out-of-order"),
        ("invalid", "invalid OHLC"),
        ("nonfinite", "finite decimal"),
    ],
)
def test_rejects_invalid_bars(mutation, message):
    config, (sessions, _, _) = setup_case("initial")
    with (FIXTURE / config.bars).open(newline="") as source:
        reader = csv.DictReader(source)
        fields = reader.fieldnames
        rows = list(reader)
    if mutation == "duplicate":
        rows.insert(1, rows[0].copy())
    elif mutation == "reverse":
        rows[:2] = reversed(rows[:2])
    else:
        rows[0]["open"] = "-10" if mutation == "invalid" else "NaN"
    runtime = ROOT / ".runtime"
    runtime.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=runtime) as temporary:
        path = Path(temporary) / "bars.csv"
        with path.open("w", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        with pytest.raises(ValueError, match=message):
            load_bars(path, set(sessions))


@pytest.mark.parametrize("case", ("initial", "alternate", "cost", "corporate"))
def test_every_fill_and_action_reconciles(case):
    config, inputs = setup_case(case)
    daily, fills = simulate(*inputs, config)
    by_session = {(row["strategy"], row["date"]): row for row in fills}
    assert len(by_session) == len(fills)
    for strategy in ("B0", "B1", "B2"):
        shares, cash = 0, config.starting_cash
        for row in strategy_rows(daily, strategy):
            shares += row["split_share_change"]
            cash += row["dividend_paid"]
            if fill := by_session.get((strategy, row["date"])):
                quantity = fill["quantity"]
                assert fill["commission"] == config.commission_per_fill
                assert fill["slippage_cost"] == 0
                if fill["side"] == "buy":
                    assert quantity * fill["price"] + fill["commission"] <= cash
                    assert (quantity + 1) * fill["price"] + fill["commission"] > cash
                    shares += quantity
                    cash -= quantity * fill["price"] + fill["commission"]
                else:
                    assert quantity == shares
                    shares -= quantity
                    cash += quantity * fill["price"] - fill["commission"]
            assert row["shares"] == shares >= 0
            assert row["cash"] == cash >= 0
            assert row["nav"] == cash + shares * (row["mark"] or 0)


def test_commission_and_slippage_reduce_nav():
    config, inputs = setup_case("initial")
    for changes, expected_prices, expected_final in (
        ({"commission_per_fill": Decimal(1)}, [13, 8], 618),
        (
            {"slippage": Decimal("0.001")},
            [Decimal("13.013"), Decimal("7.992")],
            Decimal("618.404"),
        ),
    ):
        daily, fills = simulate(*inputs, replace(config, **changes))
        timing_fills = strategy_rows(fills, "B2")
        assert [row["price"] for row in timing_fills] == expected_prices
        assert [row["quantity"] for row in timing_fills] == [76, 76]
        assert strategy_rows(daily, "B2")[-1]["nav"] == expected_final


def test_dividend_uses_prior_close_shares_and_waits_for_payment():
    config, (sessions, bars, actions) = setup_case("corporate")
    key = config.traded_symbol, sessions[2], "dividend"
    actions[key] = replace(actions[key], payment=day("2026-01-08"))
    daily, _ = simulate(sessions, bars, actions, config)
    last = strategy_rows(daily, "B1")[-1]
    assert last["dividend_entitlement"] == 100
    assert last["dividend_paid"] == last["cash"] == 0
    assert last["nav"] == 1200


def test_b1_uses_comparison_symbol_when_returns_diverge():
    config, (sessions, bars, actions) = setup_case("alternate")
    last_traded = config.traded_symbol, sessions[-1]
    bars[last_traded] = replace(bars[last_traded], close=Decimal(25))
    daily, fills = simulate(sessions, bars, actions, config)
    assert strategy_rows(fills, "B1")[0]["symbol"] == config.comparison_symbol
    assert [row["nav"] for row in strategy_rows(daily, "B1")] == [1000, 1200, 900, 800]


def test_missing_signal_requires_two_new_consecutive_closes():
    config, (sessions, bars, actions) = setup_case("alternate")
    sessions.append(day("2026-01-09"))
    symbol = config.signal_symbol
    del bars[symbol, sessions[2]]
    bars[symbol, sessions[3]] = replace(bars[symbol, sessions[3]], close=Decimal(14))
    bars[symbol, sessions[4]] = replace(bars[symbol, sessions[3]], close=Decimal(15))
    daily, _ = simulate(sessions, bars, actions, config)
    assert [row["close_signal"] for row in strategy_rows(daily, "B2")] == [
        0,
        1,
        None,
        0,
        1,
    ]


def test_dividend_cash_is_available_for_payment_date_open():
    config, (sessions, bars, actions) = setup_case("initial")
    payment = day("2026-01-09")
    sessions.append(payment)
    symbol = config.traded_symbol
    fourth = sessions[3]
    bars[symbol, fourth] = replace(bars[symbol, fourth], close=Decimal(10))
    bars[symbol, payment] = replace(bars[symbol, fourth], close=Decimal(11))
    actions[symbol, fourth, "dividend"] = Action(
        symbol, "dividend", fourth, payment, Decimal(1)
    )
    daily, fills = simulate(sessions, bars, actions, config)
    reconcile(sessions, bars, actions, config, daily, fills)
    assert strategy_rows(daily, "B2")[-1]["dividend_paid"] == 76
    assert strategy_rows(fills, "B2")[-1]["quantity"] == 87


def test_runtime_reconciliation_rejects_tampered_artifacts():
    config, (sessions, bars, actions) = setup_case("corporate")
    daily, fills = simulate(sessions, bars, actions, config)
    reconcile(sessions, bars, actions, config, daily, fills)
    with pytest.raises(ValueError, match="invalid fill costs"):
        reconcile(
            sessions,
            bars,
            actions,
            config,
            daily,
            [
                {**fills[0], "cash_change": 0},
            ],
        )
    daily[-1]["nav"] += 1
    with pytest.raises(ValueError, match="ledger reconciliation failed"):
        reconcile(sessions, bars, actions, config, daily, fills)


def test_unavailable_open_config_runs_without_a_timing_fill():
    config, inputs = setup_case("unavailable-open")
    daily, fills = simulate(*inputs, config)
    assert [row["nav"] for row in strategy_rows(daily, "B2")] == [1000] * 4
    assert strategy_rows(fills, "B2") == []
