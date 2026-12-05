"""Emit deterministic M1A synthetic run artifacts."""

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile

from scripts.m1a_inputs import Config, load_inputs
from scripts.m1a_ledger import reconcile, simulate


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def atomic_text(path):
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False
    ) as stream:
        temp = Path(stream.name)
        try:
            yield stream
            stream.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def write_csv(path, fields, records):
    with atomic_text(path) as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def write_json(path, payload):
    with atomic_text(path) as stream:
        json.dump(payload, stream, indent=2, default=str)
        stream.write("\n")


def write_ledger_csv(output_dir, daily, fills):
    write_csv(output_dir / "daily-nav.csv", daily[0].keys(), daily)
    write_csv(
        output_dir / "fills.csv",
        (
            "strategy",
            "date",
            "symbol",
            "side",
            "quantity",
            "raw_price",
            "price",
            "commission",
            "slippage_cost",
            "cash_change",
        ),
        fills,
    )


def run(config_path, input_dir, output_dir):
    output_root = (Path.cwd() / ".output").resolve()
    if not output_dir.resolve().is_relative_to(output_root):
        raise ValueError("output must be inside this clone's .output directory")

    config = Config.parse(json.loads(config_path.read_text(encoding="utf-8")))
    sessions, bars, actions = load_inputs(input_dir, config)
    daily, fills = simulate(sessions, bars, actions, config)
    reconcile(sessions, bars, actions, config, daily, fills)
    input_names = ["sessions.csv", config.bars]
    if config.actions:
        input_names.append(config.actions)
    manifest = {
        "schema_version": 1,
        "data_class": "synthetic",
        "cost_case": "modeled_costs"
        if config.commission_per_fill or config.slippage
        else "zero_cost_synthetic",
        "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "ledger_reconciliation": "passed",
        "worktree_clean": not subprocess.check_output(
            ["git", "status", "--porcelain"], text=True
        ).strip(),
        "python_version": sys.version.split()[0],
        "lock_sha256": sha256(Path("uv.lock")),
        "config_path": str(config_path),
        "config_sha256": sha256(config_path),
        "input_directory": str(input_dir),
        "input_sha256": {name: sha256(input_dir / name) for name in input_names},
        "config": asdict(config),
        "assumptions": {
            "currency": "TWD",
            "cash_yield": 0,
            "whole_shares": True,
            "slippage_convention": "fraction of raw open, adverse on each side",
            "dividend_cash_convention": "available before the payment-date open",
            "fee_convention": "flat TWD per executed fill",
            "baseline_mapping": {
                "B0": "cash",
                "B1": config.comparison_symbol,
                "B2": config.traded_symbol,
            },
        },
        "first_session": sessions[0],
        "last_session": sessions[-1],
        "command": sys.orig_argv,
    }
    coverage = {}
    for symbol in sorted(
        {config.signal_symbol, config.traded_symbol, config.comparison_symbol}
    ):
        coverage[symbol] = {
            "bars_in_window": sum((symbol, session) in bars for session in sessions),
            "missing_bar_dates": [
                session for session in sessions if (symbol, session) not in bars
            ],
            "unavailable_open_dates": [
                session
                for session in sessions
                if (symbol, session) in bars
                and not bars[symbol, session].open_available
            ],
        }
    quality = {
        "data_class": "synthetic",
        "validation": "passed",
        "sessions_in_window": len(sessions),
        "validated_bar_count": len(bars),
        "validated_action_count": len(actions),
        "coverage": coverage,
        "stale_mark_count": sum(row["stale_mark"] for row in daily),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    write_ledger_csv(output_dir, daily, fills)
    write_json(output_dir / "data-quality.json", quality)
    manifest["artifact_sha256"] = {
        name: sha256(output_dir / name)
        for name in ("daily-nav.csv", "fills.csv", "data-quality.json")
    }
    write_json(output_dir / "manifest.json", manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        run(args.config, args.input_dir, args.output)
    except (
        ValueError,
        OSError,
        ArithmeticError,
        subprocess.CalledProcessError,
    ) as error:
        parser.exit(2, f"M1A: {error}\n")


if __name__ == "__main__":
    main()
