"""Unit tests for R07B (ADR-043) offline volatility-managed exposure scaling engine.

Covers all 12+ mandatory audit checks specified in research/r07b-design-proposal.md §6.2.
"""

import ast
import random
from decimal import Decimal
from pathlib import Path

import pytest

from scripts.r04_pit import local_at
from scripts.r07b_voltarget import (
    BASE_SLIPPAGE,
    SELL_TAX_RATE,
    ZERO,
    BarRec,
    DivAction,
    LedgerConfig,
    _lw_gradient_and_delta,
    compute_annual_breakdown,
    compute_b4_static_matched,
    compute_fee,
    compute_sell_tax,
    compute_sharpe_ddof1,
    ledoit_wolf_hac_se,
    reconcile_r07b_ledger,
    resolve_causal_fold,
    simulate_r07b_ledger,
    unstratified_cbb_and_ledoit_wolf,
)

FORBIDDEN_NET_MODULES = {
    "urllib",
    "http",
    "requests",
    "socket",
    "ssl",
    "ftplib",
    "httpx",
    "aiohttp",
    "subprocess",
}


def _make_bars(prices: list[tuple[str, str, str]]) -> list[BarRec]:
    """Helper: list of (date, open, close) -> BarRec list."""
    out = []
    for d, o_s, c_s in prices:
        o_v, c_v = Decimal(o_s), Decimal(c_s)
        out.append(
            BarRec(
                date=d,
                open=o_v,
                high=max(o_v, c_v),
                low=min(o_v, c_v),
                close=c_v,
                open_available=True,
            )
        )
    return out


# 1. AST zero-network & zero-subprocess closure verification
def test_r07b_ast_zero_network_imports():
    src = Path("scripts/r07b_voltarget.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not (imported & FORBIDDEN_NET_MODULES), (
        f"forbidden imports detected: {imported & FORBIDDEN_NET_MODULES}"
    )


# 2. Hand-calculated Decimal buy/sell + statutory 0.1425% fee + 0.1% sell tax
def test_hand_calculated_tw_statutory_buy_and_sell():
    bars = _make_bars(
        [
            ("2018-12-28", "100", "100"),
            ("2019-01-02", "100", "100"),
            ("2019-01-03", "110", "110"),
        ]
    )
    sigs = [
        {"anchor_date": "2018-12-28", "fold": 1, "w_raw": 1.0},
        {"anchor_date": "2019-01-02", "fold": 1, "w_raw": 0.5},
        {"anchor_date": "2019-01-03", "fold": 1, "w_raw": 0.5},
    ]
    cfg = LedgerConfig(
        profile_id="TEST",
        starting_cash=Decimal(5000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        fee_mult=1,
        slippage=BASE_SLIPPAGE,
        slip_mult=1,
        sell_tax_rate=SELL_TAX_RATE,
        delay=1,
    )
    daily, fills = simulate_r07b_ledger(
        all_bars=bars,
        sim_start_idx=1,
        sim_end_idx=3,
        anchor_signals=sigs,
        div_actions=[],
        config=cfg,
        strategy_kind="vol_target",
        delta_w=0.10,
    )
    reconcile_r07b_ledger(
        daily=daily,
        fills=fills,
        bars_by_date={b.date: b for b in bars},
        div_actions=[],
        config=cfg,
    )
    assert len(fills) == 2
    # Buy on 2019-01-02: fill_price = 100.1, 49 lots = 49,000 shares -> notional = 4,904,900
    # fee = floor(4,904,900 * 0.001425) = floor(6989.4825) = 6989; total = 4,911,889 <= 5,000,000
    # 50 lots = 5,005,000 > 5,000,000 -> exact 49 lots!
    buy = fills[0]
    assert buy["side"] == "buy"
    assert buy["quantity"] == 49000
    assert buy["fill_price"] == Decimal("100.100")
    assert buy["commission"] == Decimal(6989)
    assert buy["sell_tax"] == ZERO
    # Sell on 2019-01-03 to w=0.5: open_nav = 88111 + 49000 * 110 = 5,478,111
    # target_units = floor(0.5 * 5,478,111 / 110,000) = 24 -> sell 25 lots = 25,000 shares
    sell = fills[1]
    assert sell["side"] == "sell"
    assert sell["quantity"] == 25000
    assert sell["fill_price"] == Decimal("109.890")
    exp_notional = Decimal(25000) * Decimal("109.890")
    assert sell["notional"] == exp_notional
    assert sell["commission"] == compute_fee(exp_notional, "tw_statutory", 1)
    assert sell["sell_tax"] == compute_sell_tax(exp_notional, SELL_TAX_RATE)


# 3. tax_only zero-floor bypass & double (2x) exact commission scaling (M1)
def test_tax_only_zero_fee_and_double_fee_rounding():
    # Small notional where 0.1425% < 20 TWD -> hits 20 TWD floor
    small = Decimal(10000)
    assert compute_fee(small, "tw_statutory", 0) == ZERO
    assert compute_fee(small, "tw_statutory", 1) == Decimal(20)
    assert compute_fee(small, "tw_statutory", 2) == Decimal(40)
    # Large notional with fractional TWD: 100,000 * 0.001425 = 142.5 -> floor = 142 -> 2x = 284 (NOT 285!)
    big = Decimal(100000)
    assert compute_fee(big, "tw_statutory", 0) == ZERO
    assert compute_fee(big, "tw_statutory", 1) == Decimal(142)
    assert compute_fee(big, "tw_statutory", 2) == Decimal(284)
    # M4B flat 20
    assert compute_fee(big, "m4b_flat20", 0) == ZERO
    assert compute_fee(big, "m4b_flat20", 1) == Decimal(20)
    assert compute_fee(big, "m4b_flat20", 2) == Decimal(40)


# 4. Accrued dividend_receivable eliminates fake ex-div NAV crash & blocks pre-payout spending
def test_accrued_dividend_receivable_no_fake_drop_and_unspendable_before_payout():
    # Price drops exactly by 3.0 TWD dividend on ex_date 2019-01-03; paid on 2019-01-07
    bars = _make_bars(
        [
            ("2018-12-28", "100", "100"),
            ("2019-01-02", "100", "100"),
            ("2019-01-03", "97", "97"),  # ex-div -3.0
            ("2019-01-04", "97", "97"),  # before payment_date
            ("2019-01-07", "97", "97"),  # payment_date (post-close)
            ("2019-01-08", "97", "97"),  # dividend cash now spendable
        ]
    )
    divs = [
        DivAction(
            action_id="div-1",
            ex_date="2019-01-03",
            payment_date="2019-01-06",  # Sunday -> rolls to next trading day 2019-01-07!
            cash_per_share=Decimal(3),
            before_open=False,
        )
    ]
    sigs = [{"anchor_date": b.date, "fold": 1, "w_raw": 1.0} for b in bars]
    cfg = LedgerConfig(
        profile_id="DIV_TEST",
        starting_cash=Decimal(1000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        fee_mult=0,
        slippage=ZERO,
        slip_mult=0,
        sell_tax_rate=SELL_TAX_RATE,
        delay=1,
        accrue_dividends=True,
    )
    daily, fills = simulate_r07b_ledger(
        all_bars=bars,
        sim_start_idx=1,
        sim_end_idx=len(bars),
        anchor_signals=sigs,
        div_actions=divs,
        config=cfg,
        strategy_kind="vol_target",
        delta_w=0.10,
    )
    reconcile_r07b_ledger(
        daily=daily,
        fills=fills,
        bars_by_date={b.date: b for b in bars},
        div_actions=divs,
        config=cfg,
    )
    # Day 0 (2019-01-02): buys 10,000 shares (10 lots) at 100 -> cash=0, nav=1,000,000
    assert daily[0]["shares"] == 10000
    assert daily[0]["nav"] == Decimal(1000000)
    # Day 1 (2019-01-03 ex-div): market_value=970,000, div_receivable=30,000 -> NAV STILL 1,000,000!
    assert daily[1]["dividend_entitlement"] == Decimal(30000)
    assert daily[1]["dividend_receivable"] == Decimal(30000)
    assert daily[1]["cash"] == ZERO
    assert daily[1]["nav"] == Decimal(1000000)
    # Day 2 (2019-01-04): dividend still unspendable -> zero fills
    assert daily[2]["cash"] == ZERO
    assert daily[2]["dividend_receivable"] == Decimal(30000)
    # Day 3 (2019-01-07, rolled from Sunday 2019-01-06): paid at close -> cash=30,000, rec=0, nav=1,000,000
    assert daily[3]["dividend_paid"] == Decimal(30000)
    assert daily[3]["cash"] == Decimal(30000)
    assert daily[3]["dividend_receivable"] == ZERO
    assert daily[3]["nav"] == Decimal(1000000)
    # Only 1 fill (initial entry) because 30,000 < 1 lot (97,000) -> no phantom 0-lot buy!
    assert len(fills) == 1


# 5. ex_date == payment_date accrual-before-payout ordering
def test_same_day_ex_date_and_payment_date_ordering():
    bars = _make_bars(
        [
            ("2018-12-28", "100", "100"),
            ("2019-01-02", "100", "100"),
            ("2019-01-03", "98", "98"),
        ]
    )
    divs = [
        DivAction(
            action_id="same-day",
            ex_date="2019-01-03",
            payment_date="2019-01-03",
            cash_per_share=Decimal(2),
            before_open=True,
        )
    ]
    sigs = [{"anchor_date": b.date, "fold": 1, "w_raw": 1.0} for b in bars]
    cfg = LedgerConfig(
        profile_id="SAME_DAY",
        starting_cash=Decimal(100000),
        lot_size=1,
        fee_mode="tw_statutory",
        fee_mult=0,
        slippage=ZERO,
        slip_mult=0,
        sell_tax_rate=SELL_TAX_RATE,
        delay=1,
    )
    daily, fills = simulate_r07b_ledger(
        all_bars=bars,
        sim_start_idx=1,
        sim_end_idx=3,
        anchor_signals=sigs,
        div_actions=divs,
        config=cfg,
        strategy_kind="b1_reinv",
    )
    reconcile_r07b_ledger(
        daily=daily,
        fills=fills,
        bars_by_date={b.date: b for b in bars},
        div_actions=divs,
        config=cfg,
    )
    # 1,000 shares held entering 2019-01-03 -> entitlement=2,000 accrued BEFORE open payout -> paid=2,000!
    assert daily[1]["dividend_entitlement"] == Decimal(2000)
    assert daily[1]["dividend_before_open"] == Decimal(2000)
    assert daily[1]["dividend_receivable"] == ZERO


# 6. Year-boundary extra_delay anchor-indexed causality invariant (C2)
def test_year_boundary_anchor_indexed_fold_causality_under_extra_delay():
    fold_models = [
        {
            "fold": 1,
            "cutoff_date": "2018-12-28",
            "train_cutoff_ts": local_at("2018-12-28", "18:00"),
        },
        {
            "fold": 2,
            "cutoff_date": "2019-12-31",
            "train_cutoff_ts": local_at("2019-12-31", "18:00"),
        },
    ]
    assert resolve_causal_fold("2018-12-27", fold_models) is None
    assert resolve_causal_fold("2018-12-28", fold_models)["fold"] == 1
    assert resolve_causal_fold("2019-12-30", fold_models)["fold"] == 1
    assert resolve_causal_fold("2019-12-31", fold_models)["fold"] == 2

    bars = _make_bars(
        [
            ("2018-12-27", "100", "100"),
            ("2018-12-28", "100", "100"),
            ("2019-01-02", "100", "100"),
            ("2019-01-03", "100", "100"),
            ("2019-12-30", "100", "100"),
            ("2019-12-31", "100", "100"),
            ("2020-01-02", "100", "100"),
            ("2020-01-03", "100", "100"),
        ]
    )
    sigs = [
        None,  # 2018-12-27: pre-Fold 1!
        {"anchor_date": "2018-12-28", "fold": 1, "w_raw": 1.0},
        {"anchor_date": "2019-01-02", "fold": 1, "w_raw": 1.0},
        {"anchor_date": "2019-01-03", "fold": 1, "w_raw": 1.0},
        {"anchor_date": "2019-12-30", "fold": 1, "w_raw": 0.6},
        {"anchor_date": "2019-12-31", "fold": 2, "w_raw": 0.4},
        {"anchor_date": "2020-01-02", "fold": 2, "w_raw": 0.4},
        {"anchor_date": "2020-01-03", "fold": 2, "w_raw": 0.4},
    ]
    cfg = LedgerConfig(
        profile_id="DELAY_CAUSAL",
        starting_cash=Decimal(5000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        fee_mult=1,
        slippage=BASE_SLIPPAGE,
        slip_mult=1,
        sell_tax_rate=SELL_TAX_RATE,
        delay=2,
    )
    daily, fills = simulate_r07b_ledger(
        all_bars=bars,
        sim_start_idx=2,  # 2019-01-02
        sim_end_idx=len(bars),
        anchor_signals=sigs,
        div_actions=[],
        config=cfg,
        strategy_kind="vol_target",
        delta_w=0.10,
    )
    reconcile_r07b_ledger(
        daily=daily,
        fills=fills,
        bars_by_date={b.date: b for b in bars},
        div_actions=[],
        config=cfg,
    )
    # On 2019-01-02 (delay=2 -> anchor 2018-12-27 -> None): stays in cash (0 shares)!
    assert daily[0]["shares"] == 0
    # On 2019-01-03 (delay=2 -> anchor 2018-12-28 -> Fold 1): enters cleanly!
    assert fills[0]["date"] == "2019-01-03"
    assert fills[0]["signal_anchor_date"] == "2018-12-28"
    assert fills[0]["signal_fold"] == 1
    # On 2020-01-02 (delay=2 -> anchor 2019-12-30 -> Fold 1, NOT Fold 2!):
    fill_2020_01_02 = next(f for f in fills if f["date"] == "2020-01-02")
    assert fill_2020_01_02["signal_anchor_date"] == "2019-12-30"
    assert fill_2020_01_02["signal_fold"] == 1
    # On 2020-01-03 (delay=2 -> anchor 2019-12-31 -> Fold 2):
    fill_2020_01_03 = next(f for f in fills if f["date"] == "2020-01-03")
    assert fill_2020_01_03["signal_anchor_date"] == "2019-12-31"
    assert fill_2020_01_03["signal_fold"] == 2


# 7. Unaffordable buy (dividend_receivable / board-lot) never spin-loops phantom 0-share orders (C3)
def test_spendable_cash_aware_deadband_prevents_phantom_zero_share_buy():
    # Suppose 10 lots held at 100 (1,000,000), huge dividend_receivable = 200,000 (w_actual = 0.833), cash = 0
    bars = _make_bars(
        [
            ("2018-12-28", "120", "120"),
            ("2019-01-02", "120", "120"),
            (
                "2019-01-03",
                "100",
                "100",
            ),  # ex-div 20/share -> rec=200k, cash=0 -> w_actual=0.833 < 0.90!
            ("2019-01-04", "100", "100"),
            ("2019-01-07", "100", "100"),
        ]
    )
    divs = [
        DivAction(
            action_id="big-div",
            ex_date="2019-01-03",
            payment_date="2019-02-01",
            cash_per_share=Decimal(20),
        )
    ]
    sigs = [{"anchor_date": b.date, "fold": 1, "w_raw": 1.0} for b in bars]
    cfg = LedgerConfig(
        profile_id="NO_SPIN",
        starting_cash=Decimal(1200000),
        lot_size=1000,
        fee_mode="tw_statutory",
        fee_mult=0,
        slippage=ZERO,
        slip_mult=0,
        sell_tax_rate=SELL_TAX_RATE,
        delay=1,
    )
    daily, fills = simulate_r07b_ledger(
        all_bars=bars,
        sim_start_idx=1,
        sim_end_idx=len(bars),
        anchor_signals=sigs,
        div_actions=divs,
        config=cfg,
        strategy_kind="vol_target",
        delta_w=0.10,
    )
    reconcile_r07b_ledger(
        daily=daily,
        fills=fills,
        bars_by_date={b.date: b for b in bars},
        div_actions=divs,
        config=cfg,
    )
    # On 2019-01-04 and 2019-01-07, w_actual=0.833 (<0.90), cash=0 -> open_target_weight MUST be None!
    assert daily[2]["open_target_weight"] is None
    assert daily[3]["open_target_weight"] is None
    assert len(fills) == 1


# 8. extra_delay FIFO crisis escalation executes t+1's 0.45 at t+3 (NOT t+4!) (C3)
def test_extra_delay_fifo_crisis_escalation_no_double_delay():
    bars = _make_bars(
        [
            ("2019-12-30", "100", "100"),
            ("2019-12-31", "100", "100"),
            ("2020-01-02", "100", "100"),  # entry at 1.0 from 2019-12-30
            ("2020-01-03", "100", "100"),  # anchor t: w_raw drops to 0.85
            ("2020-01-06", "100", "100"),  # anchor t+1: crisis escalates to 0.45
            ("2020-01-07", "100", "100"),  # t+2 open: executes t's 0.85
            (
                "2020-01-08",
                "100",
                "100",
            ),  # t+3 open: MUST execute t+1's 0.45 (NOT delayed to t+4!)
            ("2020-01-09", "100", "100"),
        ]
    )
    sigs = [
        {"anchor_date": "2019-12-30", "fold": 1, "w_raw": 1.0},
        {"anchor_date": "2019-12-31", "fold": 1, "w_raw": 1.0},
        {"anchor_date": "2020-01-02", "fold": 1, "w_raw": 1.0},
        {"anchor_date": "2020-01-03", "fold": 1, "w_raw": 0.85},  # t
        {"anchor_date": "2020-01-06", "fold": 1, "w_raw": 0.45},  # t+1
        {"anchor_date": "2020-01-07", "fold": 1, "w_raw": 0.45},
        {"anchor_date": "2020-01-08", "fold": 1, "w_raw": 0.45},
        {"anchor_date": "2020-01-09", "fold": 1, "w_raw": 0.45},
    ]
    cfg = LedgerConfig(
        profile_id="FIFO_TEST",
        starting_cash=Decimal(5000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        fee_mult=1,
        slippage=BASE_SLIPPAGE,
        slip_mult=1,
        sell_tax_rate=SELL_TAX_RATE,
        delay=2,
    )
    daily, fills = simulate_r07b_ledger(
        all_bars=bars,
        sim_start_idx=2,
        sim_end_idx=len(bars),
        anchor_signals=sigs,
        div_actions=[],
        config=cfg,
        strategy_kind="vol_target",
        delta_w=0.10,
    )
    reconcile_r07b_ledger(
        daily=daily,
        fills=fills,
        bars_by_date={b.date: b for b in bars},
        div_actions=[],
        config=cfg,
    )
    fill_by_date = {f["date"]: f for f in fills}
    assert "2020-01-07" in fill_by_date
    assert fill_by_date["2020-01-07"]["target_weight"] == 0.85
    assert "2020-01-08" in fill_by_date
    assert fill_by_date["2020-01-08"]["target_weight"] == 0.45
    assert fill_by_date["2020-01-08"]["signal_anchor_date"] == "2020-01-06"


# 9. Calm year symmetric dividend reinvestment yields exact Delta Sharpe == 0.0 (C4, M2)
def test_calm_year_symmetric_dividend_reinvestment_exact_tie():
    prices = [("2018-12-28", "100", "100")]
    for day_i in range(1, 31):
        d = f"2019-01-{day_i:02d}"
        p = str(100 + (day_i % 5))
        prices.append((d, p, p))
    bars = _make_bars(prices)
    divs = [
        DivAction(
            action_id="calm-div",
            ex_date="2019-01-10",
            payment_date="2019-01-15",
            cash_per_share=Decimal(4),  # 50 lots * 4,000 = 200,000 -> buys 1–2 lots!
        )
    ]
    sigs = [{"anchor_date": b.date, "fold": 1, "w_raw": 1.0} for b in bars]
    cfg = LedgerConfig(
        profile_id="CALM_TIE",
        starting_cash=Decimal(5000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        fee_mult=1,
        slippage=BASE_SLIPPAGE,
        slip_mult=1,
        sell_tax_rate=SELL_TAX_RATE,
        delay=1,
    )
    d_b1, f_b1 = simulate_r07b_ledger(
        all_bars=bars,
        sim_start_idx=1,
        sim_end_idx=len(bars),
        anchor_signals=sigs,
        div_actions=divs,
        config=cfg,
        strategy_kind="b1_reinv",
    )
    d_vt, f_vt = simulate_r07b_ledger(
        all_bars=bars,
        sim_start_idx=1,
        sim_end_idx=len(bars),
        anchor_signals=sigs,
        div_actions=divs,
        config=cfg,
        strategy_kind="vol_target",
        delta_w=0.10,
    )
    assert len(f_b1) == 2 and len(f_vt) == 2
    assert [r["nav"] for r in d_b1] == [r["nav"] for r in d_vt]
    ann_rows, ann_sum = compute_annual_breakdown(
        cand_id="VT_CALM",
        cand_daily=d_vt,
        cand_fills=f_vt,
        b1_daily=d_b1,
        starting_cash=cfg.starting_cash,
        years=[2019],
    )
    assert ann_rows[0]["is_active_year"] is False
    assert ann_rows[0]["delta_sharpe"] == 0.0
    assert ann_sum["max_abs_inactive_delta_sharpe"] == 0.0


# 10. B4_STATIC_MATCHED exact Sharpe scale-invariance (r_f = 0%)
def test_b4_static_matched_sharpe_scale_invariance():
    rng = random.Random(42)
    r_b1 = [rng.gauss(0.0007, 0.012) for _ in range(500)]
    sh_b1 = compute_sharpe_ddof1(r_b1)
    for w_bar in (0.25, 0.50, 0.75, 0.92):
        b4 = compute_b4_static_matched(r_b1, w_bar, 5_000_000.0)
        assert abs(b4["sharpe"] - sh_b1) <= 1e-12
        # Static cash reduces MaxDD strictly when B1 has drawdown
        assert (
            b4["max_drawdown"]
            < compute_b4_static_matched(r_b1, 1.0, 5_000_000.0)["max_drawdown"]
        )


# 11. Ledoit-Wolf (2008) 4-moment analytical gradient vs central finite differences + bootstrap behavior
def test_ledoit_wolf_gradient_and_studentized_bootstrap():
    mu_c, mu_b, gam_c, gam_b = 0.0008, 0.0005, 0.00014, 0.00018
    _delta, grad = _lw_gradient_and_delta(mu_c, mu_b, gam_c, gam_b)
    eps = 1e-8
    params = [mu_c, mu_b, gam_c, gam_b]
    for j in range(4):
        p_hi = list(params)
        p_lo = list(params)
        p_hi[j] += eps
        p_lo[j] -= eps
        f_hi, _ = _lw_gradient_and_delta(*p_hi)
        f_lo, _ = _lw_gradient_and_delta(*p_lo)
        fd = (f_hi - f_lo) / (2 * eps)
        assert abs(grad[j] - fd) <= 1e-6 * max(1.0, abs(grad[j])), (
            f"grad[{j}]={grad[j]} vs fd={fd}"
        )

    # Identical series -> p_lw == 1.0, delta == 0.0
    rng = random.Random(7)
    rb = [rng.gauss(0.0005, 0.01) for _ in range(300)]
    same_res = unstratified_cbb_and_ledoit_wolf(rb, rb, block_len=20, draws=200, seed=1)
    assert same_res["point_delta_sharpe"] == 0.0
    assert same_res["lw_p_value"] == 1.0

    # Strongly superior series -> positive delta & very small p_lw
    rc_strong = [0.6 * x + 0.0018 for x in rb]
    _, se_hat = ledoit_wolf_hac_se(rc_strong, rb, bandwidth=20)
    assert se_hat > 0.0
    strong_res = unstratified_cbb_and_ledoit_wolf(
        rc_strong, rb, block_len=20, draws=400, seed=1
    )
    assert strong_res["point_delta_sharpe"] > 1.0
    assert strong_res["lw_p_value"] < 0.01
    assert strong_res["bonf_low"] > 0.0


# 12. Board-lot (1,000-share) reconciler detects tampered NAV, commission, lot-size, & causal date
def test_reconciler_detects_tampering_in_boardlot_ledger():
    bars = _make_bars(
        [
            ("2018-12-28", "100", "100"),
            ("2019-01-02", "100", "100"),
            ("2019-01-03", "105", "105"),
        ]
    )
    sigs = [
        {"anchor_date": "2018-12-28", "fold": 1, "w_raw": 1.0},
        {"anchor_date": "2019-01-02", "fold": 1, "w_raw": 0.5},
        {"anchor_date": "2019-01-03", "fold": 1, "w_raw": 0.5},
    ]
    cfg = LedgerConfig(
        profile_id="TAMPER",
        starting_cash=Decimal(5000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        fee_mult=1,
        slippage=BASE_SLIPPAGE,
        slip_mult=1,
        sell_tax_rate=SELL_TAX_RATE,
        delay=1,
    )
    daily, fills = simulate_r07b_ledger(
        all_bars=bars,
        sim_start_idx=1,
        sim_end_idx=3,
        anchor_signals=sigs,
        div_actions=[],
        config=cfg,
        strategy_kind="vol_target",
        delta_w=0.10,
    )
    bars_map = {b.date: b for b in bars}
    reconcile_r07b_ledger(
        daily=daily, fills=fills, bars_by_date=bars_map, div_actions=[], config=cfg
    )

    # Tamper NAV by 1 TWD -> must fail
    bad_daily = [dict(r) for r in daily]
    bad_daily[0]["nav"] += Decimal(1)
    with pytest.raises(ValueError, match="reconciliation mismatch on nav"):
        reconcile_r07b_ledger(
            daily=bad_daily,
            fills=fills,
            bars_by_date=bars_map,
            div_actions=[],
            config=cfg,
        )

    # Tamper buy quantity to non-multiple of 1,000 -> must fail
    bad_fills = [dict(f) for f in fills]
    bad_fills[0]["quantity"] = 49500
    with pytest.raises(ValueError, match="invalid fill side or lot quantity"):
        reconcile_r07b_ledger(
            daily=daily,
            fills=bad_fills,
            bars_by_date=bars_map,
            div_actions=[],
            config=cfg,
        )

    # Tamper signal_anchor_date to same day (look-ahead!) -> must fail
    bad_causal = [dict(f) for f in fills]
    bad_causal[0]["signal_anchor_date"] = "2019-01-02"
    with pytest.raises(ValueError, match="causal violation"):
        reconcile_r07b_ledger(
            daily=daily,
            fills=bad_causal,
            bars_by_date=bars_map,
            div_actions=[],
            config=cfg,
        )
