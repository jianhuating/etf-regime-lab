"""Frozen setup and versioned synthetic session events for E10."""

import hashlib
import json
import os
from dataclasses import dataclass, fields
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from scripts.e09 import (
    M2_CONFIG,
    SCENARIOS,
    STRATEGIES,
    approved_fixture,
    freeze_weights,
    interval,
    load_settings,
    target_signals,
)
from scripts.m1a import sha256
from scripts.m1a_inputs import Bar, Config, day, load_bars, number
from scripts.m2_features import Settings, load_panel
from scripts.m3a import simulation_config
from scripts.m3b_policy import scenario_config
from scripts.m4b_actions import Dividend, Split, from_long
from scripts.m4b_ledger import SELL_TAX
from scripts.m5 import ORACLE_CHECKSUMS
from scripts.m5_source import json_data, serializable
from scripts.m5_trace import quote

BASELINE = "c7b5366eb4d4a734bfb7bb13ae4c30036921cfdf"
CASES_HASH = "081264d8d78c112bdce8ad80de6a53079edb88f3829e6e30c2a2d6195f270683"
SCHEMA = {"schema_version": 1, "data_class": "synthetic"}
E09_CONFIG = Path("config/e09/synthetic.json")


@dataclass(frozen=True)
class Group:
    scenario: str
    strategy: str
    config: Config
    delay: int
    passive: bool = False
    budget: Decimal | None = None

    @property
    def key(self):
        return f"{self.scenario}/{self.strategy}"


@dataclass(frozen=True)
class Plan:
    stream: str
    symbol: str
    assets: tuple
    dates: tuple
    groups: tuple
    identity: dict
    warmup: tuple = ()
    depth: int = 0
    window: int = 0


def digest(payload):
    encoding = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(encoding.encode()).hexdigest()


def root():
    return Path(os.environ.get("ETF_LAB_ROOT", Path.cwd().parent))


def verify_schema(data):
    if (
        not isinstance(data, dict)
        or type(data.get("schema_version")) is not int
        or data.get("schema_version") != 1
        or data.get("data_class") != "synthetic"
    ):
        raise ValueError("expected synthetic schema version 1")


def frozen_cases():
    path = root() / "E10-CASES.json"
    if sha256(path) != CASES_HASH:
        raise ValueError("E10-CASES.json checksum mismatch")
    data = json_data(path)
    verify_schema(data)
    if data["baseline_commit"] != BASELINE:
        raise ValueError("E10-CASES.json baseline mismatch")
    return {case["id"]: case for case in data["cases"]}


def fixture_hashes(fixture, expected=None):
    listing = fixture / "SHA256SUMS"
    listing_hash = sha256(listing)
    if expected is not None and listing_hash != expected:
        raise ValueError(f"{fixture.name} checksum list mismatch")
    hashes = {}
    for line in listing.read_text().splitlines():
        checksum, name = line.split()
        if sha256(fixture / name) != checksum:
            raise ValueError(f"{fixture.name}/{name} checksum mismatch")
        hashes[name] = checksum
    return listing_hash, hashes


def action_data(action):
    return {field.name: getattr(action, field.name) for field in fields(action)}


def event_data(stream, assets, date_value, bars, actions, oracle_state=None):
    return serializable(
        SCHEMA
        | {
            "stream": stream,
            "date": date_value,
            "quotes": {asset: quote(bars.get((asset, date_value))) for asset in assets},
            "actions": [
                {"asset": asset, "type": kind}
                | action_data(actions[asset, date_value, kind])
                for asset in assets
                for kind in ("dividend", "split")
                if (asset, date_value, kind) in actions
            ],
            "oracle_state": oracle_state,
        }
    )


def e09_setup():
    values, window, config = load_settings(E09_CONFIG)
    symbol = values["symbol"]
    fixture = approved_fixture()
    settings = Settings.parse(json_data(M2_CONFIG) | {"symbols": [symbol]})
    sessions, observations, actions = load_panel(fixture, settings)
    bars = load_bars(fixture / "bars.csv", set(sessions))
    training = interval(sessions, window["training_start"], window["training_end"])
    evaluation = interval(
        sessions, window["evaluation_start"], window["evaluation_end"]
    )
    dates = sessions[evaluation]
    if not dates:
        raise ValueError("E10 requires evaluation sessions")
    market_actions = from_long(actions)
    training_signals = target_signals(
        symbol, sessions[: training.stop], observations, actions, settings
    )[training]
    frozen = freeze_weights(
        sessions[training],
        training_signals,
        (bars, market_actions, (symbol, None)),
        config,
        complete_window={window["training_start"], window["training_end"]}
        <= set(sessions),
    )
    groups = []
    for scenario in SCENARIOS:
        costs, delay = scenario_config(config, scenario)
        if frozen[scenario]["buy_budget"] is None:
            raise ValueError(f"E10 training exposure unavailable for {scenario}")
        groups.extend(
            Group(
                scenario,
                strategy,
                costs,
                delay,
                passive=strategy in ("B1", "exposure_matched"),
                budget=frozen[scenario]["buy_budget"]
                if strategy == "exposure_matched"
                else None,
            )
            for strategy in STRATEGIES
        )
    assets = (symbol,)
    identity = {
        "fixture_id": "m2-v2",
        "snapshot_sha256": sha256(fixture / "SHA256SUMS"),
        "input_sha256": {
            name: sha256(fixture / name)
            for name in ("sessions.csv", "bars.csv", "actions.csv")
        },
        "config_sha256": {str(path): sha256(path) for path in (E09_CONFIG, M2_CONFIG)},
        "frozen_training": serializable(frozen),
    }
    plan = Plan(
        "e09",
        symbol,
        assets,
        tuple(dates),
        tuple(groups),
        identity,
        tuple(
            (
                bars.get((symbol, date_value)),
                market_actions.get((symbol, date_value, "split")),
            )
            for date_value in sessions[: evaluation.start]
        ),
        settings.displacement_window,
        config.sma_window,
    )
    return plan, [
        event_data("e09", assets, date_value, bars, market_actions)
        for date_value in dates
    ]


def oracle_setup():
    fixture = root() / "datasets/dev/m4b-v1"
    listing, hashes = fixture_hashes(fixture, ORACLE_CHECKSUMS)
    case = json_data(fixture / "oracle.json")
    assets = ("LONG", "INVERSE")
    dates = tuple(day(row[0]) for row in case["sessions"])
    bars = {
        (asset, date_value): Bar(Decimal(price), Decimal(price), True)
        for date_value, row in zip(dates, case["sessions"], strict=True)
        for asset, price in zip(assets, row[1:3], strict=True)
        if price is not None
    }
    split = case["inverse_reverse_split"]
    actions = {
        ("INVERSE", dates[split["effective_session"] - 1], "split"): Split(
            Fraction(1, split["old_units_per_new"]),
            dates[split["cash_pay_session"] - 1],
            Decimal(split["nav_per_new_unit"]),
        )
    }
    config = simulation_config(
        {
            "starting_cash": case["starting_cash"],
            "commission_per_fill": case["commission"],
            "slippage": case["slippage"],
            "b2_sma_window": 5,
        },
        "LONG",
    )
    if Decimal(case["sell_tax"]) != SELL_TAX:
        raise ValueError("unsupported oracle sell tax")
    identity = {
        "fixture_id": "m4b-v1",
        "snapshot_sha256": listing,
        "input_sha256": {"oracle.json": hashes["oracle.json"]},
        "config_sha256": {"oracle.json": hashes["oracle.json"]},
    }
    plan = Plan(
        "oracle",
        "LONG/INVERSE",
        assets,
        dates,
        (Group("oracle", "oracle_replay", config, 1),),
        identity,
    )
    return plan, [
        event_data("oracle", assets, date_value, bars, actions, row[3])
        for date_value, row in zip(dates, case["sessions"], strict=True)
    ]


def positive(value, field):
    if not isinstance(value, str):
        raise TypeError(f"{field} requires a decimal string")
    result = number(value, field)
    if result <= 0:
        raise ValueError(f"{field} must be positive")
    return result


def parse_actions(plan, data, session):
    if not isinstance(data, list):
        raise TypeError("event actions must be an array")
    actions = {}
    for item in data:
        if not isinstance(item, dict):
            raise TypeError("invalid corporate action")
        asset, kind = item.get("asset"), item.get("type")
        fields_by_kind = {
            "split": {"new_per_old", "payment", "reference_nav"},
            "dividend": {"amount", "payment", "before_open"},
        }
        if (
            asset not in plan.assets
            or kind not in fields_by_kind
            or item.keys() != fields_by_kind[kind] | {"asset", "type"}
        ):
            raise ValueError("invalid corporate action fields")
        if (asset, kind) in actions:
            raise ValueError("duplicate corporate action")
        pay = day(item["payment"]) if item["payment"] is not None else None
        if pay is not None and (
            pay < session or (pay <= plan.dates[-1] and pay not in plan.dates)
        ):
            raise ValueError(
                "payment must be on an approved session on or after the event"
            )
        if kind == "dividend":
            if type(item["before_open"]) is not bool or pay is None:
                raise ValueError("dividend requires payment and before_open flag")
            action = Dividend(
                positive(item["amount"], "dividend amount"), pay, item["before_open"]
            )
        else:
            if not isinstance(item["new_per_old"], str):
                raise ValueError("split ratio must be a fraction string")
            ratio = Fraction(item["new_per_old"])
            reference = item["reference_nav"]
            if ratio <= 0 or (pay is None) != (reference is None):
                raise ValueError("invalid split ratio or refund terms")
            action = Split(
                ratio,
                pay,
                positive(reference, "reference NAV") if reference is not None else None,
            )
        actions[asset, kind] = action
    return actions


def parse_event(plan, event):
    verify_schema(event)
    if (
        event.keys()
        != SCHEMA.keys() | {"stream", "date", "quotes", "actions", "oracle_state"}
        or event["stream"] != plan.stream
    ):
        raise ValueError("event does not match stream and schema")
    session = day(event["date"])
    quotes = event["quotes"]
    if not isinstance(quotes, dict) or quotes.keys() != set(plan.assets):
        raise ValueError("event quotes must explicitly identify all stream assets")
    bars = {}
    for asset, item in quotes.items():
        if item is None:
            bars[asset] = None
            continue
        if (
            not isinstance(item, dict)
            or item.keys() != {"open", "close", "open_available"}
            or type(item["open_available"]) is not bool
        ):
            raise ValueError("invalid quote fields")
        bars[asset] = Bar(
            positive(item["open"], "open"),
            positive(item["close"], "close"),
            item["open_available"],
        )
    oracle_state = event["oracle_state"]
    if (plan.stream == "oracle" and oracle_state not in ("BULL", "BEAR", "FLAT")) or (
        plan.stream == "e09" and oracle_state is not None
    ):
        raise ValueError("invalid oracle close state")
    return session, bars, parse_actions(plan, event["actions"], session), oracle_state
