"""Validate E09 artifact sets and reconstruct source evidence with the existing ledger."""

import csv
import json
import re
from decimal import Decimal
from pathlib import Path

from scripts.e09 import (
    DAILY_FIELDS,
    DATE_KEYS,
    FILL_FIELDS,
    M2_CONFIG,
    SCENARIOS,
    approved_fixture,
    freeze_weights,
    interval,
    scenario_replay,
    target_signals,
)
from scripts.m1a import sha256
from scripts.m1a_inputs import day, load_bars
from scripts.m1a_ledger import signals
from scripts.m2_features import Settings, feature_rows, load_panel, point_in_time_panel
from scripts.m3a import simulation_config
from scripts.m4b_actions import from_long
from scripts.m4b_ledger import CASH, SELL_TAX

ARTIFACTS = {
    "daily.csv": DAILY_FIELDS,
    "fills.csv": FILL_FIELDS,
    "paired-returns.csv": (
        "symbol",
        "scenario",
        "date",
        "candidate_return",
        "benchmark_return",
        "delta",
    ),
    "weights.json": None,
    "summary.json": None,
}


def json_data(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest_shape(digest, length=64):
    return (
        isinstance(digest, str)
        and re.fullmatch(f"[0-9a-f]{{{length}}}", digest) is not None
    )


def serializable(value):
    return json.loads(json.dumps(value, default=str))


def read_artifacts(source):
    safe_root = source.resolve()
    if (source / "manifest.json").resolve().parent != safe_root:
        raise ValueError("manifest.json must be inside the source directory")
    manifest = json_data(source / "manifest.json")
    if (
        not isinstance(manifest, dict)
        or type(manifest.get("schema_version")) is not int
        or manifest["schema_version"] != 1
    ):
        raise ValueError("manifest.json: unknown schema version")
    if manifest.get("data_class") != "synthetic" or manifest.get("fixture") != "m2-v2":
        raise ValueError("manifest.json: only synthetic m2-v2 runs are accepted")
    if not digest_shape(manifest.get("commit"), 40) or not digest_shape(
        manifest.get("config_sha256")
    ):
        raise ValueError("manifest.json: invalid commit or configuration hash")
    declared = manifest.get("artifact_sha256")
    if not isinstance(declared, dict) or declared.keys() != ARTIFACTS.keys():
        raise ValueError("manifest.json: expected complete E09 artifact list")
    files = {}
    for name, fields in ARTIFACTS.items():
        path = source / name
        if path.resolve().parent != safe_root or not path.is_file():
            raise ValueError(f"{name}: missing artifact or path outside source")
        if sha256(path) != declared[name]:
            raise ValueError(f"{name}: SHA-256 mismatch")
        if fields is None:
            files[name] = json_data(path)
            if (
                not isinstance(files[name], dict)
                or files[name].get("data_class") != "synthetic"
            ):
                raise ValueError(f"{name}: invalid synthetic JSON object")
            if name == "summary.json" and (
                type(files[name].get("schema_version")) is not int
                or files[name]["schema_version"] != 1
            ):
                raise ValueError(f"{name}: unknown schema version")
        else:
            with path.open(encoding="utf-8", newline="") as stream:
                reader = csv.DictReader(stream, strict=True)
                if reader.fieldnames != list(fields):
                    raise ValueError(f"{name}: invalid CSV schema")
                records = list(reader)
            if any(None in row or None in row.values() for row in records):
                raise ValueError(f"{name}: malformed CSV row")
            if manifest.get("rows", {}).get(name) != len(records):
                raise ValueError(f"{name}: row count mismatch")
            files[name] = records
    return manifest, files


def compare_csv(name, records, source):
    expected = [
        {key: "" if row[key] is None else str(row[key]) for key in ARTIFACTS[name]}
        for row in records
    ]
    if expected != source:
        raise ValueError(f"{name}: records do not match verified E09 ledger replay")


def e09_replay(source):
    manifest, files = read_artifacts(source)
    fixture = approved_fixture()
    input_hashes = {
        name: sha256(fixture / name)
        for name in ("sessions.csv", "bars.csv", "actions.csv")
    }
    declared = {
        "input_sha256": input_hashes,
        "fixture_checksums_sha256": sha256(fixture / "SHA256SUMS"),
        "m2_config_sha256": sha256(M2_CONFIG),
        "lock_sha256": sha256(Path("uv.lock")),
        "cash_interest": 0,
        "sell_tax_rate": str(SELL_TAX),
    }
    for key, value in declared.items():
        if manifest.get(key) != value:
            raise ValueError(f"manifest.json: {key} does not match the approved source")
    values = manifest["config"]
    if (
        values.get("data_class") != "synthetic"
        or values.get("schema_version") != 1
        or values.get("b2_sma_window") != 5
    ):
        raise ValueError("manifest.json: invalid E09 configuration")
    symbol = values["symbol"]
    config = simulation_config(values, symbol)
    if (
        config.starting_cash,
        config.commission_per_fill,
        config.slippage,
    ) != (Decimal(100000), Decimal(20), Decimal("0.001")):
        raise ValueError("manifest.json: unsupported E09 capital or base costs")
    settings = Settings.parse(json_data(M2_CONFIG) | {"symbols": [symbol]})
    sessions, observations, actions = load_panel(fixture, settings)
    dates_set = set(sessions)
    bars = {
        key: bar
        for key, bar in load_bars(fixture / "bars.csv", dates_set).items()
        if key[0] == symbol
    }
    market = bars, from_long(actions), (symbol, None)
    start, train_end, eval_start, end = (day(values[key]) for key in DATE_KEYS)
    if not start <= train_end < eval_start <= end:
        raise ValueError("manifest.json: overlapping or invalid date ranges")

    training = interval(sessions, start, train_end)
    evaluation = interval(sessions, eval_start, end)
    prefix = sessions[: evaluation.stop]
    dates = sessions[evaluation]
    if not dates:
        raise ValueError("summary.json: no evaluation sessions")
    train_prefix = sessions[: training.stop]
    frozen = freeze_weights(
        sessions[training],
        target_signals(symbol, train_prefix, observations, actions, settings)[training],
        market,
        config,
        complete_window={start, train_end} <= dates_set,
    )
    weights = {
        "symbol": symbol,
        "data_class": "synthetic",
        "method": "same_scenario_training_mean_close_etf_value_over_nav",
        "scenarios": frozen,
    }
    if serializable(weights) != files["weights.json"]:
        raise ValueError("weights.json: frozen weights do not match training replay")
    if files["summary.json"].get("evaluation_date_list") != list(map(str, dates)):
        raise ValueError("summary.json: evaluation dates do not match common calendar")
    fixed = target_signals(symbol, prefix, observations, actions, settings)[evaluation]
    sma_signals = list(signals(prefix, bars, actions, config))
    sma = [
        symbol if value else CASH if value is not None else None
        for value in sma_signals
    ][evaluation]
    panels = point_in_time_panel(symbol, prefix, observations, actions)
    features = {
        row["date"]: row for row in feature_rows(symbol, prefix, panels, settings)
    }
    consecutive, sma_evidence = 0, {}
    for date_value, signal in zip(prefix, sma_signals, strict=True):
        consecutive = consecutive + 1 if (symbol, date_value) in bars else 0
        sma_evidence[date_value] = signal if consecutive >= config.sma_window else None

    results = {}
    all_daily, all_fills, all_pairs = [], [], []
    for scenario in SCENARIOS:
        daily, fills, stats, paired = scenario_replay(
            dates, fixed, sma, market, config, scenario, frozen[scenario]
        )
        if serializable(stats) != files["summary.json"].get("scenarios", {}).get(
            scenario
        ):
            raise ValueError(
                f"summary.json: {scenario} metrics do not match verified ledger"
            )
        results[scenario] = (daily, fills)
        for strategy, ledger in daily.items():
            key = {"symbol": symbol, "scenario": scenario, "strategy": strategy}
            all_daily.extend(key | row for row in ledger)
            all_fills.extend(key | row for row in fills[strategy])
        all_pairs.extend(
            {"symbol": symbol, "scenario": scenario} | row for row in paired
        )
    for name, produced in (
        ("daily.csv", all_daily),
        ("fills.csv", all_fills),
        ("paired-returns.csv", all_pairs),
    ):
        compare_csv(name, produced, files[name])
    return {
        "manifest": manifest,
        "manifest_sha256": sha256(source / "manifest.json"),
        "input_hashes": input_hashes,
        "symbol": symbol,
        "dates": dates,
        "fixture_through": sessions[-1],
        "bars": bars,
        "actions": market[1],
        "features": features,
        "sma": sma_evidence,
        "weights": frozen,
        "results": results,
    }
