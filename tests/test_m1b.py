import csv
import json
import os
import subprocess
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from scripts.m1a_inputs import Bar, Config, day, load_actions, load_sessions
from scripts.m1a_ledger import reconcile, simulate
from scripts.m1b import check_coverage, load_suspensions, normalize_prices

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("ETF_LAB_ROOT", ROOT.parent))
FIXTURE = LAB / "datasets" / "dev" / "m1b-adapter-v1"
CONFIG_PATH = ROOT / "config" / "m1b" / "synthetic.json"


@pytest.fixture
def raw():
    return json.loads((FIXTURE / "source.json").read_text(), parse_float=Decimal)


@pytest.fixture
def sessions():
    return load_sessions(FIXTURE / "sessions.csv", None)


@pytest.fixture
def config():
    return Config.parse(json.loads(CONFIG_PATH.read_text()))


def test_decimal_parsing_and_raw_prices(raw, sessions):
    exact = Decimal("10.123456789123456789")
    raw["data"][0]["open"] = json.loads(str(exact), parse_float=Decimal)
    normalized, bars = normalize_prices(raw, "0050", set(sessions))
    assert normalized[0]["symbol"] == "0050"
    assert normalized[0]["open"] == exact
    assert bars["0050", sessions[0]].open == exact
    assert normalized[2]["close"] == Decimal("6.5")
    assert ("0050", sessions[2]) not in bars


@pytest.mark.parametrize(
    ("problem", "message"),
    (
        ("duplicate", "duplicate"),
        ("order", "out-of-order"),
        ("outside", "outside calendar"),
        ("ohlc", "invalid OHLC"),
        ("nonfinite", "finite decimal"),
        ("volume", "nonnegative integer"),
        ("wrong_symbol", "wrong symbol"),
        ("numeric_symbol", "wrong symbol"),
        ("error", "status=403"),
        ("missing_data", "invalid FinMind success envelope"),
        ("missing_field", "missing required fields"),
    ),
)
def test_rejects_provider_problems(raw, sessions, problem, message):
    prices = raw["data"]
    if problem == "duplicate":
        prices.insert(1, prices[0].copy())
    elif problem == "order":
        prices.reverse()
    elif problem == "outside":
        prices[0]["date"] = "2026-01-04"
    elif problem == "ohlc":
        prices[0]["max"] = 0
    elif problem == "nonfinite":
        prices[0]["close"] = "NaN"
    elif problem == "volume":
        prices[0]["Trading_Volume"] = Decimal("0.5")
    elif problem == "wrong_symbol":
        prices[0]["stock_id"] = "50"
    elif problem == "numeric_symbol":
        prices[0]["stock_id"] = 50
    elif problem == "error":
        raw["status"] = 403
    elif problem == "missing_data":
        del raw["data"]
    else:
        del prices[0]["close"]

    with pytest.raises(ValueError, match=message):
        normalize_prices(raw, "0050", set(sessions))


def test_rejects_unexplained_gap_and_suspension_conflict(raw, sessions):
    _, bars = normalize_prices(raw, "0050", set(sessions))
    with pytest.raises(
        ValueError, match=r"unexplained missing bars \(1\): 0050 2026-01-07"
    ):
        check_coverage(sessions, bars, set(), "0050")
    with pytest.raises(ValueError, match="bar exists for documented suspension"):
        check_coverage(sessions, bars, set(sessions[:3]), "0050")


def test_suspension_resets_warmup_and_delays_fill(raw, sessions, config):
    calendar = set(sessions)
    _, bars = normalize_prices(raw, "0050", calendar)
    suspended = load_suspensions(FIXTURE / "suspensions.csv", "0050", calendar)
    assert suspended == {sessions[2]}
    actions = load_actions(FIXTURE / "actions.csv", calendar, {"0050"})
    after_fixture = day("2026-01-12")
    bars["0050", after_fixture] = Bar(Decimal(7), Decimal(7), True)
    config = replace(config, sma_window=2)
    daily, fills = simulate(
        [*sessions, after_fixture], bars, actions, config, dividends_before_open=False
    )
    b2 = [row for row in daily if row["strategy"] == "B2"]
    assert [row["close_signal"] for row in b2] == [0, 1, None, 0, 1, 0]
    assert b2[2]["open_available"] == 0
    assert [
        (fill["date"], fill["side"], fill["quantity"])
        for fill in fills
        if fill["strategy"] == "B2"
    ] == [("2026-01-12", "buy", 142)]


@pytest.mark.parametrize(
    ("legacy_convention", "availability", "quantity"),
    (
        (True, "", 90),
        (False, "", 80),
        (False, "2026-01-09T00:59:00+00:00", 90),
        (False, "2026-01-09T09:00:00+08:00", 80),
    ),
)
def test_dividend_payment_open_buying_power(
    sessions, config, legacy_convention, availability, quantity
):
    config = replace(config, sma_window=2)
    bars = {
        ("0050", session): Bar(Decimal(opening), Decimal(close), True)
        for session, (opening, close) in zip(
            sessions, [(10, 10), (10, 12), (10, 9), (8, 10), (10, 10)], strict=True
        )
    }
    output = ROOT / ".output"
    output.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output) as temp:
        path = Path(temp) / "actions.csv"
        path.write_text(
            "symbol,type,effective_date,payment_date,ratio,cash_per_share,payment_available_at\n"
            f"0050,dividend,2026-01-08,2026-01-09,,1,{availability}\n"
        )
        actions = load_actions(
            path, set(sessions), {"0050"}, allow_payment_availability=True
        )
    daily, fills = simulate(
        sessions, bars, actions, config, dividends_before_open=legacy_convention
    )
    reconcile(
        sessions,
        bars,
        actions,
        config,
        daily,
        fills,
        dividends_before_open=legacy_convention,
    )
    b2_fills = [fill for fill in fills if fill["strategy"] == "B2"]
    assert [(fill["date"], fill["side"], fill["quantity"]) for fill in b2_fills] == [
        ("2026-01-07", "buy", 100),
        ("2026-01-08", "sell", 100),
        ("2026-01-09", "buy", quantity),
    ]
    last = next(row for row in reversed(daily) if row["strategy"] == "B2")
    assert last["cash"] == 900 - quantity * 10 and last["nav"] == 900
    assert last["dividend_paid"] == 100
    if quantity == 90:
        close_only = {
            key: replace(action, available_before_open=False)
            for key, action in actions.items()
        }
        with pytest.raises(ValueError, match="unfunded open fill"):
            reconcile(
                sessions,
                bars,
                close_only,
                config,
                daily,
                fills,
                dividends_before_open=False,
            )


def test_offline_command_matches_oracle():
    oracle = json.loads((FIXTURE / "oracle.json").read_text())
    output = ROOT / ".output"
    output.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=output) as temporary:
        run = Path(temporary)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.m1b",
                "--source",
                str(FIXTURE / "source.json"),
                "--sessions",
                str(FIXTURE / "sessions.csv"),
                "--actions",
                str(FIXTURE / "actions.csv"),
                "--suspensions",
                str(FIXTURE / "suspensions.csv"),
                "--config",
                str(CONFIG_PATH),
                "--data-class",
                "synthetic",
                "--output",
                str(run),
            ],
            cwd=ROOT,
            check=True,
        )
        quality = json.loads((run / "data-quality.json").read_text())
        manifest = json.loads((run / "manifest.json").read_text())
        with (run / "daily-nav.csv").open(newline="") as stream:
            ledger = list(csv.DictReader(stream))
        with (run / "normalized" / "bars.csv").open(newline="") as stream:
            normalized = list(csv.DictReader(stream))

    for key, expected in oracle["expected_counts"].items():
        assert quality["counts"][key] == manifest["counts"][key] == expected
    assert manifest["data_class"] == "synthetic"
    assert manifest["cost_case"] == "zero_cost_synthetic"
    assert manifest["ledger_reconciliation"] == "passed"
    assert Decimal(manifest["config"]["starting_cash"]) == oracle["starting_cash"]
    assert manifest["config"]["sma_window"] == oracle["sma_window"]
    assert [row["symbol"] for row in normalized] == ["0050"] * 4
    assert [Decimal(row["close"]) for row in normalized] == [11, 12, Decimal("6.5"), 7]
    assert [Decimal(row["nav"]) for row in ledger if row["strategy"] == "B0"] == oracle[
        "zero_cost_b0_nav"
    ]
    b1 = [row for row in ledger if row["strategy"] == "B1"]
    assert [Decimal(row["nav"]) for row in b1] == oracle["zero_cost_b1_nav"]
    assert {
        field: Decimal(b1[-1][field]) for field in ("shares", "cash", "nav")
    } == oracle["zero_cost_b1_final"]
    assert b1[2]["stale_mark"] == "1"
    assert b1[3]["dividend_entitlement"] == "100"
    assert b1[4]["dividend_paid"] == "100"
