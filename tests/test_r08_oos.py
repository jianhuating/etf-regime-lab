"""Dedicated unit tests for R08-OOS (ADR-044): 1-for-4 split continuity & 2024 freeze."""

from __future__ import annotations

import ast
import gzip
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from scripts.r04_pit import local_at
from scripts.r04_stage_b import compute_targets
from scripts.r07_endogenous import (
    _build_fold_masks_with_cutoff,
    compute_r07_features,
)
from scripts.r07b_voltarget import (
    BASE_SLIPPAGE,
    SELL_TAX_RATE,
    ZERO,
    BarRec,
    DivAction,
    LedgerConfig,
    compute_model_v0_signals,
)
from scripts.r08_oos_eval import (
    SplitAction,
    _write_csv_gz_deterministic,
    build_forward_split_adjusted_series,
    reconcile_r08_ledger,
    simulate_r08_ledger,
)


def _synthetic_sessions(n: int, start: str = "2024-09-01") -> list[str]:
    d = date.fromisoformat(start)
    out = []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def test_r08_ast_zero_network_and_subprocess_imports():
    forbidden = {
        "urllib",
        "http",
        "requests",
        "httpx",
        "aiohttp",
        "socket",
        "ssl",
        "subprocess",
        "ftplib",
        "ftps",
    }
    eval_path = Path("scripts/r08_oos_eval.py")
    tree = ast.parse(eval_path.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_pkg = alias.name.split(".")[0]
                if root_pkg in forbidden:
                    found.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            root_pkg = node.module.split(".")[0]
            if root_pkg in forbidden:
                found.add(node.module)
    assert not found, (
        f"Forbidden network/subprocess imports in r08_oos_eval.py: {found}"
    )


def test_forward_split_adjusted_series_preserves_prefix_and_continuity():
    bars = [
        {
            "date": "2024-12-31",
            "open": "195.0",
            "high": "196.0",
            "low": "194.0",
            "close": "195.5",
        },
        {
            "date": "2025-06-10",
            "open": "188.0",
            "high": "189.0",
            "low": "187.5",
            "close": "188.65",
        },
        {
            "date": "2025-06-18",
            "open": "47.50",
            "high": "48.00",
            "low": "47.10",
            "close": "47.60",
        },
    ]
    actions = [
        {
            "action_id": "div-pre",
            "effective_ex_date": "2025-01-17",
            "payment_date": "2025-02-20",
            "gross_cash": "2.7",
        },
        {
            "action_id": "div-post",
            "effective_ex_date": "2025-07-21",
            "payment_date": "2025-08-08",
            "gross_cash": "0.36",
        },
    ]
    splits = [SplitAction("0050-split-2025-06-18", "2025-06-18", 4)]
    adj_bars, adj_actions = build_forward_split_adjusted_series(bars, actions, splits)

    # Pre-split bars & actions untouched
    assert adj_bars[:2] == bars[:2]
    assert adj_actions[0]["gross_cash"] == "2.7"
    # Post-split bar & dividend scaled exact 4x
    assert Decimal(adj_bars[2]["open"]) == Decimal("190.00")
    assert Decimal(adj_bars[2]["close"]) == Decimal("190.40")
    assert Decimal(adj_actions[1]["gross_cash"]) == Decimal("1.44")


def test_split_adjusted_features_and_model_v0_continuity():
    sessions = _synthetic_sessions(140)
    split_day = sessions[130]
    raw_bars = []
    for idx, d in enumerate(sessions):
        px = 200.0 if idx < 130 else 50.0
        raw_bars.append(
            {
                "symbol": "0050",
                "date": d,
                "open": f"{px:.2f}",
                "high": f"{px:.2f}",
                "low": f"{px:.2f}",
                "close": f"{px:.2f}",
            }
        )
    splits = [SplitAction("split-1for4", split_day, 4)]
    adj_bars, _ = build_forward_split_adjusted_series(raw_bars, [], splits)
    feats = compute_r07_features(adj_bars)
    v0 = compute_model_v0_signals(adj_bars)

    assert feats[130]["RV20"] == pytest.approx(0.0, abs=1e-12)
    assert feats[130]["RS20"] == pytest.approx(0.0, abs=1e-12)
    assert feats[130]["DD_60"] == pytest.approx(0.0, abs=1e-12)
    assert feats[130]["TREND_120"] == pytest.approx(0.0, abs=1e-12)
    assert v0[130] == 0.0


def test_cross_split_h20_economic_return_equivalence():
    sessions = _synthetic_sessions(95)
    split_day = sessions[70]
    ex_day = sessions[75]
    pay_day = sessions[82]
    raw_bars = []
    for idx, d in enumerate(sessions):
        px = Decimal(200) if idx < 70 else Decimal(50)
        if idx >= 75:
            px = Decimal("49.0")
        raw_bars.append(
            {
                "symbol": "0050",
                "date": d,
                "open": str(px),
                "high": str(px),
                "low": str(px),
                "close": str(px),
            }
        )
    actions = [
        {
            "action_id": f"0050-div-{ex_day}",
            "effective_ex_date": ex_day,
            "payment_date": pay_day,
            "gross_cash": "1.0",
            "C1": "True",
            "C2": "True",
            "C3": "True",
            "C4": "False",
        }
    ]
    vintage = {f"0050-div-{ex_day}": f"{pay_day}T18:00:00+08:00"}
    splits = [SplitAction("split-4x", split_day, 4)]
    adj_bars, adj_actions = build_forward_split_adjusted_series(
        raw_bars, actions, splits
    )
    targets = compute_targets(adj_bars, adj_actions, vintage, horizon=20)

    # Anchor at idx=65 -> entry idx=66 (pre-split 200), exit idx=86 (post-split 49 + 1.0 div)
    # 1 pre-split share -> 4 post-split shares: ending value = 4 * (49 + 1) = 200 -> 0.0 return!
    tgt = targets[65]
    assert tgt is not None
    assert tgt["entry_date"] < split_day < ex_day < tgt["exit_date"]
    assert tgt["economic_return"] == pytest.approx(0.0, abs=1e-12)
    assert tgt["price_return"] == pytest.approx((4 * 49.0) / 200.0 - 1.0, abs=1e-12)


def test_ledger_split_day_continuity_no_spurious_trade():
    sessions = _synthetic_sessions(6, start="2025-06-09")
    split_day = sessions[2]
    bars = [
        BarRec(
            date=d,
            open=Decimal(200) if i < 2 else Decimal(50),
            high=Decimal(200) if i < 2 else Decimal(50),
            low=Decimal(200) if i < 2 else Decimal(50),
            close=Decimal(200) if i < 2 else Decimal(50),
            open_available=True,
        )
        for i, d in enumerate(sessions)
    ]
    splits = [SplitAction("0050-split", split_day, 4)]
    sigs = [{"anchor_date": b.date, "fold": 0, "w_raw": 1.0} for b in bars]
    cfg = LedgerConfig(
        profile_id="TEST_SPLIT",
        starting_cash=Decimal(1000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        fee_mult=0,
        slippage=BASE_SLIPPAGE,
        slip_mult=0,
        sell_tax_rate=SELL_TAX_RATE,
        delay=1,
        accrue_dividends=True,
    )
    daily, fills = simulate_r08_ledger(
        all_bars=bars,
        sim_start_idx=1,
        sim_end_idx=len(bars),
        anchor_signals=sigs,
        div_actions=[],
        splits=splits,
        config=cfg,
        strategy_kind="vol_target",
    )
    reconcile_r08_ledger(
        daily=daily,
        fills=fills,
        bars_by_date={b.date: b for b in bars},
        div_actions=[],
        splits=splits,
        config=cfg,
    )
    # Entered 5,000 shares @200 on sessions[1]; quadruples to 20,000 shares @50 on split_day
    assert len(fills) == 1
    assert fills[0]["date"] == sessions[1]
    assert daily[0]["shares"] == 5000
    assert daily[1]["date"] == split_day
    assert daily[1]["split_ratio"] == 4
    assert daily[1]["shares"] == 20000
    assert daily[1]["nav"] == Decimal(1000000)


def test_ledger_split_partial_weight_uses_prior_close_div_4_without_fake_4x_nav():
    sessions = _synthetic_sessions(5, start="2025-06-09")
    split_day = sessions[2]
    bars = [
        BarRec(
            date=d,
            open=Decimal(200) if i < 2 else Decimal(50),
            high=Decimal(200) if i < 2 else Decimal(50),
            low=Decimal(200) if i < 2 else Decimal(50),
            close=Decimal(200) if i < 2 else Decimal(50),
            open_available=True,
        )
        for i, d in enumerate(sessions)
    ]
    splits = [SplitAction("0050-split", split_day, 4)]
    # Signal 0.60 at entry; on anchor=sessions[1] (prior to split_day), jump to 0.72 (+0.12 >= 0.10)
    # Wait: entering sessions[1] buy 3,000 shares @200 (600k MV + 400k cash = 1M NAV, actual_w=0.60).
    # On split_day open, prior_w_actual MUST stay 0.60 (not 2.40!), so target w=0.72 buys 2,000 post-split shares!
    sigs = [
        {"anchor_date": sessions[0], "fold": 0, "w_raw": 0.60},
        {"anchor_date": sessions[1], "fold": 0, "w_raw": 0.72},
        {"anchor_date": sessions[2], "fold": 0, "w_raw": 0.72},
        {"anchor_date": sessions[3], "fold": 0, "w_raw": 0.72},
        {"anchor_date": sessions[4], "fold": 0, "w_raw": 0.72},
    ]
    cfg = LedgerConfig(
        profile_id="TEST_PARTIAL_SPLIT",
        starting_cash=Decimal(1000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        fee_mult=0,
        slippage=BASE_SLIPPAGE,
        slip_mult=0,
        sell_tax_rate=SELL_TAX_RATE,
        delay=1,
        accrue_dividends=True,
    )
    daily, fills = simulate_r08_ledger(
        all_bars=bars,
        sim_start_idx=1,
        sim_end_idx=len(bars),
        anchor_signals=sigs,
        div_actions=[],
        splits=splits,
        config=cfg,
        strategy_kind="vol_target",
    )
    reconcile_r08_ledger(
        daily=daily,
        fills=fills,
        bars_by_date={b.date: b for b in bars},
        div_actions=[],
        splits=splits,
        config=cfg,
    )
    assert len(fills) == 2
    assert fills[1]["date"] == split_day
    assert fills[1]["side"] == "buy"
    assert fills[1]["quantity"] == 2000
    assert daily[1]["shares"] == 14000  # 3000*4 + 2000 = 14000 shares * 50 = 700,000 MV
    assert daily[1]["cash"] == Decimal(300000)


def test_ledger_exdiv_accrual_and_payment_gating_on_post_split_shares():
    sessions = _synthetic_sessions(6, start="2025-07-17")
    ex_day = sessions[2]
    pay_day = sessions[4]
    bars = [
        BarRec(
            date=d,
            open=Decimal(50),
            high=Decimal(50),
            low=Decimal(50),
            close=Decimal(50),
            open_available=True,
        )
        for d in sessions
    ]
    divs = [DivAction("div-post", ex_day, pay_day, Decimal("1.0"), before_open=False)]
    sigs = [{"anchor_date": d, "fold": 0, "w_raw": 1.0} for d in sessions]
    cfg = LedgerConfig(
        profile_id="TEST_DIV",
        starting_cash=Decimal(100000),
        lot_size=1000,
        fee_mode="tw_statutory",
        fee_mult=0,
        slippage=BASE_SLIPPAGE,
        slip_mult=0,
        sell_tax_rate=SELL_TAX_RATE,
        delay=1,
        accrue_dividends=True,
    )
    daily, fills = simulate_r08_ledger(
        all_bars=bars,
        sim_start_idx=1,
        sim_end_idx=len(bars),
        anchor_signals=sigs,
        div_actions=divs,
        splits=[],
        config=cfg,
        strategy_kind="b1_reinv",
    )
    # Day 1 enters 2,000 shares (cash=0). Ex_day accrues 2,000 TWD receivable.
    # Spendable cash remains 0 until pay_day close -> reinvestment happens on sessions[5]!
    ex_row = next(r for r in daily if r["date"] == ex_day)
    pay_row = next(r for r in daily if r["date"] == pay_day)
    assert ex_row["dividend_entitlement"] == Decimal(2000)
    assert ex_row["dividend_receivable"] == Decimal(2000)
    assert ex_row["cash"] == ZERO
    assert pay_row["dividend_paid"] == Decimal(2000)
    assert pay_row["dividend_receivable"] == ZERO
    assert pay_row["cash"] == Decimal(2000)
    assert len(fills) == 1  # 2000 cash < 50*1000=50,000 min 1 lot, so cannot reinvest


def test_reconcile_r08_ledger_detects_split_and_causal_tampering():
    sessions = _synthetic_sessions(5, start="2025-06-09")
    split_day = sessions[2]
    bars = [
        BarRec(
            date=d,
            open=Decimal(200) if i < 2 else Decimal(50),
            high=Decimal(200) if i < 2 else Decimal(50),
            low=Decimal(200) if i < 2 else Decimal(50),
            close=Decimal(200) if i < 2 else Decimal(50),
            open_available=True,
        )
        for i, d in enumerate(sessions)
    ]
    splits = [SplitAction("0050-split", split_day, 4)]
    sigs = [{"anchor_date": b.date, "fold": 0, "w_raw": 1.0} for b in bars]
    cfg = LedgerConfig(
        profile_id="TEST_TAMPER",
        starting_cash=Decimal(1000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        fee_mult=1,
        slippage=BASE_SLIPPAGE,
        slip_mult=1,
        sell_tax_rate=SELL_TAX_RATE,
        delay=1,
        accrue_dividends=True,
    )
    daily, fills = simulate_r08_ledger(
        all_bars=bars,
        sim_start_idx=1,
        sim_end_idx=len(bars),
        anchor_signals=sigs,
        div_actions=[],
        splits=splits,
        config=cfg,
        strategy_kind="b1_reinv",
    )

    bad_daily = [dict(r) for r in daily]
    bad_daily[1]["shares"] = 4000
    with pytest.raises(ValueError, match="ledger reconciliation mismatch"):
        reconcile_r08_ledger(
            daily=bad_daily,
            fills=fills,
            bars_by_date={b.date: b for b in bars},
            div_actions=[],
            splits=splits,
            config=cfg,
        )

    bad_fills = [dict(f) for f in fills]
    bad_fills[0]["signal_anchor_date"] = bad_fills[0]["date"]
    with pytest.raises(ValueError, match="causal violation"):
        reconcile_r08_ledger(
            daily=daily,
            fills=bad_fills,
            bars_by_date={b.date: b for b in bars},
            div_actions=[],
            splits=splits,
            config=cfg,
        )


def test_strict_2024_freeze_cutoff_rejects_leakage():
    sessions = _synthetic_sessions(400, start="2024-01-02")
    bars = [
        {"date": d, "open": "150", "high": "151", "low": "149", "close": "150"}
        for d in sessions
    ]
    targets = []
    for idx, d in enumerate(sessions):
        if idx + 21 >= len(sessions):
            targets.append(None)
        else:
            exit_d = sessions[idx + 21]
            targets.append(
                {
                    "anchor_date": d,
                    "entry_date": sessions[idx + 1],
                    "exit_date": exit_d,
                    "observation_end_ts": local_at(exit_d, "09:00"),
                    "event_avails": [],
                }
            )
    masks = _build_fold_masks_with_cutoff(
        bars, targets, sessions[0], [("2025-01-01", "2026-01-01")], "economic"
    )
    _, _, _, cutoff_idx, train_idxs, val_idxs = masks[0]
    assert bars[cutoff_idx]["date"] <= "2024-12-31"
    assert all(targets[i]["exit_date"] < "2025-01-01" for i in train_idxs)
    assert all(targets[i]["anchor_date"] >= "2025-01-01" for i in val_idxs)


def test_deterministic_gzip_writer_mtime_zero(tmp_path):
    rows = [{"a": 1, "b": "x"}, {"a": 2, "b": "y"}]
    _write_csv_gz_deterministic(tmp_path, "out1.csv.gz", rows)
    _write_csv_gz_deterministic(tmp_path, "out2.csv.gz", rows)
    b1 = (tmp_path / "out1.csv.gz").read_bytes()
    b2 = (tmp_path / "out2.csv.gz").read_bytes()
    assert b1 == b2
    # Bytes 4..8 in gzip header store little-endian uint32 mtime
    assert int.from_bytes(b1[4:8], "little") == 0
    with gzip.open(tmp_path / "out1.csv.gz", "rt", encoding="utf-8") as f:
        text = f.read()
    assert "a,b\n1,x\n2,y\n" == text
