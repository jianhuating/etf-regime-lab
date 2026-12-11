"""Independent hand-calculated oracle and boundary tests for R04 Stage B (ADR-033)."""

import math

import pytest

from scripts.r04_cre import EVIDENCE_TIER
from scripts.r04_stage_b import (
    PRED_FLOOR,
    circular_block_bootstrap,
    compute_price_features,
    compute_targets,
    evaluate_acceptance_gate,
    fit_nnls,
    fit_ols,
    mse_skill,
    predict_linear,
    qlike_loss,
)


def _synthetic_bars(n=70):
    bars = []
    for i in range(n):
        m = i // 20 + 1
        d = i % 20 + 1
        # Piecewise varying open/close so returns are non-degenerate
        close = 100.0 + 0.5 * i + (2.0 if i % 3 == 0 else -1.0)
        open_p = close - 0.25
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


def test_causal_features_and_targets_oracle():
    bars = _synthetic_bars(70)
    feats = compute_price_features(bars)
    assert feats[59] is None
    assert feats[60] is not None

    c60 = float(bars[60]["close"])
    c55 = float(bars[55]["close"])
    c40 = float(bars[40]["close"])
    c0 = float(bars[0]["close"])
    assert feats[60]["M5"] == pytest.approx(c60 / c55 - 1.0)
    assert feats[60]["M20"] == pytest.approx(c60 / c40 - 1.0)
    assert feats[60]["M60"] == pytest.approx(c60 / c0 - 1.0)

    r5_sq = [
        (float(bars[k]["close"]) / float(bars[k - 1]["close"]) - 1.0) ** 2
        for k in range(56, 61)
    ]
    assert feats[60]["RV5"] == pytest.approx(sum(r5_sq) / 5.0)

    # Put one dividend on entry_date (excluded!) and one on exit_date (included!)
    entry_d = bars[61]["date"]
    mid_d = bars[63]["date"]
    exit_d = bars[66]["date"]
    actions = [
        {
            "action_id": "div-entry",
            "effective_ex_date": entry_d,
            "gross_cash": "5.0",
            "C3": "True",
        },
        {
            "action_id": "div-mid",
            "effective_ex_date": mid_d,
            "gross_cash": "1.5",
            "C3": "True",
        },
        {
            "action_id": "div-exit",
            "effective_ex_date": exit_d,
            "gross_cash": "2.5",
            "C3": "True",
        },
    ]
    vintage = {
        "div-entry": "2020-03-01T15:00:00+08:00",
        "div-mid": "2020-03-02T15:00:00+08:00",
        "div-exit": "2020-03-05T15:00:00+08:00",
    }
    tgts = compute_targets(bars, actions, vintage, horizon=5)
    t60 = tgts[60]
    assert t60 is not None
    assert t60["entry_date"] == entry_d
    assert t60["exit_date"] == exit_d
    assert tgts[64] is None  # 64 + 5 + 1 == 70 == n, out of range

    o_ent = float(bars[61]["open"])
    o_ext = float(bars[66]["open"])
    assert t60["price_return"] == pytest.approx(o_ext / o_ent - 1.0)
    # Only div-mid (1.5) and div-exit (2.5) count; div-entry (5.0) excluded per v2.0 A3
    assert t60["economic_return"] == pytest.approx((o_ext + 1.5 + 2.5) / o_ent - 1.0)

    # Open-anchored risk covers days 61..65 (H=5 sessions), NOT exit_date 66
    d1 = float(bars[61]["close"]) / o_ent - 1.0
    p_sqs = [d1 * d1]
    e_sqs = [d1 * d1]
    for j in range(62, 66):
        c_prev = float(bars[j - 1]["close"])
        c_cur = float(bars[j]["close"])
        cash = 1.5 if bars[j]["date"] == mid_d else 0.0
        p_sqs.append((c_cur / c_prev - 1.0) ** 2)
        e_sqs.append(((c_cur + cash) / c_prev - 1.0) ** 2)
    assert t60["price_risk"] == pytest.approx(sum(p_sqs) / 5.0)
    assert t60["economic_risk"] == pytest.approx(sum(e_sqs) / 5.0)


def test_ols_and_exact_nnls_solvers_with_active_constraint():
    # y = 1 + 2*x1 - 3*x2 -> OLS recovers [1, 2, -3], NNLS clamps x2 to 0
    x = [[1.0, 0.0, 1.0], [1.0, 1.0, 0.0], [1.0, 2.0, 1.0], [1.0, 3.0, 0.0]]
    y = [1.0 + 2.0 * r[1] - 3.0 * r[2] for r in x]

    beta_ols = fit_ols(x, y)
    assert beta_ols[0] == pytest.approx(1.0)
    assert beta_ols[1] == pytest.approx(2.0)
    assert beta_ols[2] == pytest.approx(-3.0)

    beta_nnls = fit_nnls(x, y)
    assert all(b >= 0.0 for b in beta_nnls)
    assert beta_nnls[2] == 0.0

    # Positive floor applied to risk predictions
    preds = predict_linear([[1.0, 0.0, 0.0]], [0.0, 0.0, 0.0], floor=PRED_FLOOR)
    assert preds == [PRED_FLOOR]


def test_qlike_mse_skill_and_bootstrap_determinism():
    assert qlike_loss(0.01, 0.01) == pytest.approx(0.0)
    # Asymmetric penalty: underpredicting variance penalizes more heavily than overpredicting
    assert qlike_loss(0.005, 0.01) > qlike_loss(0.02, 0.01)

    assert mse_skill([0.9, 0.9], [1.0, 1.0]) == pytest.approx(0.1)

    folds = [([0.8, 0.7, 0.9], [1.0, 1.0, 1.0]), ([0.6, 0.8, 0.7], [1.0, 1.0, 1.0])]
    b1 = circular_block_bootstrap(
        folds, metric_kind="return_mse_skill", block_len=2, n_boot=200
    )
    b2 = circular_block_bootstrap(
        folds, metric_kind="return_mse_skill", block_len=2, n_boot=200
    )
    assert b1 == b2
    assert b1["bonf_low"] <= b1["ci95_low"] <= b1["ci95_high"] <= b1["bonf_high"]


def test_acceptance_gate_requires_all_four_conditions():
    # All pass
    g_pass = evaluate_acceptance_gate(
        point_estimate=0.03,
        threshold=0.02,
        bonf_ci_low=0.005,
        fold_estimates=[0.02, 0.03, 0.04, 0.01, -0.01, 0.05],
        lofo_estimates=[0.01, 0.02, 0.015, 0.02, 0.03, 0.01],
    )
    assert g_pass["formal_pass"] is True
    assert g_pass["bonf_low_meets_threshold"] is False  # reported separately!

    # Fails if bonf_ci_low <= 0 even when point > threshold
    g_fail_ci = evaluate_acceptance_gate(
        point_estimate=0.03,
        threshold=0.02,
        bonf_ci_low=-0.001,
        fold_estimates=[0.02, 0.03, 0.04, 0.01, 0.02, 0.05],
        lofo_estimates=[0.01, 0.02, 0.015, 0.02, 0.03, 0.01],
    )
    assert g_fail_ci["formal_pass"] is False

    # Fails if < 75% folds positive (4/6 < 75%)
    g_fail_folds = evaluate_acceptance_gate(
        point_estimate=0.03,
        threshold=0.02,
        bonf_ci_low=0.005,
        fold_estimates=[0.05, 0.05, 0.05, 0.05, -0.01, -0.01],
        lofo_estimates=[0.01, 0.02, 0.015, 0.02, 0.03, 0.01],
    )
    assert g_fail_folds["formal_pass"] is False
    assert math.isclose(g_fail_folds["min_lofo_estimate"], 0.01)
    assert EVIDENCE_TIER == "CRE_DEVELOPMENT_ONLY"
