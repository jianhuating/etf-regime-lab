"""Offline E09 engineering replay on the checksum-pinned shared synthetic fixture."""

import argparse
import os
import subprocess
import sys
from bisect import bisect_left, bisect_right
from decimal import Decimal
from pathlib import Path

from scripts.e09_metrics import (
    annualized_delta,
    bootstrap,
    completed_round_trips,
    daily_returns,
    evaluate_gate,
    paired_days,
)
from scripts.m1a import sha256, write_csv, write_json
from scripts.m1a_inputs import day, load_bars
from scripts.m1a_ledger import signals
from scripts.m2_features import Settings, feature_rows, load_panel, point_in_time_panel
from scripts.m3a import simulation_config
from scripts.m3b import load_json
from scripts.m3b_policy import scenario_config
from scripts.m3b_validation import fixed_class
from scripts.m4b import exposure, replay, statistics
from scripts.m4b_actions import from_long
from scripts.m4b_ledger import CASH, SELL_TAX

M2_CHECKSUM_LIST = "3f2c4bb10becc7ea28ab39043d4ce4ed0f13c5691eb7c83fe99565fe319b95c7"
SCENARIOS = ("base", "double", "extra_delay")
STRATEGIES = ("B0", "B1", "B2", "fixed", "exposure_matched")
DATE_KEYS = ("training_start", "training_end", "evaluation_start", "evaluation_end")
M2_CONFIG = Path("config/m2/synthetic.json")
DAILY_FIELDS = [
    "symbol",
    "scenario",
    "strategy",
    "date",
    "open_target",
    "target_after_close",
    "shares",
    "mark",
    "open_available",
    "stale",
    "split_change",
    "dividend_entitlement",
    "dividend_before_open",
    "dividend_at_close",
    "dividend_paid",
    "fractional_accrued",
    "fractional_paid",
    "fractional_receivable",
    "market_value",
    "cash",
    "nav",
    "daily_return",
]
FILL_FIELDS = [
    "symbol",
    "scenario",
    "strategy",
    "date",
    "sequence",
    "side",
    "quantity",
    "raw_price",
    "price",
    "commission",
    "slippage_cost",
    "sell_tax",
    "cash_change",
    "target_at",
    "delay_sessions",
    "eligible_opens",
]


def approved_fixture():
    root = Path(os.environ.get("ETF_LAB_ROOT", Path.cwd().parent))
    fixture = root / "datasets/dev/m2-v2"
    checksum_list = fixture / "SHA256SUMS"
    if sha256(checksum_list) != M2_CHECKSUM_LIST:
        raise ValueError("E09 accepts only the checksum-pinned m2-v2 synthetic fixture")
    for line in checksum_list.read_text().splitlines():
        digest, name = line.split()
        if sha256(fixture / name) != digest:
            raise ValueError(f"m2-v2 fixture checksum mismatch: {name}")
    return fixture


def load_settings(path):
    values = load_json(path)
    required = {
        "schema_version",
        "data_class",
        "symbol",
        "starting_cash",
        "commission_per_fill",
        "slippage",
        "b2_sma_window",
        *DATE_KEYS,
    }
    if (
        not isinstance(values, dict)
        or values.keys() != required
        or type(values["schema_version"]) is not int
        or values["schema_version"] != 1
    ):
        raise ValueError("E09 configuration must use schema version 1")
    if values["data_class"] != "synthetic":
        raise ValueError("E09 CLI accepts synthetic configuration only")
    if not isinstance(values["symbol"], str) or not values["symbol"].strip():
        raise ValueError("symbol is required")
    if type(values["b2_sma_window"]) is not int or values["b2_sma_window"] != 5:
        raise ValueError("E09 requires B2 SMA(5)")
    window = dict(zip(DATE_KEYS, (day(values[key]) for key in DATE_KEYS), strict=True))
    if (
        not window["training_start"]
        <= window["training_end"]
        < window["evaluation_start"]
        <= window["evaluation_end"]
    ):
        raise ValueError("training and evaluation dates must be ordered and disjoint")
    config = simulation_config(values, values["symbol"])
    if (config.starting_cash, config.commission_per_fill, config.slippage) != (
        Decimal(100000),
        Decimal(20),
        Decimal("0.001"),
    ):
        raise ValueError(
            "E09 synthetic capital, base commission and slippage are fixed"
        )
    return values, window, config


def target_signals(symbol, sessions, observations, actions, settings):
    normalized = point_in_time_panel(symbol, sessions, observations, actions)
    return [
        (symbol if fixed_class(score, inclusive=True) == "BULL" else CASH)
        if (score := row["displacement"]) is not None
        else None
        for row in feature_rows(symbol, sessions, normalized, settings)
    ]


def interval(sessions, start, end):
    return slice(bisect_left(sessions, start), bisect_right(sessions, end))


def freeze_weights(dates, targets, market, config, *, complete_window=True):
    bars, _, (symbol, _) = market
    reason = None
    if not complete_window:
        reason = "training_calendar_endpoints_missing"
    elif not dates:
        reason = "no_training_sessions"
    elif all(target is None for target in targets):
        reason = "no_valid_training_signals"
    elif not any((symbol, d) in bars and bars[symbol, d].open_available for d in dates):
        reason = "no_tradable_training_open"
    frozen = {}
    for scenario in SCENARIOS:
        costs, delay = scenario_config(config, scenario)
        weight = None
        if reason is None:
            daily, _ = replay(dates, targets, market, costs, delay, "fixed")
            weight = exposure(daily)
        frozen[scenario] = {
            "training_start": dates[0] if dates else None,
            "training_end": dates[-1] if dates else None,
            "training_sessions": len(dates),
            "weight": weight,
            "buy_budget": config.starting_cash * weight if weight is not None else None,
            "commission_per_fill": costs.commission_per_fill,
            "slippage": costs.slippage,
            "eligible_open_delay": delay,
            "sell_tax_rate": SELL_TAX,
            "reason": reason,
        }
    return frozen


def daily_export(symbol, raw, capital):
    return [
        {
            "date": row["date"],
            "symbol": symbol,
            "open_target": row["open_target"],
            "target_after_close": row["target_after_close"],
            "shares": row["long_shares"],
            "mark": row["long_mark"],
            "open_available": row["long_open_available"],
            "stale": row["long_stale"],
            "split_change": row["long_split_change"],
            "market_value": row["risk_market_value"],
            "cash": row["cash"],
            "nav": row["nav"],
            "daily_return": ret,
        }
        | {
            key: row[key]
            for key in (
                "dividend_entitlement",
                "dividend_before_open",
                "dividend_at_close",
                "dividend_paid",
                "fractional_accrued",
                "fractional_paid",
                "fractional_receivable",
            )
        }
        for row, ret in zip(
            raw, daily_returns([row["nav"] for row in raw], capital), strict=True
        )
    ]


def scenario_replay(dates, fixed, sma, market, config, name, frozen):
    symbol = config.traded_symbol
    costs, delay = scenario_config(config, name)
    targets = {
        "B0": [CASH] * len(dates),
        "B1": [symbol] * len(dates),
        "B2": sma,
        "fixed": fixed,
        "exposure_matched": [symbol] * len(dates),
    }
    daily, trades, stats = {}, {}, {}
    for strategy in STRATEGIES:
        budget = frozen["buy_budget"] if strategy == "exposure_matched" else None
        reason = frozen["reason"] if strategy == "exposure_matched" else None
        if not dates or reason:
            stats[strategy] = {
                "reason": "no_evaluation_sessions" if not dates else reason
            }
            continue
        rows, fills = replay(
            dates,
            targets[strategy],
            market,
            costs,
            delay,
            strategy,
            passive=strategy in ("B1", "exposure_matched"),
            budget=budget,
        )
        if [row["date"] for row in rows] != dates or len(set(dates)) != len(dates):
            raise ValueError("strategy rows must have the same unique evaluation dates")
        if strategy == "exposure_matched" and (
            len(fills) > 1 or (fills and fills[0]["side"] != "buy")
        ):
            raise ValueError("exposure comparator must use one buy at most")
        daily[strategy] = daily_export(symbol, rows, config.starting_cash)
        trades[strategy] = fills
        stats[strategy] = statistics(rows, fills, costs) | {
            "reason": None,
            "completed_round_trips": completed_round_trips(fills),
            "exposure_fraction": Decimal(sum(row["long_shares"] > 0 for row in rows))
            / len(rows),
        }
    pairs = (
        paired_days(daily["fixed"], daily["exposure_matched"], dates)
        if "exposure_matched" in daily
        else []
    )
    return daily, trades, stats, pairs


def run(args):
    output = args.output.resolve()
    root = (Path.cwd() / ".output").resolve()
    if output == root or not output.is_relative_to(root):
        raise ValueError("output must be a run subdirectory within .output")
    if args.config.resolve().is_relative_to(output):
        raise ValueError("configuration must be separate from output")
    values, window, config = load_settings(args.config)
    fixture = approved_fixture()
    symbol = values["symbol"]
    settings = Settings.parse(load_json(M2_CONFIG) | {"symbols": [symbol]})
    if settings.displacement_window != 5:
        raise ValueError("E09 requires M2 five-session displacement")
    sessions, observations, actions = load_panel(fixture, settings)
    dates_set = set(sessions)
    all_bars = load_bars(fixture / "bars.csv", dates_set)
    bars = {key: bar for key, bar in all_bars.items() if key[0] == symbol}
    market = bars, from_long(actions), (symbol, None)
    train = interval(sessions, window["training_start"], window["training_end"])
    evaluation = interval(
        sessions, window["evaluation_start"], window["evaluation_end"]
    )
    training_dates = sessions[train]
    evaluation_dates = sessions[evaluation]
    train_prefix = sessions[: train.stop]
    train_targets = target_signals(
        symbol, train_prefix, observations, actions, settings
    )[train]
    weights = freeze_weights(
        training_dates,
        train_targets,
        market,
        config,
        complete_window=all(window[k] in dates_set for k in DATE_KEYS[:2]),
    )
    evaluation_prefix = sessions[: evaluation.stop]
    fixed = target_signals(symbol, evaluation_prefix, observations, actions, settings)[
        evaluation
    ]
    sma = [
        symbol if value else CASH if value is not None else None
        for value in signals(evaluation_prefix, bars, actions, config)
    ][evaluation]

    daily, trades, paired, summaries, increments = [], [], [], {}, {}
    for scenario in SCENARIOS:
        days, fills, summary, pairs = scenario_replay(
            evaluation_dates, fixed, sma, market, config, scenario, weights[scenario]
        )
        summaries[scenario] = summary
        increments[scenario] = [row["delta"] for row in pairs]
        paired.extend({"symbol": symbol, "scenario": scenario} | row for row in pairs)
        for strategy in STRATEGIES:
            key = {"symbol": symbol, "scenario": scenario, "strategy": strategy}
            daily.extend(key | row for row in days.get(strategy, ()))
            trades.extend(
                key | {k: v for k, v in row.items() if k != "symbol_traded"}
                for row in fills.get(strategy, ())
            )
    base = summaries["base"]
    boot = bootstrap(increments["base"])
    gate_inputs = {
        "sessions": len(evaluation_dates),
        "completed_round_trips": base["fixed"].get("completed_round_trips", 0),
        "sound_data_and_execution": False,
        "annualized_delta": boot["annualized_delta"],
        "ci95_lower": boot["ci95"][0] if boot["ci95"] else None,
        "candidate_drawdown": base["fixed"].get("max_drawdown"),
        "benchmark_drawdown": base["exposure_matched"].get("max_drawdown"),
        "double_cost_delta": annualized_delta(increments["double"]),
        "extra_delay_delta": annualized_delta(increments["extra_delay"]),
    }
    missing = [date for date in evaluation_dates if (symbol, date) not in bars]
    outputs = {
        "daily.csv": (DAILY_FIELDS, daily),
        "fills.csv": (FILL_FIELDS, trades),
        "paired-returns.csv": (
            (
                "symbol",
                "scenario",
                "date",
                "candidate_return",
                "benchmark_return",
                "delta",
            ),
            paired,
        ),
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, (fields, records) in outputs.items():
        write_csv(output / name, fields, records)
    write_json(
        output / "weights.json",
        {
            "symbol": symbol,
            "data_class": "synthetic",
            "method": "same_scenario_training_mean_close_etf_value_over_nav",
            "scenarios": weights,
        },
    )
    write_json(
        output / "summary.json",
        {
            "schema_version": 1,
            "data_class": "synthetic",
            "overall_status": "engineering_diagnostic",
            "symbol": symbol,
            "configured_window": window,
            "evaluation_sessions": len(evaluation_dates),
            "evaluation_date_list": evaluation_dates,
            "comparison": "fixed_vs_exposure_matched",
            "scenarios": summaries,
            "bootstrap": boot,
            "gate_inputs": gate_inputs,
            "gate": evaluate_gate(gate_inputs),
            "evidence": {
                "reasons": ["synthetic_data", "daily_open_execution_proxy"],
                "missing_configured_endpoints": [
                    key for key, d in window.items() if d not in dates_set
                ],
                "missing_price_dates": missing,
                "unavailable_open_dates": [
                    d
                    for d in evaluation_dates
                    if (symbol, d) not in bars or not bars[symbol, d].open_available
                ],
                "missing_fixed_signal_dates": [
                    d
                    for d, target in zip(evaluation_dates, fixed, strict=True)
                    if target is None
                ],
            },
        },
    )
    artifacts = (*outputs, "weights.json", "summary.json")
    write_json(
        output / "manifest.json",
        {
            "schema_version": 1,
            "data_class": "synthetic",
            "overall_status": "engineering_diagnostic",
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip(),
            "worktree_clean": not subprocess.check_output(
                ["git", "status", "--porcelain"], text=True
            ).strip(),
            "command": sys.orig_argv,
            "python_version": sys.version.split()[0],
            "config": values,
            "sell_tax_rate": SELL_TAX,
            "cash_interest": 0,
            "fixture": "m2-v2",
            "fixture_checksums_sha256": sha256(fixture / "SHA256SUMS"),
            "input_sha256": {
                name: sha256(fixture / name)
                for name in ("sessions.csv", "bars.csv", "actions.csv")
            },
            "config_sha256": sha256(args.config),
            "m2_config_sha256": sha256(M2_CONFIG),
            "lock_sha256": sha256(Path("uv.lock")),
            "artifact_sha256": {name: sha256(output / name) for name in artifacts},
            "rows": {name: len(records) for name, (_, records) in outputs.items()},
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", type=Path, default=Path("config/e09/synthetic.json")
    )
    parser.add_argument("--output", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (
        ValueError,
        TypeError,
        OSError,
        ArithmeticError,
        subprocess.CalledProcessError,
    ) as error:
        parser.exit(2, f"E09: {error}\n")


if __name__ == "__main__":
    main()
