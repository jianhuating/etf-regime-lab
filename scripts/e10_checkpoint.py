"""Checkpoint transitions and atomic publication of accepted session events."""

import fcntl
from copy import deepcopy
from datetime import date

from scripts.e10_inputs import BASELINE, SCHEMA, digest, parse_event, verify_schema
from scripts.e10_step import (
    close_ledger,
    close_targets,
    e09_day,
    initialize_book,
    open_ledger,
    update_signals,
)
from scripts.m1a import write_json
from scripts.m5_source import json_data, serializable
from scripts.m5_trace import quote, target_record


def plan_identity(plan):
    return {
        "baseline_commit": BASELINE,
        "stream": plan.stream,
        "symbol": plan.symbol,
        "calendar_sha256": digest(list(map(str, plan.dates))),
    } | plan.identity


def new_checkpoint(plan):
    signals = {"basis": "1", "closes": []}
    for bar, split in plan.warmup:
        update_signals(
            signals,
            plan.symbol,
            {plan.symbol: bar},
            {(plan.symbol, "split"): split},
            plan.depth,
            plan.window,
        )
    return SCHEMA | {
        "plan": plan_identity(plan),
        "confirmed_through": None,
        "accepted": [],
        "signals": signals,
        "books": {
            group.key: initialize_book(group, plan.assets) for group in plan.groups
        },
        "rows": [],
    }


def verify_checkpoint(plan, checkpoint):
    verify_schema(checkpoint)
    if checkpoint.get("plan") != plan_identity(plan):
        raise ValueError("incompatible checkpoint plan or fixture identity")
    count = len(checkpoint["accepted"])
    if count > len(plan.dates):
        raise ValueError("checkpoint exceeds approved calendar")
    calendar = list(map(str, plan.dates[:count]))
    if (
        [item["event"]["date"] for item in checkpoint["accepted"]] != calendar
        or checkpoint["confirmed_through"] != (calendar[-1] if calendar else None)
        or len(checkpoint["rows"]) != count * len(plan.groups)
        or checkpoint["books"].keys() != {group.key for group in plan.groups}
    ):
        raise ValueError("checkpoint has inconsistent session or book state")


def advance(plan, checkpoint, event):
    """Return the updated state and this event's rows, or the unchanged state on retry."""
    session, bars, actions, oracle = parse_event(plan, event)
    index = len(checkpoint["accepted"])
    event_hash = digest(event)
    if index and session <= date.fromisoformat(checkpoint["confirmed_through"]):
        accepted = next(
            (
                item
                for item in checkpoint["accepted"]
                if item["event"]["date"] == event["date"]
            ),
            None,
        )
        if accepted and accepted["sha256"] == event_hash and accepted["event"] == event:
            return checkpoint, []
        raise ValueError(f"conflicting event for settled session {session}")
    expected = plan.dates[index] if index < len(plan.dates) else None
    if session != expected:
        raise ValueError(
            f"out-of-order event {session}; next approved session is {expected}"
        )

    updated = checkpoint.copy()
    updated["books"] = deepcopy(checkpoint["books"])
    updated["signals"] = deepcopy(checkpoint["signals"])
    openings = {
        group.key: open_ledger(
            updated["books"][group.key], group, plan.dates, index, bars, actions
        )
        for group in plan.groups
    }
    targets, score, sma = close_targets(
        plan, updated["signals"], session, bars, actions, oracle
    )
    rows = []
    for group in plan.groups:
        book = updated["books"][group.key]
        raw, execution = close_ledger(
            book, group, index, bars, targets[group.strategy], openings[group.key]
        )
        if plan.stream == "e09":
            decision, ledger = e09_day(
                group,
                plan,
                session,
                raw,
                score,
                sma,
                bars[plan.symbol],
                book["prior_nav"],
            )
            bar = bars[plan.symbol]
            quote_fields = {
                "quote": quote(bar),
                "quote_reason": "missing_daily_bar" if bar is None else None,
            }
        else:
            decision = {
                "phase": "session_close",
                "score": None,
                "score_available_at": None,
                "score_reason": "state_injected_by_oracle",
                "signal_available_at": {"session": session, "phase": "session_close"},
                "state": oracle,
                "target": target_record(raw["target_after_close"]),
                "reason": "frozen_oracle_case",
            }
            ledger = raw
            quote_fields = {
                "quotes": {asset: quote(bar) for asset, bar in bars.items()},
                "quote_reason": "missing_asset_bar" if None in bars.values() else None,
            }
        book["prior_nav"] = str(raw["nav"])
        rows.append(
            {
                "symbol": plan.symbol,
                "scenario": group.scenario,
                "strategy": group.strategy,
                "date": session,
                "input": {
                    "symbol": plan.symbol,
                    "session": session,
                    "fixture_id": plan.identity["fixture_id"],
                    "snapshot_sha256": plan.identity["snapshot_sha256"],
                    "source_input_sha256": plan.identity["input_sha256"],
                    "source_timestamp": None,
                    "source_timestamp_reason": "session_and_phase_only",
                }
                | quote_fields,
                "decision": decision,
                "execution": execution,
                "ledger": {
                    key: value
                    for key, value in ledger.items()
                    if key
                    not in ("date", "symbol", "open_target", "target_after_close")
                }
                | {"phase": "session_close", "positions": book["positions"].copy()},
            }
        )
    rows = serializable(rows)
    updated["confirmed_through"] = str(session)
    updated["accepted"] = [
        *checkpoint["accepted"],
        {"sha256": event_hash, "event": deepcopy(event)},
    ]
    updated["rows"] = [*checkpoint["rows"], *rows]
    return updated, rows


def read_checkpoint(path, plan):
    wrapped = json_data(path)
    verify_schema(wrapped)
    checkpoint = wrapped["checkpoint"]
    if wrapped["checkpoint_sha256"] != digest(checkpoint):
        raise ValueError("checkpoint checksum mismatch")
    verify_checkpoint(plan, checkpoint)
    return checkpoint


def publish(path, checkpoint):
    write_json(
        path,
        SCHEMA
        | {
            "checkpoint_sha256": digest(checkpoint),
            "checkpoint": checkpoint,
        },
    )


def initialize(path, plan):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(f"{path.name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            raise ValueError("checkpoint already exists")
        publish(path, new_checkpoint(plan))


def commit_event(path, plan, event, *, before_publish=None):
    """Serialize read/transition/replace. The hook runs before any state is published."""
    with path.with_name(f"{path.name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        checkpoint = read_checkpoint(path, plan)
        updated, rows = advance(plan, checkpoint, event)
        if rows:
            if before_publish is not None:
                before_publish()
            publish(path, updated)
        return updated, rows
