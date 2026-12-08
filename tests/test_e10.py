import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

import pytest

from scripts.e10 import compare
from scripts.e10_checkpoint import (
    advance,
    commit_event,
    initialize,
    new_checkpoint,
    read_checkpoint,
)
from scripts.e10_inputs import digest, e09_setup, frozen_cases, oracle_setup
from scripts.m1a import write_json
from scripts.m5_source import json_data

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def cases():
    return frozen_cases()


@pytest.fixture(scope="module")
def e09():
    return e09_setup()


@pytest.fixture
def out():
    folder = ROOT / ".output"
    folder.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=folder) as path:
        yield Path(path)


def entry(rows, scenario, strategy):
    return next(
        row
        for row in rows
        if (row["scenario"], row["strategy"]) == (scenario, strategy)
    )


def cli(*arguments):
    return subprocess.run(
        [sys.executable, "-m", "scripts.e10", *map(str, arguments)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )


def test_e09_base_b1(cases, e09):
    case = cases["e09_base_b1"]
    plan, events = e09
    _, rows = advance(plan, new_checkpoint(plan), events[0])
    row = entry(rows, case["scenario"], case["strategy"])
    assert row["date"] == case["date"]
    [fill] = row["execution"]["simulated_fills"]
    for field in ("quantity", "price", "commission"):
        assert fill[field] == case[field]
    assert fill["side"] == "buy"
    for field in ("cash", "nav"):
        assert row["ledger"][field] == case[field]


def test_pending_restart_and_exact_retry(cases, e09, out):
    case = cases["e09_delayed_restart_and_exact_retry"]
    plan, events = e09
    checkpoint = out / "e09.json"
    event_path = out / "event.json"
    cli("init", "--stream", "e09", "--checkpoint", checkpoint)
    first, second = case["first_day"], case["next_day"]
    for expected in (first, second):
        cli(
            "event",
            "--stream",
            "e09",
            "--date",
            expected["date"],
            "--output",
            event_path,
        )
        result = cli(
            "apply",
            "--stream",
            "e09",
            "--checkpoint",
            checkpoint,
            "--event",
            event_path,
        )
        assert "accepted_rows=15" in result.stdout
        state = read_checkpoint(checkpoint, plan)
        day_rows = [row for row in state["rows"] if row["date"] == expected["date"]]
        row = entry(day_rows, case["scenario"], case["strategy"])
        fills = row["execution"]["simulated_fills"]
        assert len(fills) == expected["fills"]
        assert row["ledger"]["nav"] == expected["nav"]
        if expected is first:
            assert bool(row["execution"]["pending_after_close"]) == first["pending"]
            assert state["books"]["extra_delay/B1"]["pending"] == [
                {"asset": plan.symbol, "side": "buy", "since": -1, "count": 1}
            ]
        else:
            assert fills[0]["quantity"] == expected["quantity"]
    assert json_data(event_path)["date"] == case["retry_date"]
    before = checkpoint.read_bytes()
    result = cli(
        "apply", "--stream", "e09", "--checkpoint", checkpoint, "--event", event_path
    )
    assert "accepted_rows=0" in result.stdout
    assert checkpoint.read_bytes() == before
    state, retried = commit_event(checkpoint, plan, events[1])
    assert (
        sum(len(row["execution"]["simulated_fills"]) for row in retried)
        == case["additional_fills_on_retry"]
    )
    for event in events[2:]:
        state, _ = commit_event(checkpoint, plan, event)
    whole = new_checkpoint(plan)
    for event in events:
        whole, _ = advance(plan, whole, event)
    assert state == whole
    trace_path = out / "trace.json"
    cli("export", "--stream", "e09", "--checkpoint", checkpoint, "--output", trace_path)
    assert len(json_data(trace_path)["rows"]) == 285


def test_concurrent_retry_publishes_one_session(cases, e09, out):
    case = cases["e09_delayed_restart_and_exact_retry"]
    plan, events = e09
    checkpoint = out / "concurrent.json"
    event_path = out / "day.json"
    expected = case["next_day"]
    initialize(checkpoint, plan)
    commit_event(checkpoint, plan, events[0])
    write_json(event_path, events[1])
    ready = Barrier(2)
    command = [
        sys.executable,
        "-m",
        "scripts.e10",
        "apply",
        "--stream",
        "e09",
        "--checkpoint",
        str(checkpoint),
        "--event",
        str(event_path),
    ]

    def apply():
        ready.wait(timeout=10)
        return subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, check=True, timeout=15
        ).stdout.strip()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(apply)
        retry = executor.submit(apply)
        results = [first.result(), retry.result()]

    prefix = f"confirmed_through={expected['date']} accepted_rows="
    assert set(results) == {f"{prefix}0", f"{prefix}15"}
    state = read_checkpoint(checkpoint, plan)
    assert len(state["accepted"]) == 2
    assert len(state["rows"]) == 30
    day_rows = [row for row in state["rows"] if row["date"] == expected["date"]]
    delayed = entry(day_rows, case["scenario"], case["strategy"])
    [fill] = delayed["execution"]["simulated_fills"]
    assert fill["quantity"] == expected["quantity"]
    assert delayed["ledger"]["nav"] == expected["nav"]


def test_gap_conflict_and_interruption(cases, e09, out):
    case = cases["e09_rejected_gap_conflict_or_interruption"]
    plan, input_events = e09
    events = {event["date"]: event for event in input_events}
    checkpoint = out / "e09.json"
    initialize(checkpoint, plan)
    first = case["after_committed_date"]
    commit_event(checkpoint, plan, events[first])
    original = checkpoint.read_bytes()
    with pytest.raises(ValueError, match=f"out-of-order.*{case['valid_next_date']}"):
        commit_event(checkpoint, plan, events[case["premature_date"]])
    conflict = deepcopy(events[case["conflicting_retry_date"]])
    conflict["quotes"][plan.symbol]["close"] = "111"
    with pytest.raises(ValueError, match="conflicting event"):
        commit_event(checkpoint, plan, conflict)

    def interrupt():
        raise RuntimeError("test interruption before publishing")

    with pytest.raises(RuntimeError, match="test interruption"):
        commit_event(
            checkpoint,
            plan,
            events[case["failure_before_publishing_date"]],
            before_publish=interrupt,
        )
    assert (checkpoint.read_bytes() == original) == case[
        "checkpoint_date_unchanged_after_rejection"
    ]
    assert read_checkpoint(checkpoint, plan)["confirmed_through"] == first
    state, rows = commit_event(checkpoint, plan, events[case["valid_next_date"]])
    assert len(rows) == 15
    assert state["confirmed_through"] == case["valid_next_date"]
    assert len({(r["scenario"], r["strategy"], r["date"]) for r in state["rows"]}) == 30


def test_oracle_suspension_restart(cases, out):
    case = cases["m4b_suspension_restart"]
    plan, events = oracle_setup()
    checkpoint = out / "oracle.json"
    initialize(checkpoint, plan)
    for event in events:
        state, [row] = commit_event(checkpoint, plan, event)
        if row["date"] == case["suspension_date"]:
            assert row["input"]["quotes"][case["suspended_symbol"]] is None
            assert row["execution"]["intents"][1]["reason"] == "asset_open_unavailable"
            assert (
                state["books"]["oracle/oracle_replay"]["pending"][0]["asset"]
                == case["suspended_symbol"]
            )
            [fill] = row["execution"]["simulated_fills"]
            expected_fill(fill, case["suspension_fill"])
            plan, _ = oracle_setup()
        if row["date"] == case["resume_date"]:
            [fill] = row["execution"]["simulated_fills"]
            expected_fill(fill, case["resume_fill"])
            assert row["ledger"]["cash"] == case["resume_cash"]
            assert row["ledger"]["nav"] == case["resume_nav"]
    assert sum(len(row["execution"]["simulated_fills"]) for row in state["rows"]) == 4
    assert state["rows"][5]["ledger"]["fractional_receivable"] == "10"
    assert state["rows"][-1]["ledger"]["fractional_paid"] == "10"


def expected_fill(fill, expected):
    for key, value in expected.items():
        assert fill["symbol_traded" if key == "symbol" else key] == value


def test_later_event_changes_only_its_own_prefix_boundary(e09):
    plan, events = e09
    state = new_checkpoint(plan)
    state, _ = advance(plan, state, events[0])
    changed = deepcopy(events[1])
    changed["quotes"][plan.symbol] = None
    revised, missing = advance(plan, state, changed)
    original, priced = advance(plan, state, events[1])
    assert revised["rows"][:15] == original["rows"][:15] == state["rows"]
    assert entry(missing, "base", "fixed")["decision"]["reason"] == "missing_bar"
    assert (
        entry(state["rows"], "base", "fixed")["decision"]["reason"]
        == "valid_cash_signal"
    )
    assert (
        entry(missing, "extra_delay", "B1")["execution"]["no_fill_reason"]
        == "asset_open_unavailable"
    )
    assert entry(priced, "extra_delay", "B1")["execution"]["simulated_fills"]


def test_bad_event_and_incompatible_checkpoint(e09, out):
    plan, events = e09
    checkpoint = out / "e09.json"
    initialize(checkpoint, plan)
    original = checkpoint.read_bytes()
    with pytest.raises(ValueError, match="schema version"):
        commit_event(checkpoint, plan, events[0] | {"schema_version": 2})
    assert checkpoint.read_bytes() == original
    oracle, _ = oracle_setup()
    with pytest.raises(ValueError, match="incompatible checkpoint"):
        read_checkpoint(checkpoint, oracle)
    data = json_data(checkpoint)
    data["checkpoint"]["books"]["base/B1"]["cash"] = "0"
    write_json(checkpoint, data)
    with pytest.raises(ValueError, match="checkpoint checksum"):
        read_checkpoint(checkpoint, plan)
    data["checkpoint"]["schema_version"] = 2
    data["checkpoint_sha256"] = digest(data["checkpoint"])
    write_json(checkpoint, data)
    with pytest.raises(ValueError, match="schema version"):
        read_checkpoint(checkpoint, plan)


def test_comparison_reports_exact_fields_and_counts(e09):
    plan, events = e09
    _, rows = advance(plan, new_checkpoint(plan), events[0])
    daily = deepcopy(rows)
    row = entry(daily, "base", "B1")
    row["ledger"]["nav"] = "99880.12"
    report = compare(rows, daily)
    assert report["status"] == "mismatch"
    assert report["differences"] == [
        {
            "symbol": plan.symbol,
            "scenario": "base",
            "strategy": "B1",
            "date": "2026-02-13",
            "field": "ledger.nav",
            "batch": "99880.120",
            "daily": "99880.12",
            "batch_present": True,
            "daily_present": True,
        }
    ]
    assert report["counts"]["e09"]["matched_rows"] == 14
    assert (
        report["counts"]["e09"]["matched_fills"]
        == report["counts"]["e09"]["batch_fills"]
    )
