"""Run the versioned M2 feature, label and ablation diagnostics offline."""

import argparse
import json
import subprocess
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

from scripts.m1a import sha256, write_csv, write_json
from scripts.m2_evaluation import evaluate
from scripts.m2_features import (
    Settings,
    candidate_rows,
    export_feature,
    feature_rows,
    load_panel,
    point_in_time_panel,
)
from scripts.m2_labels import regime_labels, window_labels

MATCH_FIELDS = (
    "symbol",
    "type",
    "direction",
    "experiment",
    "variant",
    "event_id",
    "candidate_id",
    "event_at",
    "confirmed_at",
    "predicted_at",
    "event_delay_sessions",
    "confirmation_delay_sessions",
)


def run(args):
    fixture, output = args.input_dir, args.output
    root = (Path.cwd() / ".output").resolve()
    if not output.resolve().is_relative_to(root) or output.resolve() == root:
        raise ValueError("output must be a run subdirectory inside .output")
    if any(
        path.resolve().is_relative_to(output.resolve())
        for path in (fixture, args.config)
    ):
        raise ValueError("inputs must be separate from outputs")
    values = json.loads(args.config.read_text(encoding="utf-8"), parse_float=Decimal)
    settings = Settings.parse(values)
    sessions, bars, actions = load_panel(fixture, settings)
    features, labels, coverage = [], [], {}
    for symbol in settings.symbols:
        panel = list(point_in_time_panel(symbol, sessions, bars, actions))
        by_symbol = list(feature_rows(symbol, sessions, panel, settings))
        features.extend(by_symbol)
        symbol_labels = regime_labels(symbol, sessions, by_symbol, settings)
        symbol_labels.extend(window_labels(symbol, sessions, panel, settings))
        labels.extend(symbol_labels)
        statuses = Counter((row["type"], row["status"]) for row in symbol_labels)
        coverage[symbol] = {
            "bars": sum(bar is not None for bar in panel),
            "missing_sessions": [
                date for date, bar in zip(sessions, panel, strict=True) if bar is None
            ],
            "split_actions": sum(
                key[0] == symbol and key[2] == "split" for key in actions
            ),
            "label_status_counts": {
                event_type: {
                    status: statuses[event_type, status]
                    for status in ("event", "negative", "unknown")
                }
                for event_type in (
                    "regime_transition",
                    "trend_reversal",
                    "local_peak_trough",
                )
            },
        }
    candidates = list(candidate_rows(features, settings))
    metrics, matches = evaluate(sessions, labels, candidates, settings)
    visible_features = [export_feature(record) for record in features]
    quality = {
        "data_class": args.data_class,
        "sessions": len(sessions),
        "symbols": coverage,
        "availability": "session_close after full OHLCV is available; exact publication time not provided",
        "limitations": [
            "A missing bar resets contiguous windows. The source has no explicit reason code.",
            "The separate label table uses future closes and is restricted to offline diagnostics.",
            "Synthetic samples validate engineering behavior and provide no evidence of trading performance.",
            "Event and prediction counts may leave precision, recall or F1 undefined.",
        ],
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, records in (
        ("features.csv", visible_features),
        ("labels.csv", labels),
        ("candidates.csv", candidates),
        ("metrics.csv", metrics),
        ("matches.csv", matches),
    ):
        write_csv(
            output / name, records[0].keys() if records else MATCH_FIELDS, records
        )
    write_json(output / "data-quality.json", quality)
    artifacts = (
        "features.csv",
        "labels.csv",
        "candidates.csv",
        "metrics.csv",
        "matches.csv",
        "data-quality.json",
    )
    input_files = ("sessions.csv", "bars.csv", "actions.csv")
    checksums = fixture / "SHA256SUMS"
    write_json(
        output / "manifest.json",
        {
            "schema_version": 1,
            "data_class": args.data_class,
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip(),
            "worktree_clean": not subprocess.check_output(
                ["git", "status", "--porcelain"], text=True
            ).strip(),
            "python_version": sys.version.split()[0],
            "command": sys.orig_argv,
            "parameters": values,
            "config_sha256": sha256(args.config),
            "lock_sha256": sha256(Path("uv.lock")),
            "input_sha256": {name: sha256(fixture / name) for name in input_files},
            "fixture_checksums_sha256": sha256(checksums)
            if checksums.is_file()
            else None,
            "artifact_sha256": {name: sha256(output / name) for name in artifacts},
            "rows": {
                "features": len(features),
                "labels": len(labels),
                "candidates": len(candidates),
                "metrics": len(metrics),
                "matches": len(matches),
            },
            "first_session": sessions[0],
            "last_session": sessions[-1],
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input-dir", "config", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument(
        "--data-class", choices=("synthetic", "historical"), required=True
    )
    try:
        run(parser.parse_args())
    except (
        ValueError,
        OSError,
        ArithmeticError,
        subprocess.CalledProcessError,
    ) as error:
        parser.exit(2, f"M2: {error}\n")


if __name__ == "__main__":
    main()
