"""Build the M5 synthetic, offline read-only research workbench."""

import argparse
import hashlib
import json
import os
import subprocess
from csv import Error as csv_error
from itertools import combinations
from pathlib import Path

from scripts.m1a import atomic_text, sha256, write_json
from scripts.m5_source import e09_replay, json_data
from scripts.m5_trace import e09_traces, oracle_replay, oracle_traces

BASELINE = "2bec8d8c7338e7ba537457460dd36189c354a7c6"
ORACLE_CHECKSUMS = "a1e865659e11255dc12e9490f1036f813ea1cd8acf4fee5225aeaf3e22d4029c"
TEMPLATE = Path("scripts/m5-workbench.html")
COMPARISON_KEYS = (
    "data_class",
    "purpose",
    "fixture_id",
    "snapshot_sha256",
    "input_sha256",
    "symbol",
    "calendar_sha256",
    "training_start",
    "training_end",
    "start",
    "end",
    "starting_cash",
    "cash_interest",
    "cost.commission_per_fill",
    "cost.slippage",
    "cost.sell_tax_rate",
    "execution.decision_phase",
    "execution.fill_phase",
    "execution.eligible_open_delay",
    "execution.open_quote",
    "execution.settlement",
)


def comparison_value(run, path):
    value = run
    for key in path.split("."):
        value = value[key]
    return value


def compare_runs(left, right):
    comparison = {"left_run_id": left["run_id"], "right_run_id": right["run_id"]}
    invalid = [
        {"run_id": run["run_id"], "error": run["integrity"]["error"]}
        for run in (left, right)
        if not run["integrity"]["valid"]
    ]
    if invalid:
        return comparison | {
            "comparable": False,
            "invalid_runs": invalid,
            "differences": [],
        }
    differences = []
    for field in COMPARISON_KEYS:
        a, b = comparison_value(left, field), comparison_value(right, field)
        if a != b:
            differences.append({"field": field, "left": a, "right": b})
    return comparison | {
        "comparable": not differences,
        "differences": differences,
        "invalid_runs": [],
    }


def calendar_details(dates):
    values = [str(d) for d in dates]
    calendar_sha = hashlib.sha256("\n".join(values).encode()).hexdigest()
    return {
        "start": values[0],
        "end": values[-1],
        "sessions": len(values),
        "calendar_sha256": calendar_sha,
    }


def execution_assumptions(delay):
    return {
        "decision_phase": "session_close",
        "fill_phase": "session_open",
        "eligible_open_delay": delay,
        "open_quote": "daily_open_proxy",
        "settlement": "simulated_same_open_net_sale_credit",
    }


def e09_records(path):
    source = e09_replay(path)
    manifest = source["manifest"]
    runs, traces = [], []
    for scenario, (daily, fills) in source["results"].items():
        weight = source["weights"][scenario]
        run = {
            "run_id": f"e09-{source['manifest_sha256'][:12]}-{scenario}",
            "experiment": "E09",
            "purpose": "engineering_diagnostic",
            "data_class": "synthetic",
            "fixture_id": "m2-v2",
            "symbol": source["symbol"],
            "scenario": scenario,
            "strategies": list(daily),
            "snapshot_sha256": manifest["fixture_checksums_sha256"],
            "input_sha256": source["input_hashes"],
            "source_manifest_sha256": source["manifest_sha256"],
            "source_artifact_sha256": manifest["artifact_sha256"],
            "strategy_version": manifest["commit"],
            "source_config_sha256": manifest["config_sha256"],
            "fixture_data_through": source["fixture_through"],
            "data_through": source["dates"][-1],
            "training_start": manifest["config"]["training_start"],
            "training_end": manifest["config"]["training_end"],
            "starting_cash": manifest["config"]["starting_cash"],
            "cash_interest": manifest["cash_interest"],
            "cost": {
                "commission_per_fill": str(weight["commission_per_fill"]),
                "slippage": str(weight["slippage"]),
                "sell_tax_rate": str(weight["sell_tax_rate"]),
            },
            "execution": execution_assumptions(weight["eligible_open_delay"]),
            "holdout": "unopened",
            "fills_are_simulated": True,
            "integrity": {
                "valid": True,
                "error": None,
                "checks": ["sha256", "schema", "ledger_replay"],
            },
        } | calendar_details(source["dates"])
        runs.append(run)
        for strategy in daily:
            traces.extend(
                e09_traces(
                    run, source, scenario, strategy, daily[strategy], fills[strategy]
                )
            )
    return runs, traces


def oracle_records():
    lab = Path(os.environ.get("ETF_LAB_ROOT", Path.cwd().parent))
    fixture = lab / "datasets/dev/m4b-v1"
    checksum_list = fixture / "SHA256SUMS"
    if sha256(checksum_list) != ORACLE_CHECKSUMS:
        raise ValueError("m4b-v1 checksum list mismatch")
    for row in checksum_list.read_text().splitlines():
        digest, name = row.split()
        if sha256(fixture / name) != digest:
            raise ValueError(f"m4b-v1 {name}: SHA-256 mismatch")
    source = oracle_replay(fixture / "oracle.json")
    dates, *_, sha = source
    config = json_data(fixture / "oracle.json")
    run = {
        "run_id": "m4b-oracle-v1",
        "experiment": "M4B",
        "purpose": "frozen_oracle_case",
        "data_class": "synthetic",
        "fixture_id": "m4b-v1",
        "symbol": "LONG/INVERSE",
        "scenario": "oracle",
        "strategies": ["oracle_replay"],
        "snapshot_sha256": ORACLE_CHECKSUMS,
        "input_sha256": {"oracle.json": sha},
        "source_manifest_sha256": None,
        "source_artifact_sha256": {"oracle.json": sha},
        "strategy_version": BASELINE,
        "fixture_data_through": dates[-1],
        "data_through": dates[-1],
        "training_start": None,
        "training_end": None,
        "starting_cash": config["starting_cash"],
        "cash_interest": 0,
        "cost": {
            "commission_per_fill": config["commission"],
            "slippage": config["slippage"],
            "sell_tax_rate": config["sell_tax"],
        },
        "execution": execution_assumptions(1),
        "holdout": "unopened",
        "fills_are_simulated": True,
        "integrity": {
            "valid": True,
            "error": None,
            "checks": ["sha256", "oracle_ledger_and_fills"],
        },
    } | calendar_details(dates)
    return [run], list(oracle_traces(run, source))


def embed_html(output, registry, trace):
    template = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(
        {"registry": registry, "trace": trace}, ensure_ascii=False, default=str
    )
    payload = (
        payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    )
    with atomic_text(output) as stream:
        stream.write(template.replace("<!--M5_EMBEDDED_DATA-->", payload))


def error_for(exc, cwd):
    if isinstance(exc, OSError):
        name = Path(exc.filename).name if exc.filename else "source"
        return f"{name}: {exc.strerror or type(exc).__name__}"
    return str(exc).replace(str(cwd), ".")


def invalid_run(run_id, purpose, path, exc, cwd):
    return {
        "run_id": run_id,
        "purpose": purpose,
        "data_class": "synthetic",
        "source": path,
        "holdout": "unopened",
        "fills_are_simulated": True,
        "integrity": {"valid": False, "error": error_for(exc, cwd), "checks": []},
    }


def build(args):
    cwd = Path.cwd().resolve()
    root = (cwd / ".output").resolve()
    output = args.output.resolve()
    if output == root or not output.is_relative_to(root):
        raise ValueError("M5 output must be a subdirectory within .output")
    paths = sorted({path.resolve() for path in args.source})
    if any(
        path == root
        or not path.is_relative_to(root)
        or path.is_relative_to(output)
        or output.is_relative_to(path)
        for path in paths
    ):
        raise ValueError("M5 sources must be separate run directories under .output")
    if args.config.resolve().is_relative_to(output):
        raise ValueError("M5 configuration must be separate from report output")
    config = json_data(args.config)
    if config != {
        "schema_version": 1,
        "data_class": "synthetic",
        "include_m4b_oracle": True,
    } or any(
        type(config[key]) is not kind
        for key, kind in (("schema_version", int), ("include_m4b_oracle", bool))
    ):
        raise ValueError(
            "M5 accepts only the version-1 synthetic workbench configuration"
        )

    errors = (
        ValueError,
        OSError,
        KeyError,
        AttributeError,
        csv_error,
        TypeError,
        ArithmeticError,
        IndexError,
    )
    runs, rows, sources = [], [], {}
    for index, path in enumerate(paths, 1):
        label = path.relative_to(cwd).as_posix()
        try:
            source_runs, source_rows = e09_records(path)
            if source_runs[0]["run_id"] in {run["run_id"] for run in runs}:
                sources[label] = {"state": "identical_source_already_listed"}
                continue
        except errors as exc:
            invalid = invalid_run(
                f"invalid-e09-{index}", "engineering_diagnostic", label, exc, cwd
            )
            source_runs, source_rows = [invalid], []
            sources[label] = invalid["integrity"]
        else:
            sources[label] = {
                "manifest_sha256": source_runs[0]["source_manifest_sha256"],
                "artifact_sha256": source_runs[0]["source_artifact_sha256"],
            }
        runs.extend(source_runs)
        rows.extend(source_rows)
    try:
        source_runs, source_rows = oracle_records()
    except errors as exc:
        source_runs, source_rows = (
            [invalid_run("invalid-m4b", "frozen_oracle_case", "m4b-v1", exc, cwd)],
            [],
        )
    runs.extend(source_runs)
    rows.extend(source_rows)
    sources["m4b-v1"] = source_runs[0].get(
        "source_artifact_sha256", source_runs[0]["integrity"]
    )

    prefix = {"schema_version": 1, "data_class": "synthetic"}
    registry = prefix | {
        "runs": runs,
        "comparisons": [compare_runs(a, b) for a, b in combinations(runs, 2)],
        "holdout": "unopened",
        "fills_are_simulated": True,
    }
    trace = prefix | {"rows": rows}
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "registry.json", registry)
    write_json(output / "decision-trace.json", trace)
    embed_html(output / "index.html", registry, trace)
    paths_for_command = [path.relative_to(cwd).as_posix() for path in paths]
    write_json(
        output / "manifest.json",
        prefix
        | {
            "baseline_commit": BASELINE,
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip(),
            "worktree_clean": not subprocess.check_output(
                ["git", "--no-optional-locks", "status", "--porcelain"], text=True
            ).strip(),
            "rebuild_command": [
                ".venv/bin/python",
                "-m",
                "scripts.m5",
                "--config",
                os.path.relpath(args.config, cwd),
                *[part for path in paths_for_command for part in ("--source", path)],
                "--output",
                output.relative_to(cwd).as_posix(),
            ],
            "config_sha256": sha256(args.config),
            "lock_sha256": sha256(Path("uv.lock")),
            "template_sha256": sha256(TEMPLATE),
            "sources": sources,
            "artifact_sha256": {
                name: sha256(output / name)
                for name in ("registry.json", "decision-trace.json", "index.html")
            },
            "rows": len(rows),
            "runs": len(runs),
        },
    )
    return all(run["integrity"]["valid"] for run in runs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        action="append",
        required=True,
        type=Path,
        help="verified E09 run directory under .output",
    )
    parser.add_argument("--config", type=Path, default=Path("config/m5/synthetic.json"))
    parser.add_argument("--output", type=Path, required=True)
    try:
        valid = build(parser.parse_args())
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"M5: {exc}\n")
    if not valid:
        parser.exit(2, "M5: invalid source run; see registry.json and index.html\n")


if __name__ == "__main__":
    main()
