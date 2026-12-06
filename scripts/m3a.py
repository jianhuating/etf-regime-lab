"""Run M3A state policies and expanding validation diagnostics offline."""

import argparse
import json
import subprocess
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from scripts.m1a import sha256, write_csv, write_json
from scripts.m1a_inputs import Config, load_bars, number
from scripts.m1a_ledger import reconcile, simulate
from scripts.m2_features import Settings, feature_rows, load_panel, point_in_time_panel
from scripts.m2_labels import regime_labels, window_labels
from scripts.m3a_folds import expanding_folds
from scripts.m3a_oracle import verify_oracle
from scripts.m3a_rules import (
    RULES,
    execute_policy,
    report,
    state_transitions,
    transition_delays,
)

FIELDS = {
    "states.csv": "symbol strategy date score state unknown_reason open_available open_target target_after_close exit_pending deferred_open shares exposed market_value stale_mark cash nav dividend_paid",
    "fills.csv": "strategy date symbol side quantity raw_price price commission slippage_cost cash_change target_at delay_sessions",
    "baselines.csv": "strategy date symbol close_signal target_after_close open_available mark stale_mark shares split_share_change dividend_entitlement dividend_paid cash nav evaluated_symbol",
    "baseline-fills.csv": "strategy date symbol side quantity raw_price price commission slippage_cost cash_change",
    "comparisons.csv": "symbol strategy sessions first_close_nav final_nav exposed_sessions exposure_fraction fills gross_traded_value turnover_over_mean_nav commission slippage_cost unknown_sessions deferred_open_sessions transitions whipsaws mean_execution_delay_sessions max_execution_delay_sessions",
    "transitions.csv": "symbol strategy date session_index previous state whipsaw return_date whipsaw_elapsed_sessions",
    "transition-delays.csv": "symbol strategy destination reference_date rule_date signed_delay_sessions",
    "folds.csv": "fold train_start train_end validation_start validation_end eligible_labels rejected_labels",
    "fold-evidence.csv": "fold symbol type date validation_start training_status label_status direction label_available_through",
}
FIELDS = {name: fields.split() for name, fields in FIELDS.items()}


def config_values(path):
    values = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    required = {
        "schema_version",
        "entry_threshold",
        "exit_threshold",
        "whipsaw_sessions",
        "starting_cash",
        "commission_per_fill",
        "slippage",
        "b2_sma_window",
        "initial_train_sessions",
        "validation_sessions",
    }
    if not isinstance(values, dict) or values.keys() != required:
        raise ValueError("M3A config fields do not match schema version 1")
    for key in (
        "schema_version",
        "whipsaw_sessions",
        "b2_sma_window",
        "initial_train_sessions",
        "validation_sessions",
    ):
        if type(values[key]) is not int or values[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    if values["schema_version"] != 1:
        raise ValueError("unsupported M3A schema version")
    entry = Fraction(number(values["entry_threshold"], "entry_threshold"))
    exit_threshold = Fraction(number(values["exit_threshold"], "exit_threshold"))
    if not 0 < exit_threshold < entry:
        raise ValueError("require 0 < exit_threshold < entry_threshold")
    return values, entry, exit_threshold


def simulation_config(values, symbol):
    return Config.parse(
        {
            "currency": "TWD",
            "signal_symbol": symbol,
            "traded_symbol": symbol,
            "comparison_symbol": symbol,
            "starting_cash": values["starting_cash"],
            "commission_per_fill": values["commission_per_fill"],
            "slippage": values["slippage"],
            "sma_window": values["b2_sma_window"],
        }
    )


def scores_for(features):
    for row in features:
        value = row["displacement"]
        reason = None
        if value is None:
            reason = "warmup" if row["bar_present"] else "missing_bar"
        yield value, reason


def run(args):
    root = (Path.cwd() / ".output").resolve()
    output = args.output.resolve()
    if output == root or not output.is_relative_to(root):
        raise ValueError("output must be a run subdirectory within .output")
    if any(
        path.resolve().is_relative_to(output)
        for path in (args.input_dir, args.config, args.m2_config, args.oracle)
        if path is not None
    ):
        raise ValueError("inputs must be separate from outputs")

    values, entry, exit_threshold = config_values(args.config)
    oracle_result = (
        verify_oracle(
            args.oracle, simulation_config(values, "SYN-ORACLE"), entry, exit_threshold
        )
        if args.oracle is not None
        else None
    )
    m2_values = json.loads(
        args.m2_config.read_text(encoding="utf-8"), parse_float=Decimal
    )
    settings = Settings.parse(m2_values)
    if settings.displacement_window != 5:
        raise ValueError("M3A requires the M2 five-session displacement")
    sessions, observations, actions = load_panel(args.input_dir, settings)
    bars = load_bars(args.input_dir / "bars.csv", set(sessions))
    outputs = {filename: [] for filename in FIELDS}
    labels = []
    for symbol in settings.symbols:
        panel = list(point_in_time_panel(symbol, sessions, observations, actions))
        features = list(feature_rows(symbol, sessions, panel, settings))
        scores = list(scores_for(features))
        labels.extend(regime_labels(symbol, sessions, features, settings))
        labels.extend(window_labels(symbol, sessions, panel, settings))
        config = simulation_config(values, symbol)
        baselines, baseline_fills = simulate(
            sessions, bars, actions, config, dividends_before_open=False
        )
        reconcile(
            sessions,
            bars,
            actions,
            config,
            baselines,
            baseline_fills,
            dividends_before_open=False,
        )
        outputs["baselines.csv"].extend(
            row | {"evaluated_symbol": symbol} for row in baselines
        )
        outputs["baseline-fills.csv"].extend(baseline_fills)
        for rule in ("B0", "B1", "B2"):
            outputs["comparisons.csv"].append(
                report(
                    symbol,
                    rule,
                    [row for row in baselines if row["strategy"] == rule],
                    [fill for fill in baseline_fills if fill["strategy"] == rule],
                )
            )

        by_policy = {}
        for rule in RULES:
            daily, fills = execute_policy(
                rule, sessions, scores, bars, actions, config, entry, exit_threshold
            )
            transitions = state_transitions(daily, values["whipsaw_sessions"])
            by_policy[rule] = transitions
            outputs["states.csv"].extend(daily)
            outputs["fills.csv"].extend(fills)
            outputs["transitions.csv"].extend(transitions)
            outputs["comparisons.csv"].append(
                report(symbol, rule, daily, fills, transitions)
            )
        outputs["transition-delays.csv"].extend(
            transition_delays(symbol, by_policy, sessions, values["whipsaw_sessions"])
        )
    folds, evidence = expanding_folds(
        sessions,
        labels,
        values["initial_train_sessions"],
        values["validation_sessions"],
    )
    outputs["folds.csv"] = folds
    outputs["fold-evidence.csv"] = evidence

    output.mkdir(parents=True, exist_ok=True)
    for name, records in outputs.items():
        write_csv(output / name, FIELDS[name], records)
    files = ("sessions.csv", "bars.csv", "actions.csv")
    input_hashes = {name: sha256(args.input_dir / name) for name in files}
    artifact_hashes = {name: sha256(output / name) for name in outputs}
    if oracle_result is not None:
        write_json(output / "oracle-check.json", oracle_result)
        artifact_hashes["oracle-check.json"] = sha256(output / "oracle-check.json")
        input_hashes["m3a_oracle.json"] = sha256(args.oracle)
    write_json(
        output / "manifest.json",
        {
            "schema_version": 1,
            "data_class": "synthetic",
            "model_fitted": False,
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip(),
            "worktree_clean": not subprocess.check_output(
                ["git", "status", "--porcelain"], text=True
            ).strip(),
            "python_version": sys.version.split()[0],
            "command": sys.orig_argv,
            "parameters": values,
            "m2_parameters": m2_values,
            "config_sha256": sha256(args.config),
            "m2_config_sha256": sha256(args.m2_config),
            "lock_sha256": sha256(Path("uv.lock")),
            "input_sha256": input_hashes,
            "fixture_checksums_sha256": sha256(args.input_dir / "SHA256SUMS"),
            "schema_sha256": sha256(Path("schemas/m3a-artifacts.json")),
            "artifact_sha256": artifact_hashes,
            "rows": {name: len(records) for name, records in outputs.items()},
            "limitations": [
                "Fixed rules, synthetic engineering validation only.",
                "Only complete validation folds are emitted; no validation labels are consumed.",
                "Pre-boundary training candidates with unknown, invalid or crossing labels are rejected.",
            ],
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input-dir", "config", "m2-config", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--oracle", type=Path)
    try:
        run(parser.parse_args())
    except (
        ValueError,
        OSError,
        ArithmeticError,
        subprocess.CalledProcessError,
    ) as error:
        parser.exit(2, f"M3A: {error}\n")


if __name__ == "__main__":
    main()
