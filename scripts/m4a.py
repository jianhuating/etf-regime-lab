"""Run the unlevered E08 transaction and execution stress protocol offline."""

import argparse
import subprocess
import sys
from pathlib import Path
from statistics import mean

from scripts.m1a import sha256, write_csv, write_json
from scripts.m1a_inputs import load_bars
from scripts.m1a_ledger import signals
from scripts.m2_features import Settings, feature_rows, load_panel, point_in_time_panel
from scripts.m3a import simulation_config
from scripts.m3b import load_json, read_settings
from scripts.m3b_policy import SCENARIOS, execute, performance, scenario_config
from scripts.m3b_validation import HORIZON, fixed_class, fold_indices
from scripts.m4a_ledger import ZERO, reconcile, train_exposure
from scripts.m4a_stress import THRESHOLD, WINDOW, market_flags, stress_summary

STRATEGIES = ("B0", "B1", "B2", "fixed", "exposure_matched")
KEY = "symbol fold scenario strategy date"
DAILY_FIELDS = (
    KEY + " open_available open_target target_after_close forced_exit shares mark"
    " market_value cash nav nav_daily_return exposure split_share_change dividend_entitlement"
    " dividend_before_open dividend_at_close dividend_paid high_volatility overnight_gap"
    " missing_price untradable_open stale_mark fills commission slippage_cost tax_cost tax_status"
).split()
FILL_FIELDS = (
    KEY + " side quantity raw_price price commission slippage_cost cash_change"
    " target_at delay_sessions eligible_opens tax_cost tax_status"
).split()


def reference_configs(path):
    values = load_json(path)
    if (
        not isinstance(values, dict)
        or values.keys() != {"schema_version", "m3b_config", "m2_config", "tax_status"}
        or type(values["schema_version"]) is not int
        or values["schema_version"] != 1
        or values["tax_status"] != "unmodeled"
    ):
        raise ValueError(
            "invalid M4A configuration: expected schema 1 and unmodeled tax"
        )
    paths = [Path(values[name]) for name in ("m3b_config", "m2_config")]
    config_root = (Path.cwd() / "config").resolve()
    if any(
        path.is_absolute() or not path.resolve().is_relative_to(config_root)
        for path in paths
    ):
        raise ValueError(
            "reference configurations must be relative files under config/"
        )
    return values, paths


def fixed_targets(symbol, sessions, observations, actions, settings):
    panel = point_in_time_panel(symbol, sessions, observations, actions)
    return [
        fixed_class(row["displacement"], inclusive=True) == "BULL"
        if row["displacement"] is not None
        else None
        for row in feature_rows(symbol, sessions, panel, settings)
    ]


def validated_daily(daily, fills, flags, actions, config):
    reconcile(daily, fills, actions, config)
    by_day = {row["date"]: row for row in fills}
    previous_nav = config.starting_cash
    for row, stress in zip(daily, flags, strict=True):
        fill = by_day.get(row["date"].isoformat())
        yield (
            row
            | stress
            | {
                "stale_mark": row["stale_mark"] and row["shares"] > 0,
                "nav_daily_return": row["nav"] / previous_nav - 1
                if previous_nav
                else None,
                "exposure": row["market_value"] / row["nav"] if row["nav"] else ZERO,
                "fills": int(fill is not None),
                "commission": fill["commission"] if fill else ZERO,
                "slippage_cost": fill["slippage_cost"] if fill else ZERO,
                "tax_cost": ZERO,
                "tax_status": "unmodeled",
            }
        )
        previous_nav = row["nav"]


def evaluate_fold(fold, sessions, market, targets, config):
    bars, actions, flags = market
    fixed, b2 = targets
    train_start, start, end = fold_indices(sessions, fold)
    end -= HORIZON
    dates = sessions[start:end] if end > start else []
    common_targets = {
        "B0": [False] * len(dates),
        "B1": [True] * len(dates),
        "B2": b2[start:end],
        "fixed": fixed[start:end],
        "exposure_matched": [True] * len(dates),
    }
    summary, stress, daily_rows, fill_rows = [], [], [], []
    for scenario in SCENARIOS:
        costs, delay = scenario_config(config, scenario)
        weight, weight_reason = train_exposure(
            sessions[train_start:start],
            fixed[train_start:start],
            bars,
            actions,
            costs,
            delay,
        )
        budget = costs.starting_cash * weight if weight is not None else None
        comparison = {}
        for strategy in STRATEGIES:
            key = {
                "symbol": config.traded_symbol,
                "fold": fold["id"],
                "scenario": scenario,
                "strategy": strategy,
            }
            item = key | {
                "reason": None,
                "train_start": sessions[train_start] if train_start < start else None,
                "train_end": sessions[start - 1] if train_start < start else None,
                "training_sessions": start - train_start,
                "training_exposure": weight,
                "training_exposure_reason": weight_reason,
                "buy_budget": budget if strategy == "exposure_matched" else None,
                "commission_per_fill": costs.commission_per_fill,
                "adverse_slippage": costs.slippage,
                "eligible_open_delay": delay,
                "tax_cost": ZERO,
                "tax_status": "unmodeled",
                "mean_exposure": None,
                "exposure_fraction": None,
                "net_return": None,
                "max_drawdown": None,
            }
            if not dates or (strategy == "exposure_matched" and weight is None):
                item["reason"] = (
                    "no_effective_validation_sessions" if not dates else weight_reason
                )
                comparison[strategy] = item
                continue

            strategy_budget = budget if strategy == "exposure_matched" else None
            raw, fills = execute(
                dates,
                common_targets[strategy],
                bars,
                actions,
                costs,
                strategy,
                delay,
                buy_budget=strategy_budget,
                audit=True,
            )
            if strategy_budget is not None and (
                len(fills) > 1
                or any(
                    fill["side"] != "buy" or -fill["cash_change"] > strategy_budget
                    for fill in fills
                )
            ):
                raise ValueError(
                    "exposure-matched buy exceeds its frozen budget or was repeated"
                )
            daily = list(validated_daily(raw, fills, flags[start:end], actions, costs))
            daily_rows.extend(key | row for row in daily)
            fill_rows.extend(
                key | row | {"tax_cost": ZERO, "tax_status": "unmodeled"}
                for row in fills
            )
            stress.extend(key | row for row in stress_summary(daily))
            comparison[strategy] = (
                item
                | performance(daily, fills, costs.starting_cash)
                | {
                    "mean_exposure": mean(row["exposure"] for row in daily),
                    "dividend_paid": sum((row["dividend_paid"] for row in daily), ZERO),
                }
            )
        matched = comparison["exposure_matched"]
        for row in comparison.values():
            for metric in (
                "mean_exposure",
                "exposure_fraction",
                "net_return",
                "max_drawdown",
            ):
                reference = matched[metric]
                row[f"{metric}_vs_matched"] = (
                    row[metric] - reference
                    if row[metric] is not None and reference is not None
                    else None
                )
            summary.append(row)
    return daily_rows, fill_rows, summary, stress


def worst_folds(runs):
    groups = {}
    for row in runs:
        if row["reason"] is None:
            key = row["symbol"], row["scenario"], row["strategy"]
            groups.setdefault(key, []).append(row)
    for key, rows in groups.items():
        worst_net = min(rows, key=lambda row: (row["net_return"], row["fold"]))
        worst_drawdown = max(rows, key=lambda row: (row["max_drawdown"], -row["fold"]))
        yield {
            "symbol": key[0],
            "scenario": key[1],
            "strategy": key[2],
            "lowest_net_return_fold": worst_net["fold"],
            "lowest_net_return": worst_net["net_return"],
            "largest_drawdown_fold": worst_drawdown["fold"],
            "largest_drawdown": worst_drawdown["max_drawdown"],
        }


def run(args):
    output = args.output.resolve()
    root = (Path.cwd() / ".output").resolve()
    if output == root or not output.is_relative_to(root):
        raise ValueError("output must be a run subdirectory within .output")
    if any(
        path.resolve().is_relative_to(output) for path in (args.config, args.input_dir)
    ):
        raise ValueError("inputs must be separate from outputs")

    options, (m3b_path, m2_path) = reference_configs(args.config)
    config_values, folds = read_settings(m3b_path)
    m2_values = load_json(m2_path) | {"symbols": config_values["symbols"]}
    settings = Settings.parse(m2_values)
    if settings.displacement_window != 5 or config_values["b2_sma_window"] != 5:
        raise ValueError("E08 requires five-session displacement and B2 SMA(5)")
    sessions, observations, actions = load_panel(args.input_dir, settings)
    bars = load_bars(args.input_dir / "bars.csv", set(sessions))
    daily, fills, summaries, stress = [], [], [], []
    for symbol in settings.symbols:
        config = simulation_config(config_values, symbol)
        if 2 * config.slippage >= 1:
            raise ValueError("doubled adverse slippage must be below 100%")
        targets = (
            fixed_targets(symbol, sessions, observations, actions, settings),
            list(signals(sessions, bars, actions, config)),
        )
        market = bars, actions, list(market_flags(symbol, sessions, bars, actions))
        for fold in folds:
            fold_daily, fold_fills, fold_summary, fold_stress = evaluate_fold(
                fold, sessions, market, targets, config
            )
            daily.extend(fold_daily)
            fills.extend(fold_fills)
            summaries.extend(fold_summary)
            stress.extend(fold_stress)
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "daily.csv", DAILY_FIELDS, daily)
    write_csv(output / "fills.csv", FILL_FIELDS, fills)
    write_json(
        output / "summary.json",
        {
            "schema_version": 1,
            "data_class": config_values["data_class"],
            "runs": summaries,
            "worst_folds": list(worst_folds(summaries)),
            "limitations": [
                "Exposure-matched does not mean volatility-matched.",
                "Tax is unmodeled. Commission and slippage are scenario assumptions.",
                "Synthetic runs validate engineering. Historical runs are development diagnostics.",
                "Crowding slices and annual results are descriptive; no E09 decision is made.",
            ],
        },
    )
    write_json(
        output / "stress.json",
        {
            "schema_version": 1,
            "data_class": config_values["data_class"],
            "slices": stress,
        },
    )
    artifacts = ("daily.csv", "fills.csv", "summary.json", "stress.json")
    sha_list = args.input_dir / "SHA256SUMS"
    write_json(
        output / "manifest.json",
        {
            "schema_version": 1,
            "data_class": config_values["data_class"],
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip(),
            "worktree_clean": not subprocess.check_output(
                ["git", "status", "--porcelain"], text=True
            ).strip(),
            "command": sys.orig_argv,
            "python_version": sys.version.split()[0],
            "parameters": options | {"m3b": config_values, "effective_m2": m2_values},
            "protocol": {
                "strategies": STRATEGIES,
                "scenarios": SCENARIOS,
                "excluded_validation_tail_sessions": HORIZON,
                "stress_return_window": WINDOW,
                "stress_threshold": str(THRESHOLD),
                "tax_cost": ZERO,
                "tax_status": "unmodeled",
            },
            "input_sha256": {
                name: sha256(args.input_dir / name)
                for name in ("sessions.csv", "bars.csv", "actions.csv")
            },
            "fixture_checksums_sha256": sha256(sha_list)
            if sha_list.is_file()
            else None,
            "config_sha256": sha256(args.config),
            "m3b_config_sha256": sha256(m3b_path),
            "m2_config_sha256": sha256(m2_path),
            "lock_sha256": sha256(Path("uv.lock")),
            "artifact_sha256": {name: sha256(output / name) for name in artifacts},
            "rows": {
                "daily.csv": len(daily),
                "fills.csv": len(fills),
                "summary_runs": len(summaries),
                "stress_slices": len(stress),
            },
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input-dir", "config", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (
        ValueError,
        OSError,
        ArithmeticError,
        subprocess.CalledProcessError,
    ) as error:
        parser.exit(2, f"M4A: {error}\n")


if __name__ == "__main__":
    main()
