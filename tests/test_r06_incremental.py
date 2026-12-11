"""Independent oracle, purge, and boundary tests for R06 (ADR-037)."""

import json
import math
import random
from datetime import date, timedelta

import pytest

from scripts import r06_incremental as r06
from scripts.r04_pit import local_at
from scripts.r04_stage_b import fit_nnls, predict_linear


def _synthetic_bars(n=90):
    bars = []
    for i in range(n):
        m = i // 20 + 1
        d = i % 20 + 1
        close = 100.0 + 0.1 * i + (1.1 if i % 2 == 0 else -1.3)
        open_p = close + 0.15
        bars.append(
            {
                "date": f"2020-{m:02d}-{d:02d}",
                "open": f"{open_p:.4f}",
                "high": f"{max(open_p, close) + 0.5:.4f}",
                "low": f"{min(open_p, close) - 0.5:.4f}",
                "close": f"{close:.4f}",
                "calendar_status": "TRADABLE_VALID",
                "market_status": "OPEN",
            }
        )
    return bars


def test_r06_features_oracle_and_strict_causality():
    bars = _synthetic_bars(80)
    taiex = {
        b["date"]: 12000.0 + 15.0 * idx + (-40.0 if idx % 3 == 0 else 25.0)
        for idx, b in enumerate(bars)
    }
    feats = r06.compute_r06_features(bars, taiex)
    assert feats[59] is None and feats[60] is not None

    dates = [b["date"] for b in bars]
    c0 = [float(b["close"]) for b in bars]
    ct = [taiex[d] for d in dates]

    mkt_sq = []
    disp_sq = []
    for k in range(41, 61):
        r0 = c0[k] / c0[k - 1] - 1.0
        rt = ct[k] / ct[k - 1] - 1.0
        mkt_sq.append(rt * rt)
        disp_sq.append((r0 - rt) ** 2)

    rs20_exp = (c0[60] / c0[40] - 1.0) - (ct[60] / ct[40] - 1.0)
    assert feats[60]["MKT_RV20"] == pytest.approx(sum(mkt_sq) / 20.0)
    assert feats[60]["DISP20"] == pytest.approx(sum(disp_sq) / 20.0)
    assert feats[60]["RS20"] == pytest.approx(rs20_exp)
    assert feats[60]["LOG_MKT_RV20"] == pytest.approx(
        0.5 * math.log(feats[60]["MKT_RV20"] + r06.LOG_FLOOR)
    )
    assert feats[60]["LOG_DISP20"] == pytest.approx(
        0.5 * math.log(feats[60]["DISP20"] + r06.LOG_FLOOR)
    )
    expected_neg_sq = (max(-rs20_exp, 0.0) ** 2) / 20.0
    assert feats[60]["RS20_NEG_SQ"] == pytest.approx(expected_neg_sq)

    # Zero future lookahead: mutating bar 61 and TAIEX 61 must NOT alter feats[60]
    bars_mut = [dict(b) for b in bars]
    bars_mut[61]["close"] = "250.0000"
    taiex_mut = dict(taiex)
    taiex_mut[dates[61]] = 20000.0
    feats_mut = r06.compute_r06_features(bars_mut, taiex_mut)
    assert feats_mut[60] == feats[60]


def test_nnls_vmx_parity_and_p8_exact_solution():
    rng = random.Random(7)
    x4 = []
    y4 = []
    for _ in range(180):
        rv5 = 1e-4 * (0.5 + 2.0 * rng.random())
        rv20 = 1e-4 * (0.6 + 1.5 * rng.random())
        rv60 = 1e-4 * (0.7 + 1.0 * rng.random())
        x4.append([1.0, rv5, rv20, rv60])
        y4.append(max(1e-8, 2e-5 + 0.35 * rv5 + 0.45 * rv20 + 1e-5 * rng.random()))

    b_unscaled = fit_nnls(x4, y4)
    b_r06 = r06.fit_nnls_r06(x4, y4)
    b_scaled = r06.fit_nnls_scaled_r06(x4, y4)
    assert b_r06 == pytest.approx(b_unscaled, rel=1e-7, abs=1e-10)
    assert b_scaled == pytest.approx(b_unscaled, rel=1e-7, abs=1e-10)

    p_unscaled = predict_linear(x4[:10], b_unscaled, floor=r06.PRED_FLOOR)
    p_scaled = predict_linear(x4[:10], b_scaled, floor=r06.PRED_FLOOR)
    assert p_scaled == pytest.approx(p_unscaled, rel=1e-8, abs=1e-12)

    # Verify p = 8 exact active-set enumeration (SM_MULTI + TAIEX_3F size) and p = 9 guard
    x8 = [[1.0] + [1e-4 * rng.random() for _ in range(7)] for _ in range(120)]
    y8 = [1e-5 + 0.5 * row[1] + 0.25 * row[6] for row in x8]
    b8 = r06.fit_nnls_scaled_r06(x8, y8)
    assert len(b8) == 8
    assert all(b >= 0.0 for b in b8)
    assert b8[1] == pytest.approx(0.5, abs=1e-9)
    assert b8[6] == pytest.approx(0.25, abs=1e-9)

    with pytest.raises(ValueError, match="p <= 8"):
        r06.fit_nnls_scaled_r06([[1.0] * 9], [1.0])


def test_fit_ridge_l2_closed_form_and_zero_std_guard():
    # Zero-variance feature produces zero weight and unpenalized mean intercept
    m_const = r06.fit_ridge_l2(
        [[3.14], [3.14], [3.14], [3.14]], [0.1, 0.2, 0.3, 0.4], 1.0
    )
    assert m_const["w"] == [0.0]
    assert m_const["b"] == pytest.approx(0.25)

    # Unit-standardized feature z = [-1, 1, -1, 1], y = [0.0, 0.04, 0.0, 0.04]
    # OLS slope on z is 0.02; proportional Ridge shrinks by 1 / (1 + alpha)
    raw_x = [[1.0], [3.0], [1.0], [3.0]]
    y = [0.0, 0.04, 0.0, 0.04]
    for alpha in r06.RIDGE_ALPHAS:
        mod = r06.fit_ridge_l2(raw_x, y, alpha)
        assert mod["b"] == pytest.approx(0.02)
        assert mod["w"][0] == pytest.approx(0.02 / (1.0 + alpha), rel=1e-12)


def test_select_ridge_alpha_purged_fallback_ties_and_non_leakage():
    n_tot = 520
    d0 = date(2020, 1, 1)
    dates = [(d0 + timedelta(days=i)).isoformat() for i in range(n_tot)]
    # Synthetic linear signal vs constant tie check
    rng = random.Random(19)
    features = []
    targets_sig = []
    targets_const = []
    for i in range(n_tot):
        x = (i % 7) - 3.0 + 0.05 * rng.random()
        features.append({"RS20": x})
        end_idx = min(i + 21, n_tot - 1)
        targets_sig.append(
            {
                "anchor_date": dates[i],
                "exit_date": dates[end_idx],
                "observation_end_ts": local_at(dates[end_idx], "09:00"),
                "event_avails": [],
                "economic_return": 0.01 + 0.005 * x,
            }
        )
        targets_const.append(
            {
                "anchor_date": dates[i],
                "exit_date": dates[end_idx],
                "observation_end_ts": local_at(dates[end_idx], "09:00"),
                "event_avails": [],
                "economic_return": 0.015,
            }
        )

    # Small outer set (< 60 inner_train / < 20 inner_val) triggers deterministic fallback alpha=1.0
    a_fb, used_fb = r06.select_ridge_alpha_purged(
        list(range(60, 140)),
        features,
        targets_sig,
        ("RS20",),
        dates,
        dates[0],
        "economic",
        "economic_return",
    )
    assert used_fb is True and a_fb == r06.RIDGE_FALLBACK_ALPHA

    # Exact constant targets create tie across alphas -> strongest shrinkage (4.0) wins
    train_idxs = list(range(60, 480))
    a_tie, used_tie = r06.select_ridge_alpha_purged(
        train_idxs,
        features,
        targets_const,
        ("RS20",),
        dates,
        dates[0],
        "economic",
        "economic_return",
    )
    assert used_tie is False and a_tie == 4.0

    # Clean signal picks least shrinkage (0.05)
    a_sig, used_sig = r06.select_ridge_alpha_purged(
        train_idxs,
        features,
        targets_sig,
        ("RS20",),
        dates,
        dates[0],
        "economic",
        "economic_return",
    )
    assert used_sig is False and a_sig == 0.05

    # Purge verification: rows in B0 (never in inner_val) with immature exit_date or
    # future dividend availability must be excluded from inner_train across all 4 folds.
    targets_sig[65]["exit_date"] = dates[-1]
    targets_sig[65]["observation_end_ts"] = local_at(dates[-1], "09:00")
    targets_sig[65]["economic_return"] = 999.0
    targets_sig[70]["event_avails"] = [local_at(dates[-1], "18:00")]
    targets_sig[70]["economic_return"] = -999.0

    a_purged, fb_purged = r06.select_ridge_alpha_purged(
        train_idxs,
        features,
        targets_sig,
        ("RS20",),
        dates,
        dates[0],
        "economic",
        "economic_return",
    )
    assert fb_purged is False and a_purged == 0.05


def test_verify_taiex_panel_fail_closed_boundaries(tmp_path, monkeypatch):
    r03a = tmp_path / "r03a"
    (r03a / "raw-snapshots").mkdir(parents=True)
    core = tmp_path / "core"
    core.mkdir()
    r04a = tmp_path / "r04a"
    r04a.mkdir()

    # Build minimal synthetic 32 months (201505..201712) + 2018-01-02 calendar
    dates_15_17 = []
    for ym in range(201505, 201513):
        dates_15_17.append((f"{ym}", f"{ym // 100 - 1911}/{ym % 100:02d}/15", 10000.0))
    for yr in (2016, 2017):
        for mo in range(1, 13):
            ym = yr * 100 + mo
            d_roc = (
                f"{yr - 1911}/{mo:02d}/29"
                if ym == 201712
                else f"{yr - 1911}/{mo:02d}/15"
            )
            dates_15_17.append((f"{ym}", d_roc, 10642.86 if ym == 201712 else 10000.0))

    cre_bars = []
    for ym_s, d_roc, close_v in dates_15_17:
        (r03a / "raw-snapshots" / f"calendar-{ym_s}.1.raw").write_text(
            json.dumps({"data": [[d_roc, "1", "1", "1", f"{close_v:.2f}", "0.0"]]}),
            encoding="utf-8",
        )
        y_roc, m_s, day_s = d_roc.split("/")
        cre_bars.append({"date": f"{int(y_roc) + 1911:04d}-{m_s}-{day_s}"})

    cal18 = [
        {
            "date": "2018-01-02",
            "stock_id": "TAIEX",
            "close": 10710.73,
            "spread": 67.87,
        }
    ]
    (core / "calendar.json").write_text(json.dumps(cal18), encoding="utf-8")
    core_bars = [{"date": "2018-01-02"}]
    cre_bars.extend(core_bars)

    monkeypatch.setattr(r06, "PRIOR_R03A", r03a)
    monkeypatch.setattr(r06, "CORE_DIR", core)
    monkeypatch.setattr(r06, "PRIOR_R04A", r04a)
    monkeypatch.setattr(r06, "verify_sha256sums", lambda _folder: None)

    taiex_map, meta = r06.verify_taiex_panel(cre_bars, core_bars)
    assert meta["taiex_total_sessions"] == 33
    assert meta["stitch_implied_diff"] == 0.0
    assert taiex_map["2017-12-29"] == pytest.approx(10642.86)

    # Break seam continuity -> fail-closed
    cal18_bad = [dict(cal18[0], spread=0.0)]
    (core / "calendar.json").write_text(json.dumps(cal18_bad), encoding="utf-8")
    with pytest.raises(ValueError, match="seam continuity"):
        r06.verify_taiex_panel(cre_bars, core_bars)


def test_r06_bootstrap_and_4condition_gate():
    fold_pairs = [([1.0] * 30, [1.5] * 30) for _ in range(4)]
    boot = r06.circular_block_bootstrap_r06(
        fold_pairs, metric_kind="return_mse_skill", block_len=10, n_boot=200
    )
    assert (
        boot["bonf_low"] <= boot["ci95_low"] <= boot["ci95_high"] <= boot["bonf_high"]
    )
    assert boot["bonf_low"] == pytest.approx(1.0 - 1.0 / 1.5, abs=1e-6)

    g_pass = r06.evaluate_r06_gate(
        point_estimate=0.025,
        threshold=0.01,
        bonf_ci_low=0.001,
        fold_estimates=[0.03, 0.02, 0.01, -0.001, 0.02, 0.04],
        lofo_estimates=[0.01] * 6,
    )
    assert g_pass["positive_folds"] == 5
    assert g_pass["formal_pass"] is True

    g_fail_folds = r06.evaluate_r06_gate(
        point_estimate=0.025,
        threshold=0.01,
        bonf_ci_low=0.001,
        fold_estimates=[0.03, 0.02, 0.01, -0.001, -0.002, 0.04],
        lofo_estimates=[0.01] * 6,
    )
    assert g_fail_folds["formal_pass"] is False
