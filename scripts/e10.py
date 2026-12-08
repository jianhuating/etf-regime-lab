"""Offline E10 synthetic event replay, checkpoint and batch comparison CLI."""

import argparse
import subprocess
from pathlib import Path

from scripts.e10_checkpoint import (
    commit_event,
    initialize,
    plan_identity,
    read_checkpoint,
)
from scripts.e10_inputs import (
    BASELINE,
    CASES_HASH,
    SCHEMA,
    e09_setup,
    frozen_cases,
    oracle_setup,
    verify_schema,
)
from scripts.m1a import sha256, write_json
from scripts.m5_source import json_data
from scripts.m5_trace import needed_orders

KEY_FIELDS = ("symbol", "scenario", "strategy", "date")
SETUPS = {"e09": e09_setup, "oracle": oracle_setup}
MISSING = object()


def output_path(path):
    folder = (Path.cwd() / ".output").resolve()
    path = path.resolve()
    if (
        folder != Path.cwd() / ".output"
        or folder == path
        or not path.is_relative_to(folder)
    ):
        raise ValueError("file or run directory must be under this clone's .output/")
    return path


def local(path):
    return path.relative_to(Path.cwd()).as_posix()


def batch_trace(batch):
    paths = {
        name: (batch / name).resolve()
        for name in ("manifest.json", "registry.json", "decision-trace.json")
    }
    if any(path.parent != batch for path in paths.values()):
        raise ValueError("batch artifact must be contained in its run directory")
    manifest = json_data(paths["manifest.json"])
    verify_schema(manifest)
    for name in ("registry.json", "decision-trace.json"):
        if sha256(paths[name]) != manifest["artifact_sha256"].get(name):
            raise ValueError(f"M5 batch artifact checksum mismatch: {name}")
    registry = json_data(paths["registry.json"])
    trace = json_data(paths["decision-trace.json"])
    verify_schema(registry)
    verify_schema(trace)
    if (
        registry["holdout"] != "unopened"
        or registry["fills_are_simulated"] is not True
        or len(registry["runs"]) != 4
        or any(run["integrity"]["valid"] is not True for run in registry["runs"])
        or len(trace["rows"]) != manifest["rows"]
    ):
        raise ValueError("M5 batch must contain the four verified synthetic runs")
    return trace["rows"], {
        "manifest_sha256": sha256(paths["manifest.json"]),
        "registry_sha256": sha256(paths["registry.json"]),
        "trace_sha256": sha256(paths["decision-trace.json"]),
        "sources": list(manifest["sources"].values()),
    }


def row_key(row):
    return tuple(row[field] for field in KEY_FIELDS)


def batch_pending(rows):
    """Project closing intents from M5 decisions, fills and cancelled opening intents."""
    dates = {}
    spent = set()
    for row in sorted(rows, key=row_key):
        key = row_key(row)[:-1]
        calendar = dates.setdefault(key, [])
        session = row["date"]
        calendar.append(session)
        execution = row["execution"]
        opening = {}
        for intent in execution["intents"]:
            leg = intent["asset"], intent["side"]
            if (
                row["strategy"] == "exposure_matched"
                and intent["side"] == "buy"
                and intent["reason"]
                in ("simulated_open_fill", "purchase_budget_below_one_share")
            ):
                spent.add(key)
            if intent["status"] == "unfilled":
                since = intent["first_target_session"]
                opening[leg] = (
                    calendar.index(since) if since is not None else -1,
                    intent["eligible_opens"],
                )
        for item in execution["cancelled_after_close"]:
            opening.pop((item["asset"], item["side"]), None)
        desired = needed_orders(
            row["ledger"]["positions"], row["decision"]["target"]["asset"], key in spent
        )
        pending = []
        for asset, side in desired:
            since, count = opening.get((asset, side), (len(calendar) - 1, 0))
            pending.append(
                {
                    "asset": asset,
                    "side": side,
                    "since_index": since,
                    "eligible_opens": count,
                }
            )
        yield row | {"execution": execution | {"pending_after_close": pending}}


def indexed(rows):
    index = {}
    for row in rows:
        key = row_key(row)
        if key in index:
            raise ValueError(f"duplicate trace key: {key}")
        index[key] = {field: value for field, value in row.items() if field != "run_id"}
    return index


def diff_fields(left, right, field=""):
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(left.keys() | right.keys()):
            name = f"{field}.{key}" if field else key
            yield from diff_fields(
                left.get(key, MISSING), right.get(key, MISSING), name
            )
    elif isinstance(left, list) and isinstance(right, list):
        for index in range(max(len(left), len(right))):
            yield from diff_fields(
                left[index] if index < len(left) else MISSING,
                right[index] if index < len(right) else MISSING,
                f"{field}[{index}]",
            )
    elif type(left) is not type(right) or left != right:
        yield {
            "field": field or "row",
            "batch": None if left is MISSING else left,
            "daily": None if right is MISSING else right,
            "batch_present": left is not MISSING,
            "daily_present": right is not MISSING,
        }


def compare(batch_rows, daily_rows):
    batch, daily = indexed(batch_pending(batch_rows)), indexed(daily_rows)
    diffs = []
    counts = {
        stream: dict.fromkeys(
            (
                "batch_rows",
                "daily_rows",
                "matched_rows",
                "batch_fills",
                "daily_fills",
                "matched_fills",
            ),
            0,
        )
        for stream in SETUPS
    }
    for key in sorted(batch.keys() | daily.keys()):
        stream = "oracle" if key[1] == "oracle" else "e09"
        group = counts[stream]
        left, right = batch.get(key, MISSING), daily.get(key, MISSING)
        changes = list(diff_fields(left, right))
        diffs.extend(
            dict(zip(KEY_FIELDS, key, strict=True)) | change for change in changes
        )
        group["matched_rows"] += int(not changes)
        fills = {}
        for name, row in (("batch", left), ("daily", right)):
            group[f"{name}_rows"] += int(row is not MISSING)
            rows = row["execution"]["simulated_fills"] if row is not MISSING else []
            fills[name] = {fill["sequence"]: fill for fill in rows}
            group[f"{name}_fills"] += len(rows)
        group["matched_fills"] += sum(
            not list(diff_fields(fill, fills["daily"].get(sequence, MISSING)))
            for sequence, fill in fills["batch"].items()
        )
    return SCHEMA | {
        "status": "mismatch" if diffs else "match",
        "counts": counts
        | {
            "total": {
                field: sum(group[field] for group in counts.values())
                for field in counts["e09"]
            }
        },
        "differences": diffs,
    }


def replay(batch, output):
    if batch == output or output.is_relative_to(batch) or batch.is_relative_to(output):
        raise ValueError("batch and output directories must be distinct and non-nested")
    reference, source = batch_trace(batch)
    frozen_cases()
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("replay requires an empty output directory")
    rows, plans = [], {}
    for stream, setup in SETUPS.items():
        plan, events = setup()
        plans[stream] = plan_identity(plan)
        checkpoint = output / f"{stream}-checkpoint.json"
        initialize(checkpoint, plan)
        for event in events:
            _, accepted_rows = commit_event(checkpoint, plan, event)
            rows.extend(accepted_rows)
    rows.sort(key=row_key)
    comparison = compare(reference, rows)
    write_json(output / "decision-trace.json", SCHEMA | {"rows": rows})
    write_json(output / "comparison.json", comparison)
    names = (
        "comparison.json",
        "decision-trace.json",
        "e09-checkpoint.json",
        "oracle-checkpoint.json",
    )
    write_json(
        output / "manifest.json",
        SCHEMA
        | {
            "baseline_commit": BASELINE,
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip(),
            "worktree_clean": not subprocess.check_output(
                ["git", "--no-optional-locks", "status", "--porcelain"], text=True
            ).strip(),
            "cases_sha256": CASES_HASH,
            "lock_sha256": sha256(Path("uv.lock")),
            "source_sha256": source,
            "plans": plans,
            "artifact_sha256": {name: sha256(output / name) for name in names},
            "rebuild_command": [
                ".venv/bin/python",
                "-m",
                "scripts.e10",
                "replay",
                "--batch",
                local(batch),
                "--output",
                local(output),
            ],
        },
    )
    return comparison["status"] == "match"


def manual(args):
    plan, events = SETUPS[args.stream]()
    if args.action == "event":
        event = next((event for event in events if event["date"] == args.date), None)
        if event is None:
            raise ValueError("date is not in the approved calendar")
        path = output_path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, event)
        return

    checkpoint = output_path(args.checkpoint)
    if args.action == "init":
        initialize(checkpoint, plan)
    elif args.action == "apply":
        state, rows = commit_event(checkpoint, plan, json_data(output_path(args.event)))
        print(
            f"confirmed_through={state['confirmed_through']} accepted_rows={len(rows)}"
        )
    elif args.action == "export":
        path = output_path(args.output)
        if path == checkpoint:
            raise ValueError("trace output cannot overwrite the checkpoint")
        path.parent.mkdir(parents=True, exist_ok=True)
        state = read_checkpoint(checkpoint, plan)
        write_json(path, SCHEMA | {"rows": sorted(state["rows"], key=row_key)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    batch = commands.add_parser(
        "replay", help="replay both synthetic streams and compare the batch"
    )
    batch.add_argument("--batch", required=True, type=Path)
    batch.add_argument("--output", required=True, type=Path)
    for action in ("event", "init", "apply", "export"):
        command = commands.add_parser(action)
        command.add_argument("--stream", choices=SETUPS, required=True)
        if action != "event":
            command.add_argument("--checkpoint", required=True, type=Path)
        else:
            command.add_argument("--date", required=True)
        if action in ("export", "event"):
            command.add_argument("--output", required=True, type=Path)
        if action == "apply":
            command.add_argument("--event", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.action == "replay":
            if not replay(output_path(args.batch), output_path(args.output)):
                parser.exit(1, "E10 ledger mismatch; see comparison.json\n")
        else:
            manual(args)
    except (
        ValueError,
        OSError,
        TypeError,
        KeyError,
        ArithmeticError,
        IndexError,
    ) as exc:
        parser.exit(2, f"E10: {exc}\n")


if __name__ == "__main__":
    main()
