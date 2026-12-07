"""E07 fixed and inverse product mappings with a training-only risk control."""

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
from scripts.m3b_policy import scenario_config
from scripts.m3b_validation import HORIZON, fixed_class, fold_indices
from scripts.m4a import reference_configs
from scripts.m4b_actions import from_long, inverse_actions
from scripts.m4b_ledger import CASH, SELL_TAX, ZERO, execute
from scripts.m4b_reconcile import reconcile

SCENARIOS = {
    "tax_only": "zero",
    "base": "base",
    "double": "double",
    "extra_delay": "extra_delay",
}
STRATEGIES = (
    "B0",
    "B1",
    "B2",
    "fixed",
    "inverse_mapping",
    "exposure_matched",
    "risk_matched",
)
PRIMARY = "symbol fold scenario strategy date"
DAILY = (
    PRIMARY
    + " open_target target_after_close long_shares inverse_shares long_mark inverse_mark"
    " long_open_available inverse_open_available long_stale inverse_stale long_split_change inverse_split_change"
    " dividend_entitlement dividend_before_open dividend_at_close dividend_paid fractional_accrued"
    " fractional_paid fractional_receivable risk_market_value cash nav"
).split()
FILLS = (
    PRIMARY
    + " sequence symbol_traded side quantity raw_price price commission slippage_cost sell_tax"
    " cash_change target_at delay_sessions eligible_opens"
).split()
FOLDS = [
    "symbol",
    "fold",
    "scenario",
    "training_start",
    "training_end",
    "training_sessions",
    "validation_start",
    "validation_end",
    "validation_sessions",
    "training_exposure",
    "exposure_reason",
    "training_mapping_volatility",
    "training_b1_volatility",
    "risk_weight",
    "risk_reason",
    "exposure_budget",
    "risk_budget",
]


def input_paths(args, values):
    paths = {}
    for key in ("inverse_bars", "inverse_actions"):
        name = values[key]
        if key == "inverse_actions" and name is None:
            continue
        path = Path(name)
        if path.is_absolute() or not (args.input_dir / path).resolve().is_relative_to(
            args.input_dir.resolve()
        ):
            raise ValueError(f"{key} must be relative to the input directory")
        paths[key] = args.input_dir / path
    return paths


def targets_for(symbol, sessions, observations, actions, settings, pair):
    panel = point_in_time_panel(symbol, sessions, observations, actions)
    states = [
        fixed_class(row["displacement"], inclusive=True)
        if row["displacement"] is not None
        else None
        for row in feature_rows(symbol, sessions, panel, settings)
    ]
    fixed = {"BULL": pair[0], "BEAR": CASH, "FLAT": CASH}
    mapped = fixed | {"BEAR": pair[1]}
    return {
        "fixed": [fixed.get(state) for state in states],
        "inverse_mapping": [mapped.get(state) for state in states],
        "score_known": [state is not None for state in states],
    }


def nav_volatility(daily, cash):
    if len(daily) < 2:
        return None
    returns = []
    for row in daily:
        if cash <= 0:
            return None
        returns.append(row["nav"] / cash - 1)
        cash = row["nav"]
    average = mean(returns)
    return mean((value - average) ** 2 for value in returns).sqrt()


def risk_weight(mapping_vol, b1_vol):
    if b1_vol is None or b1_vol == 0:
        return None, "zero_or_missing_b1_volatility"
    if mapping_vol is None:
        return None, "missing_mapping_volatility"
    return min(1, max(ZERO, mapping_vol / b1_vol)), None


def replay(
    dates, targets, market, config, delay, strategy, *, passive=False, budget=None
):
    bars, actions, pair = market
    daily, fills = execute(
        dates,
        targets,
        bars,
        actions,
        config,
        delay,
        pair,
        strategy,
        passive=passive,
        buy_budget=budget,
    )
    reconcile(daily, fills, bars, actions, config, pair, buy_budget=budget)
    return daily, fills


def exposure(daily):
    return mean(
        row["risk_market_value"] / row["nav"] if row["nav"] else ZERO for row in daily
    )


def training(dates, targets, market, config, delay):
    result = dict.fromkeys(
        (
            "training_exposure",
            "training_mapping_volatility",
            "training_b1_volatility",
            "risk_weight",
        )
    )
    if not dates:
        return result | {
            "exposure_reason": "no_training_sessions",
            "risk_reason": "no_training_sessions",
        }
    bars, _, pair = market
    fixed, _ = replay(dates, targets["fixed"], market, config, delay, "fixed")
    mapped, _ = replay(
        dates, targets["inverse_mapping"], market, config, delay, "inverse_mapping"
    )
    b1, _ = replay(
        dates, [pair[0]] * len(dates), market, config, delay, "B1", passive=True
    )
    reason = None
    if not any(targets["score_known"]):
        reason = "no_valid_training_signals"
    elif not any(
        (pair[0], d) in bars and bars[pair[0], d].open_available for d in dates
    ):
        reason = "no_tradable_training_open"
    vol_map = (
        nav_volatility(mapped, config.starting_cash)
        if any(targets["score_known"])
        else None
    )
    vol_b1 = nav_volatility(b1, config.starting_cash)
    weight, risk_reason = risk_weight(vol_map, vol_b1)
    return {
        "training_exposure": exposure(fixed) if reason is None else None,
        "exposure_reason": reason,
        "training_mapping_volatility": vol_map,
        "training_b1_volatility": vol_b1,
        "risk_weight": weight,
        "risk_reason": risk_reason,
    }


def statistics(daily, fills, config):
    nav = [row["nav"] for row in daily]
    peak, drawdown = config.starting_cash, ZERO
    for value in nav:
        peak = max(value, peak)
        drawdown = max(drawdown, 1 - value / peak)
    gross = sum((row["quantity"] * row["price"] for row in fills), ZERO)
    avg_nav = mean(nav)
    return {
        "net_return": nav[-1] / config.starting_cash - 1,
        "max_drawdown": drawdown,
        "volatility": nav_volatility(daily, config.starting_cash),
        "final_nav": nav[-1],
        "mean_exposure": exposure(daily),
        "exposed_sessions": sum(
            row["long_shares"] > 0 or row["inverse_shares"] > 0 for row in daily
        ),
        "turnover": gross / avg_nav if avg_nav else None,
        "fills": len(fills),
        "commission": sum((row["commission"] for row in fills), ZERO),
        "slippage_cost": sum((row["slippage_cost"] for row in fills), ZERO),
        "sell_tax": sum((row["sell_tax"] for row in fills), ZERO),
        "dividend_paid": sum((row["dividend_paid"] for row in daily), ZERO),
        "fractional_paid": sum((row["fractional_paid"] for row in daily), ZERO),
        "fractional_receivable_end": daily[-1]["fractional_receivable"],
    }


def fold_results(fold, sessions, market, targets, config):
    _, _, pair = market
    train, start, end = fold_indices(sessions, fold)
    end = max(start, end - HORIZON)
    train_dates, dates = sessions[train:start], sessions[start:end]
    pre = {key: values[train:start] for key, values in targets.items()}
    passive = {"B1", "exposure_matched", "risk_matched"}
    output_targets = {
        "B0": [None] * len(dates),
        **{key: [pair[0]] * len(dates) for key in passive},
        **{key: targets[key][start:end] for key in ("fixed", "inverse_mapping", "B2")},
    }
    for scenario, costs in SCENARIOS.items():
        env, delay = scenario_config(config, costs)
        trained = training(train_dates, pre, market, env, delay)
        weights = {
            "exposure_matched": trained["training_exposure"],
            "risk_matched": trained["risk_weight"],
        }
        budgets = {
            key: env.starting_cash * w if w is not None else None
            for key, w in weights.items()
        }
        identifier = {"symbol": pair[0], "fold": fold["id"], "scenario": scenario}
        evidence = (
            identifier
            | trained
            | {
                "training_start": train_dates[0] if train_dates else None,
                "training_end": train_dates[-1] if train_dates else None,
                "training_sessions": len(train_dates),
                "validation_start": dates[0] if dates else None,
                "validation_end": dates[-1] if dates else None,
                "validation_sessions": len(dates),
                "exposure_budget": budgets["exposure_matched"],
                "risk_budget": budgets["risk_matched"],
            }
        )
        stats, daily_export, fill_export = {}, [], []
        for strategy in STRATEGIES:
            key = identifier | {"strategy": strategy}
            reason = "no_effective_validation_sessions" if not dates else None
            if not reason and strategy in weights and weights[strategy] is None:
                reason = trained[
                    "risk_reason" if strategy == "risk_matched" else "exposure_reason"
                ]
            stats[strategy] = key | {
                "reason": reason,
                "fold_sessions": len(dates),
                "buy_budget": budgets.get(strategy),
                "net_return": None,
                "volatility": None,
                "mean_exposure": None,
                "max_drawdown": None,
            }
            if reason is not None:
                continue
            daily, fills = replay(
                dates,
                output_targets[strategy],
                market,
                env,
                delay,
                strategy,
                passive=strategy in passive,
                budget=budgets.get(strategy),
            )
            if strategy in weights and (
                len(fills) > 1 or (fills and fills[0]["side"] != "buy")
            ):
                raise ValueError("frozen comparison budget requires at most one buy")
            daily_export.extend(key | row for row in daily)
            fill_export.extend(key | row for row in fills)
            stats[strategy].update(statistics(daily, fills, env))
        reference = stats["risk_matched"]
        for row in stats.values():
            for measure in (
                "volatility",
                "mean_exposure",
                "max_drawdown",
                "net_return",
            ):
                left, right = row[measure], reference[measure]
                row[f"{measure}_vs_risk_matched"] = (
                    left - right if left is not None and right is not None else None
                )
        yield daily_export, fill_export, list(stats.values()), evidence


def run(args):
    output = args.output.resolve()
    root = (Path.cwd() / ".output").resolve()
    if output == root or not output.is_relative_to(root):
        raise ValueError("output must be a subdirectory within .output")
    if any(
        path.resolve().is_relative_to(output) for path in (args.config, args.input_dir)
    ):
        raise ValueError("inputs must be separate from outputs")
    values = load_json(args.config)
    required = {
        "schema_version",
        "m4a_config",
        "long_symbol",
        "inverse_symbol",
        "inverse_bars",
        "inverse_actions",
    }
    if (
        not isinstance(values, dict)
        or values.keys() != required
        or type(values["schema_version"]) is not int
        or values["schema_version"] != 1
    ):
        raise ValueError("M4B settings must use schema version 1")
    pair = (values["long_symbol"], values["inverse_symbol"])
    if (
        not all(isinstance(symbol, str) and symbol.strip() for symbol in pair)
        or pair[0] == pair[1]
    ):
        raise ValueError("two distinct instrument symbols are required")
    m4a_path = Path(values["m4a_config"])
    if m4a_path.is_absolute() or not m4a_path.resolve().is_relative_to(
        (Path.cwd() / "config").resolve()
    ):
        raise ValueError("M4A settings must be a relative file in config/")
    m4a_values, (m3b_path, m2_path) = reference_configs(m4a_path)
    execution, folds = read_settings(m3b_path)
    m2_values = load_json(m2_path) | {"symbols": [pair[0]]}
    settings = Settings.parse(m2_values)
    if settings.displacement_window != 5 or execution["b2_sma_window"] != 5:
        raise ValueError("E07 requires five-session displacement and B2 SMA(5)")
    sessions, observations, actions = load_panel(args.input_dir, settings)
    paths = input_paths(args, values)
    calendar = set(sessions)
    long_bars = {
        key: bar
        for key, bar in load_bars(args.input_dir / "bars.csv", calendar).items()
        if key[0] == pair[0]
    }
    short_bars = {
        key: bar
        for key, bar in load_bars(paths["inverse_bars"], calendar).items()
        if key[0] == pair[1]
    }
    if not short_bars:
        raise ValueError("no independently supplied inverse bars for configured symbol")
    bars = long_bars | short_bars
    action_set = from_long(actions) | inverse_actions(
        paths.get("inverse_actions"), pair[1], sessions
    )
    config = simulation_config(execution, pair[0])
    if config.slippage * 2 >= 1:
        raise ValueError("doubled adverse slippage must be below 100%")
    targets = targets_for(pair[0], sessions, observations, actions, settings, pair)
    targets["B2"] = [
        pair[0] if value else CASH if value is not None else None
        for value in signals(sessions, bars, actions, config)
    ]
    daily, fills, summaries, evidence = [], [], [], []
    for fold in folds:
        for day_rows, fill_rows, report, proof in fold_results(
            fold, sessions, (bars, action_set, pair), targets, config
        ):
            daily.extend(day_rows)
            fills.extend(fill_rows)
            summaries.extend(report)
            evidence.append(proof)
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "daily.csv", DAILY, daily)
    write_csv(output / "fills.csv", FILLS, fills)
    write_csv(output / "fold-evidence.csv", FOLDS, evidence)
    write_json(
        output / "summary.json",
        {
            "schema_version": 1,
            "data_class": execution["data_class"],
            "long_symbol": pair[0],
            "inverse_symbol": pair[1],
            "runs": summaries,
            "limitations": [
                "Open is a daily executable-price proxy. Net same-day sale credit is simulated.",
                "Only unlevered long, independently supplied inverse-product units, or cash.",
                "Fixed weights are training estimates; residual validation volatility can differ.",
                "All results are engineering or development diagnostics; E09 is not evaluated.",
            ],
        },
    )
    artifacts = ("daily.csv", "fills.csv", "fold-evidence.csv", "summary.json")
    inputs = {
        name: args.input_dir / name
        for name in ("sessions.csv", "bars.csv", "actions.csv")
    } | paths
    fixture_list = args.input_dir / "SHA256SUMS"
    write_json(
        output / "manifest.json",
        {
            "schema_version": 1,
            "data_class": execution["data_class"],
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip(),
            "worktree_clean": not subprocess.check_output(
                ["git", "status", "--porcelain"], text=True
            ).strip(),
            "command": sys.orig_argv,
            "python_version": sys.version.split()[0],
            "parameters": {
                "m4b": values,
                "m4a": m4a_values,
                "m3b": execution,
                "m2_effective": m2_values,
            },
            "sell_tax_rate": SELL_TAX,
            "scenarios": SCENARIOS,
            "input_paths": {key: str(path) for key, path in inputs.items()},
            "input_sha256": {key: sha256(path) for key, path in inputs.items()},
            "fixture_checksums_sha256": sha256(fixture_list)
            if fixture_list.is_file()
            else None,
            "config_sha256": {
                "m4b": sha256(args.config),
                "m4a": sha256(m4a_path),
                "m3b": sha256(m3b_path),
                "m2": sha256(m2_path),
            },
            "lock_sha256": sha256(Path("uv.lock")),
            "artifact_sha256": {name: sha256(output / name) for name in artifacts},
            "rows": {
                "daily.csv": len(daily),
                "fills.csv": len(fills),
                "fold-evidence.csv": len(evidence),
                "summary_runs": len(summaries),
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
        TypeError,
        OSError,
        ArithmeticError,
        subprocess.CalledProcessError,
    ) as error:
        parser.exit(2, f"M4B: {error}\n")


if __name__ == "__main__":
    main()
