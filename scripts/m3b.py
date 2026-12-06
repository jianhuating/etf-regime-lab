"""Run the E06 fixed-rule and logistic-regression protocol offline."""

import argparse
import json
import subprocess
import sys
from dataclasses import asdict
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from statistics import mean

from scripts.m1a import sha256, write_csv, write_json
from scripts.m1a_inputs import day, load_bars
from scripts.m1a_ledger import signals
from scripts.m2_features import (
    Settings,
    decimal_text,
    feature_rows,
    load_panel,
    point_in_time_panel,
)
from scripts.m3a import simulation_config
from scripts.m3b_model import (
    CLASSES,
    GRADIENT_TOLERANCE,
    MAX_UPDATES,
    STEP,
    TIE_TOLERANCE,
    C,
    classify,
    fit,
)
from scripts.m3b_policy import SCENARIOS, execute, performance, scenario_config
from scripts.m3b_validation import (
    GAPS,
    HORIZON,
    blocks,
    class_counts,
    classification,
    fixed_class,
    fold_indices,
    forward_rows,
    paired_bootstrap,
    probability_diagnostics,
    select_rows,
)

MIN_FOLDS = 3
MIN_BALANCED_DELTA = Fraction(1, 50)
MAX_DRAWDOWN_INCREASE = Decimal("0.02")

CSV_FIELDS = {
    "labels.csv": "symbol signal_at feature_available_at score label confirmed_at label_available_through unknown_reason",
    "fold-evidence.csv": "symbol fold gap partition signal_at status label_available_through label",
    "predictions.csv": "symbol fold gap signal_at label_available_through score truth rule logistic p_flat p_bear p_bull frequency_flat frequency_bear frequency_bull",
    "class-metrics.csv": "symbol fold gap method class actual predicted tp precision recall",
    "policy-daily.csv": "symbol fold gap scenario strategy date open_available open_target target_after_close forced_exit shares stale_mark cash nav dividend_paid",
    "policy-fills.csv": "symbol fold gap scenario strategy date side quantity raw_price price commission slippage_cost cash_change target_at delay_sessions eligible_opens",
}
CSV_FIELDS = {name: fields.split() for name, fields in CSV_FIELDS.items()}


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)


def read_settings(path):
    values = load_json(path)
    required = {
        "schema_version",
        "data_class",
        "symbols",
        "starting_cash",
        "commission_per_fill",
        "slippage",
        "b2_sma_window",
        "min_train_per_class",
        "min_validation_per_class",
        "folds",
    }
    if (
        not isinstance(values, dict)
        or values.keys() != required
        or values["schema_version"] != 1
    ):
        raise ValueError("M3B config fields must match schema version 1")
    if values["data_class"] not in ("synthetic", "historical"):
        raise ValueError("data_class must be synthetic or historical")
    for key in ("min_train_per_class", "min_validation_per_class"):
        if type(values[key]) is not int or values[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    if not values["folds"] or not isinstance(values["folds"], list):
        raise ValueError("folds must be a nonempty list")
    folds = []
    for i, raw in enumerate(values["folds"], 1):
        if (
            not isinstance(raw, dict)
            or raw.keys() != {"id", "train_start", "validation_start", "validation_end"}
            or raw["id"] != i
        ):
            raise ValueError("folds require sequential IDs and explicit dates")
        fold = {"id": i} | {
            key: day(raw[key])
            for key in ("train_start", "validation_start", "validation_end")
        }
        if (
            fold["train_start"] >= fold["validation_start"]
            or fold["validation_start"] > fold["validation_end"]
        ):
            raise ValueError(f"fold {i}: invalid date order")
        if folds and (
            fold["train_start"] != folds[0]["train_start"]
            or fold["validation_start"] <= folds[-1]["validation_end"]
        ):
            raise ValueError(
                f"fold {i}: expected expanding training and non-overlapping validation"
            )
        folds.append(fold)
    return values, folds


def evaluate_fold(rows, sessions, fold, gap, values, outputs):
    symbol = rows[0]["symbol"]
    identity = {"symbol": symbol, "fold": fold["id"], "gap": gap}
    bounds = fold_indices(sessions, fold)
    selected, evidence = select_rows(rows, sessions, bounds, gap)
    outputs["fold-evidence.csv"].extend(identity | row for row in evidence)
    train, validation = (selected[name] for name in ("train", "validation"))
    train_labels = [rows[i]["label"] for i in train]
    truth = [rows[i]["label"] for i in validation]
    counts, valid_counts = class_counts(train_labels), class_counts(truth)
    model = None
    if min(counts.values()) >= values["min_train_per_class"]:
        model = fit([rows[i]["score"] for i in train], train_labels)
    reason = None
    if model is None:
        reason = "insufficient_training_classes"
    elif model.status != "converged":
        reason = model.status
    elif min(valid_counts.values()) < values["min_validation_per_class"]:
        reason = "insufficient_validation_classes"
    rule = [fixed_class(rows[i]["score"], inclusive=True) for i in validation]
    probabilities = (
        [model.probabilities(rows[i]["score"]) for i in validation]
        if model is not None and model.status == "converged"
        else []
    )
    predicted = [classify(probability) for probability in probabilities]
    frequency = tuple(counts[key] / len(train) if train else None for key in CLASSES)
    for j, i in enumerate(validation):
        row = rows[i]
        vector = probabilities[j] if probabilities else (None, None, None)
        outputs["predictions.csv"].append(
            identity
            | {
                "signal_at": row["signal_at"],
                "label_available_through": row["label_available_through"],
                "score": decimal_text(row["score"]),
                "truth": row["label"],
                "rule": rule[j],
                "logistic": predicted[j] if probabilities else None,
                "p_flat": vector[0],
                "p_bear": vector[1],
                "p_bull": vector[2],
                "frequency_flat": frequency[0],
                "frequency_bear": frequency[1],
                "frequency_bull": frequency[2],
            }
        )

    balances = {"rule": None, "logistic": None}
    for method, predictions in (("rule", rule), ("logistic", predicted)):
        if predictions:
            balances[method], metrics = classification(truth, predictions)
            outputs["class-metrics.csv"].extend(
                identity | {"method": method, "class": key} | stats
                for key, stats in metrics.items()
            )
    diagnostics = {}
    if probabilities:
        for method, vectors in (
            ("logistic", probabilities),
            ("training_frequency", [frequency] * len(truth)),
        ):
            brier, bins = probability_diagnostics(truth, vectors)
            diagnostics[method] = {"multiclass_brier": brier, "reliability": bins}
    validation_dates = bounds[2] - bounds[1]
    fold_report = identity | {
        "configured_train_start": fold["train_start"],
        "configured_validation_start": fold["validation_start"],
        "configured_validation_end": fold["validation_end"],
        "purge_before": sessions[bounds[1] - gap]
        if 0 <= bounds[1] - gap < len(sessions)
        else None,
        "train_count": len(train),
        "validation_count": len(validation),
        "train_classes": counts,
        "validation_classes": valid_counts,
        "train_nonoverlapping_blocks": blocks(train),
        "validation_nonoverlapping_blocks": blocks(validation),
        "validation_sessions": validation_dates,
        "coverage": len(validation) / validation_dates if validation_dates else None,
        "eligible": reason is None,
        "reason": reason,
        "fit": asdict(model) if model is not None else None,
        "training_frequency": dict(zip(CLASSES, frequency, strict=True)),
        "balanced_accuracy": {
            key: float(value) if value is not None else None
            for key, value in balances.items()
        },
        "balanced_accuracy_exact": {
            key: str(value) if value is not None else None
            for key, value in balances.items()
        },
        "probability_diagnostics": diagnostics,
    }
    pairs = list(zip(truth, rule, predicted, strict=True)) if reason is None else []
    return fold_report, model, bounds, pairs


def policies(
    sessions, bars, actions, config, rows, sma, bounds, model, identity, outputs
):
    _, start, validation_end = bounds
    end = validation_end - HORIZON
    if start >= end:
        return []
    dates = sessions[start:end]
    strategies = {
        "B0": [False] * len(dates),
        "B1": [True] * len(dates),
        "B2": sma[start:end],
    }
    scores = [row["score"] for row in rows[start:end]]
    strategies["rule"] = [
        fixed_class(score, inclusive=True) == "BULL" if score is not None else None
        for score in scores
    ]
    if model is not None and model.status == "converged":
        strategies["logistic"] = [
            classify(model.probabilities(score)) == "BULL"
            if score is not None
            else None
            for score in scores
        ]
    results = []
    for scenario in SCENARIOS:
        costs, delay = scenario_config(config, scenario)
        for strategy, targets in strategies.items():
            daily, fills = execute(
                dates, targets, bars, actions, costs, strategy, delay
            )
            metadata = identity | {"scenario": scenario, "strategy": strategy}
            outputs["policy-daily.csv"].extend(metadata | row for row in daily)
            outputs["policy-fills.csv"].extend(metadata | row for row in fills)
            results.append(
                metadata
                | {"eligible_open_delay": delay}
                | performance(daily, fills, costs.starting_cash)
            )
    return results


def decision_for(data_class, fold_reports, bootstrap, economics):
    qualified = [row for row in fold_reports if row["eligible"]]
    improvements = [
        Fraction(row["balanced_accuracy_exact"]["logistic"])
        - Fraction(row["balanced_accuracy_exact"]["rule"])
        for row in qualified
    ]
    average = mean(improvements) if improvements else None
    improved = sum(delta > 0 for delta in improvements)
    indexed = {
        (row["fold"], row["scenario"], row["strategy"]): row for row in economics
    }
    costs = {}
    for scenario in SCENARIOS:
        net, max_dd = [], []
        for row in qualified:
            model = indexed[row["fold"], scenario, "logistic"]
            rule = indexed[row["fold"], scenario, "rule"]
            net.append(model["net_return"] - rule["net_return"])
            max_dd.append(model["max_drawdown"] - rule["max_drawdown"])
        costs[scenario] = {
            "mean_net_return_delta": mean(net) if net else None,
            "worst_fold_drawdown_increase": max(max_dd) if max_dd else None,
        }

    insufficient, failed = [], []
    if len(qualified) < MIN_FOLDS:
        insufficient.append("fewer_than_three_qualified_folds")
    if bootstrap["reason"]:
        insufficient.append(bootstrap["reason"])
    if data_class == "synthetic":
        insufficient.append("synthetic_engineering_only")
    if average is not None and average < MIN_BALANCED_DELTA:
        failed.append("mean_balanced_accuracy_gain_below_2pp")
    if improved < MIN_FOLDS:
        failed.append("fewer_than_three_improved_folds")
    if bootstrap["lower_95"] is not None and bootstrap["lower_95"] <= 0:
        failed.append("bootstrap_lower_bound_not_positive")
    base = costs["base"]
    if base["mean_net_return_delta"] is not None:
        if base["mean_net_return_delta"] <= 0:
            failed.append("base_cost_net_return_gain_not_positive")
        if base["worst_fold_drawdown_increase"] > MAX_DRAWDOWN_INCREASE:
            failed.append("base_cost_drawdown_increase_above_2pp")
        if base["mean_net_return_delta"] > 0:
            for scenario in ("double", "extra_delay"):
                if costs[scenario]["mean_net_return_delta"] <= 0:
                    failed.append(f"{scenario}_net_gain_reversal")
    return {
        "decision": "inconclusive"
        if insufficient
        else "retain_rule"
        if failed
        else "upgrade",
        "insufficient_reasons": insufficient,
        "failed_gates": failed,
        "qualified_folds": len(qualified),
        "improved_folds": improved,
        "mean_balanced_accuracy_delta": float(average) if average is not None else None,
        "cost_sensitivity": costs,
        "bootstrap": bootstrap,
    }


def run(args):
    root = (Path.cwd() / ".output").resolve()
    output = args.output.resolve()
    if output == root or not output.is_relative_to(root):
        raise ValueError("output must be a run subdirectory within .output")
    if any(
        path.resolve().is_relative_to(output)
        for path in (args.input_dir, args.config, args.m2_config)
    ):
        raise ValueError("inputs must be separate from outputs")
    values, folds = read_settings(args.config)
    m2_values = load_json(args.m2_config) | {"symbols": values["symbols"]}
    settings = Settings.parse(m2_values)
    if settings.displacement_window != 5 or settings.regime_window != 20:
        raise ValueError(
            "E06 requires M2 five-session displacement and 20-session return"
        )
    sessions, observations, actions = load_panel(args.input_dir, settings)
    bars = load_bars(args.input_dir / "bars.csv", set(sessions))
    outputs = {name: [] for name in CSV_FIELDS}
    all_folds, economics, decisions = [], [], []
    label_distributions = {}
    for symbol in settings.symbols:
        config = simulation_config(values, symbol)
        if config.slippage * 2 >= 1:
            raise ValueError("double-cost slippage must be below 100%")
        panel = list(point_in_time_panel(symbol, sessions, observations, actions))
        features = list(feature_rows(symbol, sessions, panel, settings))
        rows = list(forward_rows(features))
        labels = [row["label"] for row in rows]
        label_distributions[symbol] = class_counts(labels) | {
            "unknown": labels.count(None)
        }
        outputs["labels.csv"].extend(
            row | {"score": decimal_text(row["score"])} for row in rows
        )
        sma = list(signals(sessions, bars, actions, config))
        for gap in GAPS:
            by_gap, economic_gap, pairs = [], [], []
            for fold in folds:
                summary, model, bounds, scored = evaluate_fold(
                    rows, sessions, fold, gap, values, outputs
                )
                by_gap.append(summary)
                if scored:
                    pairs.append(scored)
                identity = {"symbol": symbol, "gap": gap, "fold": fold["id"]}
                economic_gap.extend(
                    policies(
                        sessions,
                        bars,
                        actions,
                        config,
                        rows,
                        sma,
                        bounds,
                        model,
                        identity,
                        outputs,
                    )
                )
            decision = decision_for(
                values["data_class"], by_gap, paired_bootstrap(pairs), economic_gap
            )
            decisions.append({"symbol": symbol, "gap": gap} | decision)
            all_folds.extend(by_gap)
            economics.extend(economic_gap)

    output.mkdir(parents=True, exist_ok=True)
    for name, records in outputs.items():
        write_csv(output / name, CSV_FIELDS[name], records)
    write_json(output / "folds.json", all_folds)
    write_json(output / "economics.json", economics)
    write_json(
        output / "decision.json",
        {
            "data_class": values["data_class"],
            "primary_gap": 0,
            "decision_by_symbol_and_gap": decisions,
        },
    )
    artifact_names = [*outputs, "folds.json", "economics.json", "decision.json"]
    fixture_checklist = args.input_dir / "SHA256SUMS"
    write_json(
        output / "manifest.json",
        {
            "schema_version": 1,
            "data_class": values["data_class"],
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip(),
            "worktree_clean": not subprocess.check_output(
                ["git", "status", "--porcelain"], text=True
            ).strip(),
            "python_version": sys.version.split()[0],
            "command": sys.orig_argv,
            "config_sha256": sha256(args.config),
            "m2_config_sha256": sha256(args.m2_config),
            "lock_sha256": sha256(Path("uv.lock")),
            "fixture_checksums_sha256": sha256(fixture_checklist)
            if fixture_checklist.is_file()
            else None,
            "input_sha256": {
                name: sha256(args.input_dir / name)
                for name in ("sessions.csv", "bars.csv", "actions.csv")
            },
            "artifact_sha256": {name: sha256(output / name) for name in artifact_names},
            "config": values,
            "label_distributions": label_distributions,
            "effective_m2_config": m2_values,
            "protocol": {
                "classes": CLASSES,
                "C": C,
                "step": STEP,
                "max_updates": MAX_UPDATES,
                "gradient_tolerance": GRADIENT_TOLERANCE,
                "tie_tolerance": TIE_TOLERANCE,
                "label_horizon_sessions": HORIZON,
                "purge_gaps": GAPS,
                "min_folds": MIN_FOLDS,
                "min_balanced_accuracy_gain": float(MIN_BALANCED_DELTA),
                "max_drawdown_increase": MAX_DRAWDOWN_INCREASE,
                "scenarios": SCENARIOS,
            },
            "rows": {name: len(records) for name, records in outputs.items()}
            | {
                "folds.json": len(all_folds),
                "economics.json": len(economics),
                "decision.json": len(decisions),
            },
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input-dir", "config", "m2-config", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (
        ValueError,
        OSError,
        ArithmeticError,
        subprocess.CalledProcessError,
    ) as error:
        parser.exit(2, f"M3B: {error}\n")


if __name__ == "__main__":
    main()
