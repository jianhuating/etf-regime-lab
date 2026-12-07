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
from scripts.m1a_inputs import Bar
from scripts.m2_features import Settings, load_panel
from scripts.m3a import simulation_config
from scripts.m4b import nav_volatility, replay, risk_weight, targets_for, training
from scripts.m4b_actions import Dividend, Split, inverse_actions
from scripts.m4b_ledger import CASH, execute
from scripts.m4b_reconcile import reconcile

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("ETF_LAB_ROOT", ROOT.parent))
FIXTURE = LAB / "datasets/dev/m4b-v1"
M2 = LAB / "datasets/dev/m2-v2"
PAIR = ("S-LONG", "S-INVERSE")


def config(capital="1000", commission="0", slippage="0"):
    return simulation_config(
        {
            "starting_cash": capital,
            "commission_per_fill": commission,
            "slippage": slippage,
            "b2_sma_window": 5,
        },
        PAIR[0],
    )


def sessions(n):
    return [date(2026, 1, 5) + timedelta(days=i) for i in range(n)]


def quotes(calendar, long="10", inverse="10"):
    return {
        (name, d): Bar(Decimal(price), Decimal(price), True)
        for name, price in zip(PAIR, (long, inverse), strict=True)
        for d in calendar
    }


def test_frozen_oracle_replay_and_prefix():
    oracle = json.loads((FIXTURE / "oracle.json").read_text())
    calendar = [date.fromisoformat(row[0]) for row in oracle["sessions"]]
    bars = {
        (symbol, d): Bar(Decimal(price), Decimal(price), True)
        for d, row in zip(calendar, oracle["sessions"], strict=True)
        for symbol, price in zip(PAIR, row[1:3], strict=True)
        if price is not None
    }
    event = oracle["inverse_reverse_split"]
    actions = {
        (PAIR[1], calendar[event["effective_session"] - 1], "split"): Split(
            Fraction(1, event["old_units_per_new"]),
            calendar[event["cash_pay_session"] - 1],
            Decimal(event["nav_per_new_unit"]),
        )
    }
    states = dict(zip(("BULL", "BEAR", "FLAT"), (*PAIR, CASH), strict=True))
    targets = [states[row[-1]] for row in oracle["sessions"]]
    cfg = config(oracle["starting_cash"], oracle["commission"], oracle["slippage"])
    daily, fills = replay(
        calendar, targets, (bars, actions, PAIR), cfg, 1, "inverse_mapping"
    )
    actual_fills = [
        [
            calendar.index(row["date"]) + 1,
            "LONG" if row["symbol_traded"] == PAIR[0] else "INVERSE",
            row["side"],
            row["quantity"],
            row["sell_tax"],
        ]
        for row in fills
    ]
    assert actual_fills == [[*row[:4], Decimal(row[4])] for row in oracle["fills"]]
    assert [
        [
            row[k]
            for k in (
                "long_shares",
                "inverse_shares",
                "cash",
                "fractional_receivable",
                "nav",
            )
        ]
        for row in daily
    ] == [
        [*expected[:2], *map(Decimal, expected[2:])]
        for expected in oracle["closing_ledger"]
    ]
    assert daily[4]["inverse_stale"]
    assert daily[6]["fractional_receivable"] == 10 and daily[7]["fractional_paid"] == 10
    for end in range(1, len(calendar) + 1):
        before, before_fills = replay(
            calendar[:end],
            targets[:end],
            (bars, actions, PAIR),
            cfg,
            1,
            "inverse_mapping",
        )
        assert before == daily[:end]
        assert before_fills == [
            fill for fill in fills if fill["date"] <= calendar[end - 1]
        ]


@pytest.mark.parametrize(("delay", "switch_day"), [(1, 3), (2, 4)])
def test_two_legs_sell_first_use_net_credit(delay, switch_day):
    calendar = sessions(6)
    bars = quotes(calendar)
    targets = [PAIR[0]] * 2 + [PAIR[1]] * 4
    cfg = config(commission="20", slippage="0.001")
    daily, fills = replay(
        calendar, targets, (bars, {}, PAIR), cfg, delay, "inverse_mapping"
    )
    sell, buy = fills[-2:]
    assert sell["date"] == buy["date"] == calendar[switch_day]
    assert [sell["sequence"], buy["sequence"]] == [1, 2]
    assert [sell["side"], buy["side"]] == ["sell", "buy"]
    assert sell["sell_tax"] == sell["price"] * sell["quantity"] * Decimal("0.001")
    net = daily[switch_day - 1]["cash"] + sell["cash_change"]
    assert -buy["cash_change"] <= net < -buy["cash_change"] + buy["price"]
    assert all(
        not (r["long_shares"] and r["inverse_shares"]) and r["cash"] >= 0 for r in daily
    )


def test_each_leg_counts_its_eligible_opens_and_keeps_unreplaced_exit():
    calendar = sessions(8)
    bars = quotes(calendar)
    del bars[PAIR[1], calendar[3]]
    targets = [PAIR[0]] * 2 + [PAIR[1]] * 6
    _, fills = replay(
        calendar, targets, (bars, {}, PAIR), config(), 2, "inverse_mapping"
    )
    assert [row["date"] for row in fills] == [calendar[2], calendar[4], calendar[5]]
    assert [row["eligible_opens"] for row in fills] == [2, 2, 2]
    targets[3] = CASH  # Retain the existing sell leg, cancel the pending buy.
    for i in range(4, len(calendar)):
        targets[i] = CASH
    _, fills = replay(
        calendar, targets, (bars, {}, PAIR), config(), 2, "inverse_mapping"
    )
    assert [(row["date"], row["side"]) for row in fills] == [
        (calendar[2], "buy"),
        (calendar[4], "sell"),
    ]


def test_replaced_buy_keeps_delayed_sell_progress():
    calendar = sessions(7)
    long, inverse = PAIR
    daily, fills = replay(
        calendar,
        [long, long, CASH, inverse, inverse, inverse, inverse],
        (quotes(calendar), {}, PAIR),
        config(),
        2,
        "inverse_mapping",
    )
    assert [
        (f["date"], f["symbol_traded"], f["side"], f["target_at"]) for f in fills
    ] == [
        (calendar[2], long, "buy", calendar[0]),
        (calendar[4], long, "sell", calendar[2]),
        (calendar[5], inverse, "buy", calendar[3]),
    ]
    assert not daily[4]["long_shares"] and not daily[4]["inverse_shares"]


def test_inverse_mapping_must_exit_after_unknown_signal_despite_new_target():
    calendar = sessions(6)
    long, inverse = PAIR
    bars = quotes(calendar)
    del bars[inverse, calendar[2]]
    daily, fills = replay(
        calendar,
        [inverse, None, inverse, long, long, long],
        (bars, {}, PAIR),
        config(),
        1,
        "inverse_mapping",
    )
    assert [(f["date"], f["symbol_traded"], f["side"]) for f in fills] == [
        (calendar[1], inverse, "buy"),
        (calendar[3], inverse, "sell"),
        (calendar[4], long, "buy"),
    ]
    assert daily[2]["inverse_stale"] and daily[2]["target_after_close"] is None
    assert daily[3]["long_shares"] == daily[3]["inverse_shares"] == 0


def test_receivable_is_not_available_until_payment_close_and_round_half_up():
    calendar = sessions(6)
    bars = quotes(calendar, long="2", inverse="2")
    actions = {
        (PAIR[1], calendar[2], "split"): Split(
            Fraction(1, 3), calendar[4], Decimal("1.5")
        )
    }
    targets = [PAIR[1], PAIR[1], PAIR[0], PAIR[0], CASH, CASH]
    daily, fills = replay(
        calendar, targets, (bars, actions, PAIR), config("10"), 1, "inverse_mapping"
    )
    assert daily[2]["inverse_shares"] == 1 and daily[2]["fractional_receivable"] == 1
    assert (
        daily[3]["long_shares"] == 0
    )  # Sell yields 1.998; including receivable would buy.
    assert daily[4]["long_shares"] == 0 and daily[4]["fractional_paid"] == 1
    assert daily[4]["cash"] == Decimal("2.998")
    assert [row["side"] for row in fills] == ["buy", "sell"]


def test_dividends_one_shot_budget_and_no_retry():
    calendar = sessions(5)
    bars = quotes(calendar)
    actions = {
        (PAIR[0], calendar[1], "dividend"): Dividend(Decimal("1.25"), calendar[3])
    }
    daily, fills = replay(
        calendar,
        [PAIR[0]] * 5,
        (bars, actions, PAIR),
        config(),
        1,
        "risk_matched",
        passive=True,
        budget=Decimal(55),
    )
    assert len(fills) == 1 and fills[0]["quantity"] == 5
    assert daily[-1]["cash"] == Decimal("956.25") and daily[3][
        "dividend_at_close"
    ] == Decimal("6.25")
    bars[PAIR[0], calendar[1]] = Bar(Decimal(2), Decimal(2), True)
    _, fills = replay(
        calendar,
        [PAIR[0]] * 5,
        (bars, actions, PAIR),
        config(),
        1,
        "exposure_matched",
        passive=True,
        budget=Decimal(5),
    )
    assert not fills


def test_risk_weight_na_cap_and_training_cutoff():
    assert risk_weight(Decimal(0), Decimal("0.01")) == (0, None)
    assert risk_weight(Decimal("0.02"), Decimal("0.01")) == (1, None)
    assert risk_weight(Decimal("0.01"), Decimal("0.02")) == (Decimal("0.5"), None)
    assert (
        risk_weight(Decimal("0.01"), Decimal(0))[1] == "zero_or_missing_b1_volatility"
    )
    assert nav_volatility(
        [{"nav": Decimal(100)}, {"nav": Decimal(110)}], Decimal(100)
    ) == Decimal("0.05")
    calendar = sessions(6)
    train = calendar[:4]
    bars = quotes(calendar)
    bars[PAIR[0], train[2]] = Bar(Decimal(10), Decimal(12), True)
    targets = {
        "fixed": [PAIR[0], CASH, CASH, CASH],
        "inverse_mapping": [PAIR[1], CASH, CASH, CASH],
        "score_known": [True] * 4,
    }
    before = training(train, targets, (bars, {}, PAIR), config(), 1)
    altered = bars | {(PAIR[0], calendar[-1]): Bar(Decimal(1000), Decimal(1000), True)}
    assert before == training(train, targets, (altered, {}, PAIR), config(), 1)
    assert before["training_b1_volatility"] > 0
    assert (
        before["training_mapping_volatility"] > 0
    )  # The taxed exit enters the estimator.


def test_ledger_reconciliation_rejects_tampered_sell_tax():
    calendar = sessions(4)
    bars = quotes(calendar)
    cfg = config()
    daily, fills = execute(
        calendar, [PAIR[0], CASH, CASH, CASH], bars, {}, cfg, 1, PAIR, "fixed"
    )
    fills[1]["sell_tax"] = Decimal(0)
    with pytest.raises(ValueError, match="costs"):
        reconcile(daily, fills, bars, {}, cfg, PAIR)


def test_signal_prefix_and_configurable_symbol():
    settings = Settings.parse(
        json.loads((ROOT / "config/m2/synthetic.json").read_text())
    )
    calendar, observations, actions = load_panel(M2, settings)
    pair = "SYN-REGIME", "SYN-TURN"
    original = targets_for(pair[0], calendar, observations, actions, settings, pair)
    replacement = {
        (PAIR[0], d): bar
        for (symbol, d), bar in observations.items()
        if symbol == pair[0]
    }
    renamed = targets_for(PAIR[0], calendar, replacement, {}, settings, PAIR)
    for rule, values in original.items():
        translation = dict(zip(pair, PAIR, strict=True))
        assert renamed[rule] == [translation.get(value, value) for value in values]
        prefix = targets_for(
            pair[0], calendar[:33], observations, actions, settings, pair
        )
        assert prefix[rule] == values[:33]


def test_json_actions_and_offline_artifact_contract():
    out = ROOT / ".output"
    out.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=out) as path:
        target = Path(path)
        calendar = sessions(4)
        events = target / "corporate-actions.json"
        event = {
            "symbol": PAIR[1],
            "type": "split",
            "effective_date": str(calendar[1]),
            "old_units": 7,
            "new_units": 1,
            "cash_pay_date": str(calendar[3]),
            "reference_nav": "22.71",
        }
        events.write_text(json.dumps([event]))
        assert inverse_actions(events, PAIR[1], calendar)[
            PAIR[1], calendar[1], "split"
        ] == Split(Fraction(1, 7), calendar[3], Decimal("22.71"))
        events.write_text(json.dumps([event, event]))
        with pytest.raises(ValueError, match="duplicated"):
            inverse_actions(events, PAIR[1], calendar)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.m4b",
                "--input-dir",
                str(M2),
                "--config",
                "config/m4b/synthetic.json",
                "--output",
                path,
            ],
            cwd=ROOT,
            check=True,
        )
        manifest = json.loads((target / "manifest.json").read_text())
        assert manifest["data_class"] == "synthetic"
        assert all(
            sha256(target / name) == digest
            for name, digest in manifest["artifact_sha256"].items()
        )
        for name, keys in (
            ("daily.csv", ("symbol", "fold", "scenario", "strategy", "date")),
            (
                "fills.csv",
                ("symbol", "fold", "scenario", "strategy", "date", "sequence"),
            ),
        ):
            with (target / name).open(newline="") as stream:
                identities = [
                    tuple(row[key] for key in keys) for row in csv.DictReader(stream)
                ]
                assert len(set(identities)) == manifest["rows"][name]
        summary = json.loads((target / "summary.json").read_text())["runs"]
        assert any(
            row["reason"] == "no_effective_validation_sessions" for row in summary
        )
        assert any(
            row["strategy"] == "risk_matched" and row["reason"] is None
            for row in summary
        )
