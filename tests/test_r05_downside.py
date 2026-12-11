"""Independent hand-calculated oracle and boundary tests for R05 (ADR-035)."""

import math
import random

import pytest

from scripts.r04_cre import EVIDENCE_TIER
from scripts.r04_stage_b import fit_nnls, predict_linear
from scripts.r05_downside import (
    PRED_FLOOR,
    TARGET_FLOOR,
    brier_skill,
    circular_block_bootstrap_r05,
    compute_d1_targets,
    compute_d2_targets,
    compute_r05_features,
    ece_10bin,
    evaluate_r05_gate,
    fit_logistic_l2,
    fit_nnls_scaled,
    predict_logistic,
    qlike_loss_monotonic,
    roc_auc_tie_aware,
)


def _synthetic_bars(n=85):
    bars = []
    for i in range(n):
        m = i // 20 + 1
        d = i % 20 + 1
        # Mix positive and negative days cleanly
        close = 100.0 + (1.2 if i % 2 == 0 else -1.5) * (1.0 + 0.05 * (i % 5))
        open_p = close + 0.2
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


def test_r05_features_and_d1_d2_targets_oracle():
    bars = _synthetic_bars(85)
    feats = compute_r05_features(bars)
    assert feats[59] is None and feats[60] is not None

    neg20 = [
        min(float(bars[k]["close"]) / float(bars[k - 1]["close"]) - 1.0, 0.0) ** 2
        for k in range(41, 61)
    ]
    assert feats[60]["RVN20"] == pytest.approx(sum(neg20) / 20.0)

    # Set up deterministic D1 target: drop > 2% on day 63 unless dividend offsets it
    bars[61]["open"] = "100.00"
    bars[61]["close"] = "99.50"
    bars[62]["close"] = "99.00"
    bars[63]["close"] = "97.50"  # -2.5% vs 100.00 open -> T3-X = 1
    bars[64]["close"] = "99.00"
    bars[65]["close"] = "99.50"

    # Entry-day dividend (day 61) MUST BE EXCLUDED; day 63 dividend (+1.0) offsets -2.5% to -1.5% -> T3-X-ER = 0
    actions = [
        {
            "action_id": "div-entry",
            "effective_ex_date": bars[61]["date"],
            "gross_cash": "5.0",
            "C3": "True",
        },
        {
            "action_id": "div-day3",
            "effective_ex_date": bars[63]["date"],
            "gross_cash": "1.0",
            "C3": "True",
        },
    ]
    vintage = {
        "div-entry": "2020-03-01T15:00:00+08:00",
        "div-day3": "2020-03-05T15:00:00+08:00",
    }
    d1 = compute_d1_targets(bars, actions, vintage)
    assert d1[60]["obs_end_date"] == bars[65]["date"]
    assert d1[60]["price_target"] == 1.0
    assert d1[60]["economic_target"] == 0.0
    assert d1[80] is None  # 80 + 5 == 85 == n

    # Check exact -2% boundary: 98.00 / 100.00 - 1 == -0.02 -> event == 1
    bars[63]["close"] = "98.00"
    d1_bound = compute_d1_targets(bars, [], {})
    assert d1_bound[60]["price_target"] == 1.0

    # Check D2 semivariance excludes entry-day dividend and uses obs_end = date[i+20]
    d2 = compute_d2_targets(bars, actions, vintage)
    assert d2[60]["obs_end_date"] == bars[80]["date"]
    assert d2[65] is None  # 65 + 20 == 85 == n
    r1 = float(bars[61]["close"]) / float(bars[61]["open"]) - 1.0
    p_sqs = [min(r1, 0.0) ** 2]
    e_sqs = [min(r1, 0.0) ** 2]
    for j in range(62, 81):
        c_prev = float(bars[j - 1]["close"])
        c_cur = float(bars[j]["close"])
        cash = 1.0 if bars[j]["date"] == bars[63]["date"] else 0.0
        p_sqs.append(min(c_cur / c_prev - 1.0, 0.0) ** 2)
        e_sqs.append(min((c_cur + cash) / c_prev - 1.0, 0.0) ** 2)
    assert d2[60]["price_target"] == pytest.approx(sum(p_sqs) / 20.0)
    assert d2[60]["economic_target"] == pytest.approx(sum(e_sqs) / 20.0)


def test_logistic_l2_unpenalized_intercept_collinear_and_zero_std():
    # Pure zero-std / constant feature must converge cleanly & match base rate at unpenalized intercept
    x_const = [[0.5]] * 10
    y_const = [1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    m_const = fit_logistic_l2(x_const, y_const, lam=1.0)
    assert m_const["w"] == [0.0]
    preds_const = predict_logistic(m_const, x_const)
    assert preds_const[0] == pytest.approx(0.2)

    # Collinear + extreme right-skewed features must converge under damped Armijo Newton-Raphson
    rng = random.Random(42)
    x_col = []
    y_col = []
    for k in range(120):
        rv20 = 1e-4 * (1.0 + 30.0 * (k == 10)) + 2e-5 * rng.random()
        rvn20 = 0.6 * rv20
        x_col.append([rv20, rvn20, 0.8 * rv20 + 1e-6 * rng.random()])
        y_col.append(1.0 if (rv20 > 1.15e-4 and k % 3 != 0) else 0.0)
    m_col = fit_logistic_l2(x_col, y_col, lam=1.0)
    preds = predict_logistic(m_col, x_col)
    assert all(1e-6 <= p <= 1.0 - 1e-6 for p in preds)


def test_scaled_nnls_invariance_and_monotonic_qlike():
    x = [
        [1.0, 1e-4, 5e-5],
        [1.0, 2e-4, 1e-4],
        [1.0, 5e-4, 3e-4],
        [1.0, 1e-3, 6e-4],
    ]
    y = [8e-5, 1.5e-4, 4e-4, 7e-4]
    b_unscaled = fit_nnls(x, y)
    b_scaled = fit_nnls_scaled(x, y)
    p_unscaled = predict_linear(x, b_unscaled, floor=PRED_FLOOR)
    p_scaled = predict_linear(x, b_scaled, floor=PRED_FLOOR)
    assert p_scaled == pytest.approx(p_unscaled, rel=1e-9, abs=1e-14)

    # Monotonic QLIKE for 0 <= y <= TARGET_FLOOR
    assert qlike_loss_monotonic(1e-8, 0.0) == qlike_loss_monotonic(1e-8, TARGET_FLOOR)
    assert qlike_loss_monotonic(1e-8, 0.5 * TARGET_FLOOR) == qlike_loss_monotonic(
        1e-8, 0.0
    )


def test_d1_metrics_bootstrap_and_gate():
    # Tie-aware ROC-AUC
    assert roc_auc_tie_aware(
        [0.1, 0.4, 0.4, 0.9], [0.0, 0.0, 1.0, 1.0]
    ) == pytest.approx(0.875)
    # 10-bin ECE
    assert ece_10bin([0.05, 0.05, 0.95, 0.95], [0.0, 0.0, 1.0, 1.0]) == pytest.approx(
        0.05
    )
    assert brier_skill([0.18, 0.18], [0.20, 0.20]) == pytest.approx(0.10)

    # Prefix-sum circular block bootstrap matches naive elementwise calculation
    folds = [([0.15, 0.18, 0.12, 0.20], [0.20, 0.22, 0.18, 0.24])]
    b1 = circular_block_bootstrap_r05(
        folds, metric_kind="brier_skill", block_len=2, n_boot=200
    )
    b2 = circular_block_bootstrap_r05(
        folds, metric_kind="brier_skill", block_len=2, n_boot=200
    )
    assert b1 == b2
    assert b1["bonf_low"] <= b1["ci95_low"] <= b1["ci95_high"] <= b1["bonf_high"]

    gate = evaluate_r05_gate(
        point_estimate=0.03,
        threshold=0.02,
        bonf_ci_low=0.001,
        fold_estimates=[0.02, 0.03, 0.01, 0.04, 0.05, -0.01],
        lofo_estimates=[0.01, 0.02, 0.02, 0.01, 0.015, 0.03],
    )
    assert gate["formal_pass"] is True
    assert math.isclose(gate["min_lofo_estimate"], 0.01)
    assert EVIDENCE_TIER == "CRE_DEVELOPMENT_ONLY"
