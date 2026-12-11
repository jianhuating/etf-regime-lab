"""Unit tests for R06-B (ADR-041) offline orthogonal external-factor verification."""

import ast
import math
from pathlib import Path

import pytest

from scripts.r06b_external import (
    black76_price,
    compute_r06b_features,
    compute_synthetic_forward_and_iv,
    contract_expires_today_causal,
    invert_black76_iv,
    parse_bfi82u_finmind_payload,
    parse_taifex_fut_csv_text,
    parse_taifex_opt_csv_text,
    parse_twse_bfi82u_payload,
    preannounced_monthly_expiry,
)


def test_r06b_external_has_zero_network_imports():
    """Stage 2 offline script must have zero network module imports."""
    src = Path("scripts/r06b_external.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden = {"urllib", "http", "requests", "socket", "ssl", "httpx", "aiohttp"}
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    assert found.isdisjoint(forbidden), f"Network imports found: {found & forbidden}"


def test_bfi82u_parser_excludes_foreign_dealer_self_double_count_and_fails_closed():
    """TWSE BFI82U total must equal Foreign + Trust + Dealer_self + Dealer_Hedging (excl. FDS)."""
    valid_twse = {
        "stat": "OK",
        "data": [
            ["自營商(自行買賣)", "1,000", "400", "600"],
            ["自營商(避險)", "2,000", "1,500", "500"],
            ["投信", "3,000", "1,000", "2,000"],
            ["外資及陸資(不含外資自營商)", "10,000", "8,000", "2,000"],
            ["外資自營商", "500", "300", "200"],
            ["合計", "16,000", "10,900", "5,100"],
        ],
    }
    parsed = parse_twse_bfi82u_payload(valid_twse)
    assert parsed["Foreign_Dealer_Self"] == (500, 300, 200)
    assert parsed["total"] == (16000, 10900, 5100)

    # Double-counting Foreign_Dealer_Self into total must fail closed
    bad_double_count = {
        "stat": "OK",
        "data": [
            ["自營商(自行買賣)", "1,000", "400", "600"],
            ["自營商(避險)", "2,000", "1,500", "500"],
            ["投信", "3,000", "1,000", "2,000"],
            ["外資及陸資(不含外資自營商)", "10,000", "8,000", "2,000"],
            ["外資自營商", "500", "300", "200"],
            ["合計", "16,500", "11,200", "5,300"],
        ],
    }
    with pytest.raises(ValueError, match="double-count"):
        parse_twse_bfi82u_payload(bad_double_count)

    # Negative buy/sell or duplicates in FinMind payload must fail closed
    with pytest.raises(ValueError, match="negative BFI82U"):
        parse_bfi82u_finmind_payload(
            [{"date": "2020-01-02", "name": "Foreign_Investor", "buy": -1, "sell": 10}]
        )
    with pytest.raises(ValueError, match="duplicate BFI82U"):
        parse_bfi82u_finmind_payload(
            [
                {
                    "date": "2020-01-02",
                    "name": "Foreign_Investor",
                    "buy": 10,
                    "sell": 5,
                },
                {
                    "date": "2020-01-02",
                    "name": "Foreign_Investor",
                    "buy": 10,
                    "sell": 5,
                },
            ]
        )


def test_taifex_parsers_filter_regular_session_and_exclude_spreads():
    """Verify multi-era headers, zero after-hours leakage, spread exclusion, and causal expiry."""
    fut_csv = (
        "交易日期,契約,到期月份(週別),開盤價,最高價,最低價,收盤價,漲跌價,漲跌%,成交量,結算價,未沖銷契約數,交易時段\n"
        "2024/01/02,TX ,202401  ,17838,17920,17751,17798,-72,-0.40%,82827,17800,103404,一般\n"
        "2024/01/02,TX ,202401  ,17871,17878,17766,17826,-44,-0.25%,33681,-,-,盤後\n"
        "2024/01/02,TX ,202401/202402,10,10,10,10,0,0%,100,-,0,一般\n"
        "2024/01/02,MTX,202401  ,17838,17920,17751,17798,-72,-0.40%,100,17800,50,一般\n"
    )
    out_tx: dict = {}
    out_last: dict = {}
    kept, dropped = parse_taifex_fut_csv_text(
        fut_csv, min_date="2024-01-01", out_tx=out_tx, out_last_date=out_last
    )
    assert kept == 1
    assert dropped == 1
    assert out_tx == {("2024-01-02", "202401"): (17800.0, 17798.0)}

    # Missing 交易時段 on >= 2017-05-15 must fail closed
    bad_fut = (
        "交易日期,契約,到期月份(週別),開盤價,最高價,最低價,收盤價,結算價\n"
        "2018/01/02,TX,201801,10600,10700,10550,10680,10680\n"
    )
    with pytest.raises(ValueError, match="missing 交易時段"):
        parse_taifex_fut_csv_text(bad_fut, out_tx={}, out_last_date={})

    # Options: verify expiring-today weekly (202401W1 on Wed 2024-01-03) excluded from OI
    opt_csv = (
        "交易日期,契約,到期月份(週別),履約價,買賣權,開盤價,最高價,最低價,收盤價,成交量,結算價,未沖銷契約數,交易時段\n"
        "2024/01/03,TXO,202401W1,17600,賣權,10,20,5,10,100,10,5000,一般\n"
        "2024/01/03,TXO,202401  ,17600,賣權,100,120,90,110,500,110,800,一般\n"
        "2024/01/03,TXO,202401  ,17600,買權,120,130,100,115,500,115,700,一般\n"
        "2024/01/03,TXO,202401  ,17600,買權,120,130,100,115,500,-,-,盤後\n"
        "2024/01/03,TXO,202401/202402,17600,買權,10,10,10,10,5,10,999,一般\n"
    )
    out_oi: dict = {}
    out_mo: dict = {}
    out_yl: dict = {}
    k_opt, ah_opt = parse_taifex_opt_csv_text(
        opt_csv,
        min_date="2024-01-01",
        prev_trading_by_date={"2024-01-03": "2024-01-02"},
        out_oi=out_oi,
        out_monthly=out_mo,
        out_ym_last=out_yl,
    )
    assert k_opt == 3
    assert ah_opt == 1
    # 202401W1 expired on 2024-01-03 -> 5000 excluded; only 202401 (800 put, 700 call) remains!
    assert out_oi["2024-01-03"] == [800, 700, 800, 700]


def test_black76_synthetic_forward_exact_inversion_and_fail_closed_guards():
    """Synthetic forward F_syn recovers exact true forward & IV even when futures are absent."""
    true_f = 19540.0
    true_sigma = 0.285
    t_yr = 21.0 / 365.0
    strikes = {}
    for k in (19400.0, 19500.0, 19600.0, 19700.0):
        c_p = black76_price(true_f, k, t_yr, true_sigma, is_call=True)
        p_p = black76_price(true_f, k, t_yr, true_sigma, is_call=False)
        strikes[k] = (c_p, p_p, c_p, p_p)

    res = compute_synthetic_forward_and_iv(strikes, t_yr)
    assert abs(res["f_syn"] - true_f) <= 1e-9
    assert abs(res["iv_avg"] - true_sigma) <= 1e-8
    assert res["iv_pc_diff"] <= 1e-8
    assert not res["used_fallback"]

    # Bracket violation must fail closed (never silently saturate at 1e-4 or 5.0)
    with pytest.raises(ValueError, match="bracket violation"):
        invert_black76_iv(10000.0, 10000.0, 0.1, 9999.0, is_call=True)
    with pytest.raises(ValueError, match="bracket violation"):
        invert_black76_iv(10000.0, 10000.0, 0.1, 1e-9, is_call=True)

    # Strike proximity violation (> 3% away from F_syn) must fail closed
    far_strikes = {
        19500.0: (
            black76_price(true_f, 19500.0, t_yr, true_sigma, is_call=True),
            black76_price(true_f, 19500.0, t_yr, true_sigma, is_call=False),
            None,
            None,
        ),
        20500.0: (
            black76_price(true_f, 20500.0, t_yr, true_sigma, is_call=True),
            None,
            None,
            None,
        ),
    }
    # Remove Call at 19500? Wait: keep both at 19500 for F_syn, test strike > 3% away:
    far_only = {
        18000.0: (
            1540.0,
            0.5,
            None,
            None,
        ),  # K* gives F_syn=19539.5, K_put=18000 (7.9% away!)
        21000.0: (0.5, 1460.5, None, None),
    }
    with pytest.raises(ValueError, match="ATM strike too far"):
        compute_synthetic_forward_and_iv(far_only, t_yr)
    assert far_strikes  # silence unused check


def test_holiday_expiry_override_and_causal_typhoon_expiry():
    """Verify 202301 CNY shift and strictly causal typhoon postponement."""
    assert preannounced_monthly_expiry("202301") == "2023-01-30"
    assert preannounced_monthly_expiry("202401") == "2024-01-17"
    # Gaemi typhoon closed market 2024-07-24..25; 202407W4 (raw Wed 2024-07-24) expired on 2024-07-26
    assert not contract_expires_today_causal("202407W4", "2024-07-23", "2024-07-22")
    assert contract_expires_today_causal("202407W4", "2024-07-26", "2024-07-23")
    assert not contract_expires_today_causal("202407W4", "2024-07-29", "2024-07-26")


def test_r06b_features_strict_t_minus_1_bfi82u_causality():
    """Mutating day-i BFI82U must NOT alter day-i DC1 primary features (strict t-1 lag)."""
    n = 130
    bars = []
    bfi_base = {}
    deriv = {}
    taiex = {}
    for i in range(n):
        d = f"2020-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}"
        px = 100.0 + 0.2 * i + (0.5 if i % 2 else -0.3)
        bars.append(
            {
                "date": d,
                "open": f"{px:.4f}",
                "high": f"{px + 1.0:.4f}",
                "low": f"{px - 1.0:.4f}",
                "close": f"{px + 0.1:.4f}",
            }
        )
        bfi_base[d] = {
            "Foreign_Investor": (20_000_000_000 + i * 1000, 18_000_000_000),
            "Investment_Trust": (2_000_000_000, 1_500_000_000 + i * 500),
            "Dealer_self": (1_000_000_000, 900_000_000),
            "Dealer_Hedging": (3_000_000_000, 3_100_000_000),
        }
        deriv[d] = {
            "tx_ret": 0.005 * ((-1) ** i),
            "txo_atm_iv": 0.18 + 0.001 * (i % 5),
            "put_oi_all": 200_000 + 100 * i,
            "call_oi_all": 180_000 + 50 * i,
            "put_oi_monthly": 120_000 + 50 * i,
            "call_oi_monthly": 110_000 + 25 * i,
        }
        taiex[d] = 12000.0 + 10.0 * i

    f_base = compute_r06b_features(bars, bfi_base, deriv, taiex)

    # Perturb BFI82U ONLY on index 125 (and after) — day 125 DC1 lagged features must be identical!
    bfi_mut = {k: dict(v) for k, v in bfi_base.items()}
    d125 = bars[125]["date"]
    bfi_mut[d125]["Foreign_Investor"] = (99_000_000_000, 1_000_000_000)
    bfi_mut[d125]["Investment_Trust"] = (1_000_000_000, 99_000_000_000)
    f_mut = compute_r06b_features(bars, bfi_mut, deriv, taiex)

    for k in ("FOREIGN_OFI_5", "FOREIGN_OFI_20", "TRUST_OFI_20"):
        assert math.isclose(f_base[125][k], f_mut[125][k], abs_tol=0.0)
        # Same-day T0 sensitivity feature MUST reflect day-125 mutation
        assert not math.isclose(
            f_base[125][f"{k}_T0"], f_mut[125][f"{k}_T0"], abs_tol=1e-6
        )
        # Day 126 lagged feature MUST reflect day-125 mutation
        assert not math.isclose(f_base[126][k], f_mut[126][k], abs_tol=1e-6)
