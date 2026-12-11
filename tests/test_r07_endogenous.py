"""Unit, mathematical KKT, leakage, and boundary tests for R07A (ADR-039)."""

import math
import random

import pytest

from scripts.r04_stage_b import fit_nnls, predict_linear
from scripts.r05_downside import qlike_loss_monotonic
from scripts.r06_incremental import fit_nnls_scaled_r06
from scripts.r07_endogenous import (
    CLASSES,
    SOFTMAX_FALLBACK_ALPHA,
    compute_r07_features,
    compute_sample_weights,
    fit_qlike_glm,
    fit_softmax_l2,
    multiclass_classification_metrics,
    predict_qlike_glm,
    predict_softmax_l2,
    qlike_glm_objective_grad_hess,
    select_alpha_track_r,
    softmax_objective_grad_hess,
    weighted_standardize,
)


def _synthetic_bars(n=220, seed=42):
    rng = random.Random(seed)
    price = 100.0
    bars = []
    for i in range(n):
        gap = rng.gauss(0.0, 0.004)
        open_p = max(1.0, price * math.exp(gap))
        body = rng.gauss(0.0003, 0.01)
        close_p = max(1.0, open_p * math.exp(body))
        hi = max(open_p, close_p) * (1.0 + abs(rng.gauss(0.0, 0.006)))
        lo = min(open_p, close_p) * max(0.5, 1.0 - abs(rng.gauss(0.0, 0.006)))
        price = close_p
        bars.append(
            {
                "date": f"2020-{(i // 22) + 1:02d}-{(i % 22) + 1:02d}",
                "open": f"{open_p:.6f}",
                "high": f"{hi:.6f}",
                "low": f"{lo:.6f}",
                "close": f"{close_p:.6f}",
            }
        )
    return bars


def test_qlike_glm_finite_diff_gradient_hessian_and_kkt():
    rng = random.Random(7)
    raw_x = [[rng.gauss(0, 1), rng.gauss(0, 2), rng.gauss(0, 0.5)] for _ in range(80)]
    y = [math.exp(-9.0 + 0.3 * x[0] - 0.2 * x[1] + rng.gauss(0, 0.3)) for x in raw_x]
    weights, n_eff = compute_sample_weights(list(range(80)), 79, half_life=40.0)
    assert abs(sum(weights) - 1.0) <= 1e-12
    assert 1.0 < n_eff < 80.0

    z_mat, _, _ = weighted_standardize(raw_x, weights)
    y_eff = [max(v, 1e-12) for v in y]
    w0 = [0.15, -0.25, 0.08]
    b0 = -8.7
    alpha = 0.25
    _, grad, hess = qlike_glm_objective_grad_hess(z_mat, y_eff, weights, w0, b0, alpha)

    eps = 1e-6
    theta = [*w0, b0]
    for j in range(4):
        th_p = list(theta)
        th_m = list(theta)
        th_p[j] += eps
        th_m[j] -= eps
        op, gp, _ = qlike_glm_objective_grad_hess(
            z_mat, y_eff, weights, th_p[:3], th_p[3], alpha
        )
        om, gm, _ = qlike_glm_objective_grad_hess(
            z_mat, y_eff, weights, th_m[:3], th_m[3], alpha
        )
        fd_g = (op - om) / (2 * eps)
        assert abs(fd_g - grad[j]) <= 1e-7
        for k in range(4):
            fd_h = (gp[k] - gm[k]) / (2 * eps)
            assert abs(fd_h - hess[j][k]) <= 1e-6

    model = fit_qlike_glm(raw_x, y, weights, alpha)
    assert model["max_grad"] <= 1e-10
    preds = predict_qlike_glm(model, raw_x[:5])
    assert all(p >= 1e-8 and math.isfinite(p) for p in preds)


def test_softmax_finite_diff_gradient_hessian_kkt_and_zero_sum():
    rng = random.Random(19)
    d = 3
    raw_x = [[rng.gauss(0, 1) for _ in range(d)] for _ in range(90)]
    y_cls = [CLASSES[(i + (1 if raw_x[i][0] > 0.4 else 0)) % 3] for i in range(90)]
    weights, _ = compute_sample_weights(list(range(90)), 89, half_life=50.0)
    z_mat, _, _ = weighted_standardize(raw_x, weights)
    y_int = [CLASSES.index(c) for c in y_cls]

    p_dim = 3 * d + 2
    params = [rng.uniform(-0.3, 0.3) for _ in range(p_dim)]
    alpha = 0.25
    _, grad, hess = softmax_objective_grad_hess(z_mat, y_int, weights, params, d, alpha)

    eps = 1e-6
    for j in range(p_dim):
        pp = list(params)
        pm = list(params)
        pp[j] += eps
        pm[j] -= eps
        op, gp, _ = softmax_objective_grad_hess(z_mat, y_int, weights, pp, d, alpha)
        om, gm, _ = softmax_objective_grad_hess(z_mat, y_int, weights, pm, d, alpha)
        assert abs((op - om) / (2 * eps) - grad[j]) <= 1e-7
        for k in range(p_dim):
            assert abs((gp[k] - gm[k]) / (2 * eps) - hess[j][k]) <= 1e-6

    model = fit_softmax_l2(raw_x, y_cls, weights, alpha)
    assert model["max_grad"] <= 1e-10
    opt = model["params"]
    for j in range(d):
        assert abs(opt[j] + opt[d + j] + opt[2 * d + j]) <= 1e-8
    probs = predict_softmax_l2(model, raw_x[:5])
    for pv in probs:
        assert len(pv) == 3
        assert abs(sum(pv) - 1.0) <= 1e-12
        assert all(1e-6 <= p <= 1.0 - 1e-6 for p in pv)


def test_qlike_glm_extreme_eta_armijo_rejection_and_predict_guard():
    z_mat = [[1000.0], [-1000.0]]
    y_eff = [1e-4, 1e-4]
    weights = [0.5, 0.5]
    obj, grad, hess = qlike_glm_objective_grad_hess(
        z_mat, y_eff, weights, [1.0], 0.0, 0.25
    )
    assert math.isinf(obj) and grad is None and hess is None

    fake_model = {
        "w": [10.0],
        "b": 0.0,
        "means": [0.0],
        "scales": [1.0],
    }
    with pytest.raises(RuntimeError, match="eta out of bounds"):
        predict_qlike_glm(fake_model, [[100.0]])


def test_rogers_satchell_ex_div_immunity_and_zero_future_leakage():
    bars = _synthetic_bars(160, seed=101)
    base_feats = compute_r07_features(bars)

    # 1. Overnight -4% ex-div drop at idx=125 (scaling O/H/L/C equally on day 125+)
    ex_bars = [dict(r) for r in bars]
    for idx in range(125, len(ex_bars)):
        for k in ("open", "high", "low", "close"):
            ex_bars[idx][k] = repr(float(ex_bars[idx][k]) * 0.96)
    ex_feats = compute_r07_features(ex_bars)

    # RS5/20/60, VOL_RATIO_5_60, INTRADAY_20 are 100% invariant to overnight ex-div drop
    for idx in range(125, len(bars)):
        for key in ("RS5", "RS20", "RS60", "VOL_RATIO_5_60", "INTRADAY_20"):
            assert abs(ex_feats[idx][key] - base_feats[idx][key]) <= 1e-12
    assert ex_feats[125]["OG20"] > base_feats[125]["OG20"] * 1.5

    # 2. Future perturbation strictly after idx=130 must not change features at <= 130
    fut_bars = [dict(r) for r in bars]
    for idx in range(131, len(fut_bars)):
        for k in ("open", "high", "low", "close"):
            fut_bars[idx][k] = f"{float(fut_bars[idx][k]) * 1.35:.6f}"
    fut_feats = compute_r07_features(fut_bars)
    for idx in range(60, 131):
        assert fut_feats[idx] == base_feats[idx]


def test_missing_class_inner_fallback_vs_outer_fail_closed_and_causal_cutoff():
    # Causal cutoff violation raises
    with pytest.raises(ValueError, match="causal violation"):
        compute_sample_weights([10, 20, 35], fit_cutoff_idx=30, half_life=504.0)

    # Outer fold missing class raises ValueError fail-closed
    raw_x = [[float(i)] for i in range(40)]
    y_two = ["BULL" if i % 2 == 0 else "FLAT" for i in range(40)]
    w, _ = compute_sample_weights(list(range(40)), 39, None)
    with pytest.raises(ValueError, match="missing_train_class"):
        fit_softmax_l2(raw_x, y_two, w, alpha=0.25)

    # Inner fold missing BEAR (< 3 count in block 0) deterministically falls back
    n = 520
    dates = [
        f"{2020 + i // 336:04d}-{((i % 336) // 28) + 1:02d}-{(i % 28) + 1:02d}"
        for i in range(n)
    ]
    features = [{"F1": math.sin(i * 0.1), "F2": math.cos(i * 0.1)} for i in range(n)]
    targets = []
    for i in range(n):
        cls = "BULL" if i < 120 else CLASSES[i % 3]
        targets.append(
            {
                "anchor_date": dates[i],
                "exit_date": dates[min(i + 21, n - 1)],
                "observation_end_ts": None,
                "event_avails": [],
                "price_class": cls,
            }
        )
    alpha, used_fb, reason = select_alpha_track_r(
        list(range(450)),
        features,
        targets,
        ("F1", "F2"),
        dates,
        dates[0],
        "price",
        "price_class",
        None,
    )
    assert alpha == SOFTMAX_FALLBACK_ALPHA
    assert used_fb is True
    assert reason == "insufficient_inner_class_count"

    # Too-short outer fold hits insufficient_inner_samples fallback cleanly
    alpha_s, used_fb_s, reason_s = select_alpha_track_r(
        list(range(250)),
        features,
        targets,
        ("F1", "F2"),
        dates,
        dates[0],
        "price",
        "price_class",
        None,
    )
    assert alpha_s == SOFTMAX_FALLBACK_ALPHA
    assert used_fb_s is True
    assert reason_s == "insufficient_inner_samples"


def test_vmx_nnls_scaled_parity_and_multiclass_zero_denominator():
    rng = random.Random(314)
    tr_x = [
        [1.0, rng.uniform(1e-5, 5e-4), rng.uniform(1e-5, 5e-4), rng.uniform(1e-5, 5e-4)]
        for _ in range(120)
    ]
    tr_y = [
        max(5e-5 + 0.2 * r[1] + 0.3 * r[3] + rng.gauss(0, 3e-5), 1e-6) for r in tr_x
    ]
    beta_raw = fit_nnls(tr_x, tr_y)
    beta_scaled = fit_nnls_scaled_r06(tr_x, tr_y)
    p_raw = predict_linear(tr_x, beta_raw, floor=1e-8)
    p_scaled = predict_linear(tr_x, beta_scaled, floor=1e-8)
    assert max(abs(a - b) for a, b in zip(p_raw, p_scaled, strict=True)) <= 1e-12
    assert qlike_loss_monotonic(p_scaled[0], tr_y[0]) >= 0.0

    # Zero-denominator precision=None, f1=0.0, tie-break FLAT > BEAR > BULL
    truth = ["FLAT", "BEAR", "BULL", "BULL"]
    probs = [
        (0.3, 0.2, 0.5),
        (0.3, 0.2, 0.5),
        (0.3, 0.2, 0.5),
        (0.5, 0.5, 0.0),  # exact tie FLAT vs BEAR -> must pick FLAT
    ]
    cm = multiclass_classification_metrics(truth, probs)
    assert cm["per_class"]["BEAR"]["predicted"] == 0
    assert cm["per_class"]["BEAR"]["precision"] is None
    assert cm["per_class"]["BEAR"]["f1"] == 0.0
    assert cm["per_class"]["FLAT"]["predicted"] == 1
