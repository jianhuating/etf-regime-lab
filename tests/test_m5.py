import csv
import json
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from scripts.m1a import sha256
from scripts.m5 import calendar_details, compare_runs
from scripts.m5_source import e09_replay, serializable
from scripts.m5_trace import e09_traces

ROOT = Path(__file__).resolve().parents[1]


def cli(module, *args, check=True):
    return subprocess.run(
        [sys.executable, "-m", module, *map(str, args)],
        cwd=ROOT,
        check=check,
        capture_output=True,
        text=True,
    )


@pytest.fixture(scope="module")
def source_run():
    output = ROOT / ".output"
    output.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output) as path:
        root = Path(path)
        source = root / "source"
        cli("scripts.e09", "--output", source)
        yield root, source


def by_key(trace, scenario, strategy, date):
    return next(
        row
        for row in trace["rows"]
        if (row["scenario"], row["strategy"], row["date"]) == (scenario, strategy, date)
    )


def test_approved_cases_and_all_e09_rows(source_run):
    root, source = source_run
    output = root / "verified"
    cli("scripts.m5", "--source", source, "--output", output)
    registry = json.loads((output / "registry.json").read_text())
    trace = json.loads((output / "decision-trace.json").read_text())
    assert registry["schema_version"] == trace["schema_version"] == 1
    assert registry["data_class"] == trace["data_class"] == "synthetic"
    assert registry["holdout"] == "unopened" and registry["fills_are_simulated"]
    assert len(registry["runs"]) == 4 and all(
        run["integrity"]["valid"] for run in registry["runs"]
    )

    b1 = by_key(trace, "base", "B1", "2026-02-13")
    [fill] = b1["execution"]["simulated_fills"]
    assert fill["simulated"] is True
    assert (fill["quantity"], fill["raw_price"], fill["price"], fill["commission"]) == (
        908,
        "110",
        "110.110",
        "20",
    )
    assert (b1["ledger"]["cash"], b1["ledger"]["nav"]) == ("0.120", "99880.120")
    early = by_key(trace, "extra_delay", "B1", "2026-02-13")
    assert early["ledger"]["cash"] == early["ledger"]["nav"] == "100000"
    assert early["execution"]["no_fill_reason"] == "eligible_open_delay"
    assert early["execution"]["simulated_fills"] == []
    resumed = by_key(trace, "extra_delay", "B1", "2026-02-16")
    assert resumed["execution"]["simulated_fills"][0]["quantity"] == 908
    assert resumed["ledger"]["nav"] == "99880.120"
    ids = {run["scenario"]: run["run_id"] for run in registry["runs"]}
    comparison = next(
        c
        for c in registry["comparisons"]
        if {c["left_run_id"], c["right_run_id"]} == {ids["base"], ids["extra_delay"]}
    )
    assert not comparison["comparable"]
    assert comparison["differences"] == [
        {"field": "execution.eligible_open_delay", "left": 1, "right": 2}
    ]

    fixed = by_key(trace, "base", "fixed", "2026-02-13")
    assert fixed["execution"]["no_fill_reason"] == "no_prior_session_signal"
    assert fixed["execution"]["simulated_fills"] == []
    assert fixed["ledger"]["cash"] == fixed["ledger"]["nav"] == "100000"
    assert fixed["decision"]["reason"] == "valid_cash_signal"
    assert fixed["decision"]["score_available_at"] == {
        "session": "2026-02-13",
        "phase": "session_close",
    }
    assert fixed["decision"]["score"] == "0" and fixed["decision"]["state"] == "FLAT"
    assert (
        b1["decision"]["score"] is None
        and b1["decision"]["score_reason"] == "benchmark_does_not_use_fixed_score"
    )
    assert fixed["input"]["source_timestamp"] is None
    cash = by_key(trace, "base", "B0", "2026-02-13")
    assert cash["execution"]["no_fill_reason"] == "cash_control"
    assert cash["decision"]["score"] is None

    first = by_key(trace, "oracle", "oracle_replay", "2026-03-04")
    second = by_key(trace, "oracle", "oracle_replay", "2026-03-05")
    next_day = by_key(trace, "oracle", "oracle_replay", "2026-03-06")
    (sell,) = first["execution"]["simulated_fills"]
    (buy,) = second["execution"]["simulated_fills"]
    assert (sell["symbol_traded"], sell["quantity"], sell["sell_tax"]) == (
        "LONG",
        100,
        "1.200",
    )
    assert (buy["symbol_traded"], buy["quantity"]) == ("INVERSE", 108)
    assert first["input"]["quotes"]["INVERSE"] is None
    assert first["execution"]["intents"][1]["reason"] == "asset_open_unavailable"
    assert next_day["execution"]["cancelled_after_close"] == [
        {"asset": "INVERSE", "side": "sell", "reason": "close_target_replaced"}
    ]
    assert next_day["ledger"]["inverse_stale"]

    e09 = [row for row in trace["rows"] if row["scenario"] != "oracle"]
    assert len(e09) == 285
    assert sum(len(row["execution"]["simulated_fills"]) for row in e09) == 6
    index = {(r["symbol"], r["scenario"], r["strategy"], r["date"]): r for r in e09}
    assert len(index) == len(e09)
    with (source / "daily.csv").open() as stream:
        for expected in csv.DictReader(stream):
            row = index[
                tuple(
                    expected[key] for key in ("symbol", "scenario", "strategy", "date")
                )
            ]
            for field in ("nav", "cash", "shares", "daily_return"):
                assert str(row["ledger"][field]) == expected[field]
    with (source / "fills.csv").open() as stream:
        for expected in csv.DictReader(stream):
            row = index[
                tuple(
                    expected[key] for key in ("symbol", "scenario", "strategy", "date")
                )
            ]
            fill = next(
                f
                for f in row["execution"]["simulated_fills"]
                if f["sequence"] == int(expected["sequence"])
            )
            for field in (
                "quantity",
                "raw_price",
                "price",
                "commission",
                "sell_tax",
                "cash_change",
            ):
                assert str(fill[field]) == expected[field]


@pytest.mark.parametrize(
    ("fault", "message"),
    [
        ("missing", "missing artifact"),
        ("tamper", "SHA-256 mismatch"),
        ("schema", "unknown schema version"),
        ("malformed", "invalid CSV schema"),
    ],
)
def test_invalid_runs_are_reported_and_never_comparable(source_run, fault, message):
    root, source = source_run
    altered = root / f"broken-{fault}"
    shutil.copytree(source, altered)
    manifest_file = altered / "manifest.json"
    manifest = json.loads(manifest_file.read_text())
    if fault == "missing":
        (altered / "fills.csv").unlink()
    elif fault == "tamper":
        (altered / "daily.csv").write_text("unverified")
    elif fault == "schema":
        manifest["schema_version"] = 99
    else:
        (altered / "fills.csv").write_text("unsupported,column\n")
        manifest["artifact_sha256"]["fills.csv"] = sha256(altered / "fills.csv")
    manifest_file.write_text(json.dumps(manifest))
    output = root / f"invalid-report-{fault}"
    result = cli("scripts.m5", "--source", altered, "--output", output, check=False)
    assert result.returncode == 2
    registry = json.loads((output / "registry.json").read_text())
    invalid = next(run for run in registry["runs"] if not run["integrity"]["valid"])
    assert message in invalid["integrity"]["error"]
    assert all(
        not pair["comparable"]
        for pair in registry["comparisons"]
        if pair["invalid_runs"]
    )
    trace = json.loads((output / "decision-trace.json").read_text())
    assert all(row["run_id"] != invalid["run_id"] for row in trace["rows"])


def test_matching_dates_do_not_hide_different_calendars_or_sources(source_run):
    root, source = source_run
    output = root / "compare-snapshots"
    cli("scripts.m5", "--source", source, "--output", output)
    registry = json.loads((output / "registry.json").read_text())
    base = next(run for run in registry["runs"] if run["scenario"] == "base")
    verified_copy = base | {"run_id": "identical-inputs"}
    assert compare_runs(base, verified_copy)["comparable"]

    dates = json.loads((source / "summary.json").read_text())["evaluation_date_list"]
    missing_middle_session = calendar_details(dates[:1] + dates[2:])
    assert (missing_middle_session["start"], missing_middle_session["end"]) == (
        base["start"],
        base["end"],
    )
    differences = {
        "calendar_sha256": missing_middle_session["calendar_sha256"],
        "snapshot_sha256": "a" * 64,
        "input_sha256": base["input_sha256"] | {"bars.csv": "b" * 64},
    }
    for field, value in differences.items():
        changed = verified_copy | {field: value}
        result = compare_runs(base, changed)
        assert not result["comparable"]
        assert result["differences"] == [
            {"field": field, "left": base[field], "right": value}
        ]


def test_trace_prefix_is_independent_of_later_rows(source_run):
    _, source = source_run
    replayed = e09_replay(source)
    scenario, strategy = "base", "fixed"
    daily, fills = replayed["results"][scenario]
    reference = {
        "run_id": "prefix",
        "snapshot_sha256": "fixture",
        "input_sha256": {},
        "execution": {"eligible_open_delay": 1},
    }
    full = list(
        e09_traces(
            reference, replayed, scenario, strategy, daily[strategy], fills[strategy]
        )
    )
    prefix = daily[strategy][:5]
    cutoff = prefix[-1]["date"]
    changed_bars = {
        key: replace(bar, close=bar.close * 2) if key[1] > cutoff else bar
        for key, bar in replayed["bars"].items()
    }
    altered = replayed | {
        "features": {
            d: item for d, item in replayed["features"].items() if d <= cutoff
        },
        "bars": changed_bars,
    }
    shortened = e09_traces(
        reference,
        altered,
        scenario,
        strategy,
        prefix,
        [fill for fill in fills[strategy] if fill["date"] <= cutoff],
    )
    assert serializable(list(shortened)) == serializable(full[:5])


def test_two_rebuilds_exact_offline_and_portable_manifest(source_run):
    root, source = source_run
    first, second = root / "repeat-a", root / "repeat-b"
    for output in (first, second):
        cli("scripts.m5", "--source", source, "--output", output)
    manifest = json.loads((first / "manifest.json").read_text())
    for filename, digest in manifest["artifact_sha256"].items():
        assert sha256(first / filename) == sha256(second / filename) == digest
    assert not any(Path(item).is_absolute() for item in manifest["rebuild_command"])
    html = (first / "index.html").read_text()
    assert 'lang="zh-Hant-TW"' in html and "width=device-width" in html
    assert "connect-src 'none'" in html and 'id="m5-data"' in html
    assert "http://" not in html and "https://" not in html and str(ROOT) not in html
