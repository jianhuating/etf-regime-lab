"""R07A (ADR-039): Endogenous OHLC QLIKE-GLM reset & H20 BULL/FLAT/BEAR regime baseline."""

import json
import math
import random
from pathlib import Path

from scripts.m3b_model import CLASSES, classify
from scripts.r04_cre import (
    CORE_DIR,
    CORE_START,
    CRE_LONG_START,
    EVIDENCE_TIER,
    PRIOR_R03A,
    PRIOR_R04A,
    economic_label_mature,
    evaluate_subset,
    load_local_panels,
    verify_frozen_admission_matrix,
    verify_sha256sums,
)
from scripts.r04_pit import local_at
from scripts.r04_stage_b import (
    FOLD_POSITIVE_MIN_FRACTION,
    PLANS,
    _quantile,
    _solve_linear_system,
    compute_targets,
    predict_linear,
    risk_diagnostics,
    spearman_ic,
)
from scripts.r05_downside import (
    LOGISTIC_LAMBDA,
    _prefix_ext,
    _write_csv,
    _write_csv_gz,
    brier_skill,
    compute_d1_targets,
    ece_10bin,
    fit_logistic_l2,
    mean_paired_gain,
    predict_logistic,
    qlike_loss_monotonic,
    roc_auc_tie_aware,
)
from scripts.r05_downside import (
    _build_fold_masks as _build_d1_fold_masks,
)
from scripts.r06_incremental import fit_nnls_scaled_r06

PRED_FLOOR = 1e-8
TARGET_FLOOR = 1e-12
LOG_FLOOR = 1e-12
PROB_CLIP = 1e-6
ETA_MAX_ABS = 500.0
WARMUP_V = 60
WARMUP_R = 120
DECAY_HALF_LIFE = 504.0

QLIKE_ALPHAS = (4.0, 1.0, 0.25, 0.05)
QLIKE_FALLBACK_ALPHA = 0.25
SOFTMAX_ALPHAS = (1.0, 0.25, 0.05, 0.01)
SOFTMAX_FALLBACK_ALPHA = 0.25

REGIME_FIXED_BAND = 0.02
REGIME_VOL_MULT = 0.5

BOOTSTRAP_SEED = 20261209
BOOTSTRAP_DRAWS = 5000
FAMILY_SIZE = 4
QLIKE_THRESHOLD = 0.01
MBSS_THRESHOLD = 0.02

TRACK_V_MODEL_SPECS = {
    "VB0": {"kind": "mean", "keys": (), "half_life": None},
    "VMX": {"kind": "nnls", "keys": ("RV5", "RV20", "RV60"), "half_life": None},
    "QLIKE_HAR_CC": {
        "kind": "qlike_glm",
        "keys": ("LOG_RV5", "LOG_RV20", "LOG_RV60"),
        "half_life": None,
    },
    "QLIKE_HAR_RS_DECAY": {
        "kind": "qlike_glm",
        "keys": ("LOG_RS5", "LOG_RS20", "LOG_RS60"),
        "half_life": DECAY_HALF_LIFE,
    },
    "QLIKE_HAR_RS_EXP": {
        "kind": "qlike_glm",
        "keys": ("LOG_RS5", "LOG_RS20", "LOG_RS60"),
        "half_life": None,
    },
    "QLIKE_HAR_CC_DECAY": {
        "kind": "qlike_glm",
        "keys": ("LOG_RV5", "LOG_RV20", "LOG_RV60"),
        "half_life": DECAY_HALF_LIFE,
    },
    "QLIKE_HAR_OHLC_EXP": {
        "kind": "qlike_glm",
        "keys": ("LOG_RS5", "LOG_RS20", "LOG_RS60", "LOG_OG20"),
        "half_life": None,
    },
    "QLIKE_HAR_OHLC_DECAY": {
        "kind": "qlike_glm",
        "keys": ("LOG_RS5", "LOG_RS20", "LOG_RS60", "LOG_OG20"),
        "half_life": DECAY_HALF_LIFE,
    },
}

TRACK_R_FEATURE_KEYS = (
    "TREND_120",
    "DD_60",
    "LOG_RS20_HALF",
    "VOL_RATIO_5_60",
    "INTRADAY_20",
)

TRACK_R_MODEL_SPECS = {
    "RB_FREQ": {"kind": "freq", "half_life": None},
    "RB_FREQ_DECAY": {"kind": "freq", "half_life": DECAY_HALF_LIFE},
    "REGIME_SOFTMAX_EXP": {"kind": "softmax", "half_life": None},
    "REGIME_SOFTMAX_DECAY": {"kind": "softmax", "half_life": DECAY_HALF_LIFE},
}


def compute_r07_features(bars):
    """Compute strictly causal P0/P1 OHLC features at anchor idx >= 60 (Track R >= 120)."""
    n = len(bars)
    opens = [float(r["open"]) for r in bars]
    highs = [float(r["high"]) for r in bars]
    lows = [float(r["low"]) for r in bars]
    closes = [float(r["close"]) for r in bars]

    daily_sq = [0.0]
    daily_og = [0.0]
    daily_rs = []
    daily_intraday = []
    for idx in range(n):
        o_s, h_s, l_s, c_s = opens[idx], highs[idx], lows[idx], closes[idx]
        if min(o_s, h_s, l_s, c_s) <= 0.0 or l_s > min(o_s, c_s) or h_s < max(o_s, c_s):
            raise ValueError(f"invalid OHLC geometry at idx={idx}")
        rs_val = math.log(h_s / c_s) * math.log(h_s / o_s) + math.log(
            l_s / c_s
        ) * math.log(l_s / o_s)
        if rs_val < -1e-15:
            raise ValueError(f"negative Rogers-Satchell variance: {rs_val}")
        daily_rs.append(max(rs_val, 0.0))
        daily_intraday.append(math.log(c_s / o_s))
        if idx >= 1:
            r_c = c_s / closes[idx - 1] - 1.0
            daily_sq.append(r_c * r_c)
            og = math.log(o_s / closes[idx - 1])
            daily_og.append(og * og)

    features = [None] * n
    for idx in range(WARMUP_V, n):
        rv5 = sum(daily_sq[idx - 4 : idx + 1]) / 5.0
        rv20 = sum(daily_sq[idx - 19 : idx + 1]) / 20.0
        rv60 = sum(daily_sq[idx - 59 : idx + 1]) / 60.0
        rs5 = sum(daily_rs[idx - 4 : idx + 1]) / 5.0
        rs20 = sum(daily_rs[idx - 19 : idx + 1]) / 20.0
        rs60 = sum(daily_rs[idx - 59 : idx + 1]) / 60.0
        og20 = sum(daily_og[idx - 19 : idx + 1]) / 20.0
        dd60 = closes[idx] / max(closes[idx - 59 : idx + 1]) - 1.0

        rec = {
            "RV5": rv5,
            "RV20": rv20,
            "RV60": rv60,
            "RS5": rs5,
            "RS20": rs20,
            "RS60": rs60,
            "OG20": og20,
            "LOG_RV5": math.log(rv5 + LOG_FLOOR),
            "LOG_RV20": math.log(rv20 + LOG_FLOOR),
            "LOG_RV60": math.log(rv60 + LOG_FLOOR),
            "LOG_RS5": math.log(rs5 + LOG_FLOOR),
            "LOG_RS20": math.log(rs20 + LOG_FLOOR),
            "LOG_RS60": math.log(rs60 + LOG_FLOOR),
            "LOG_OG20": math.log(og20 + LOG_FLOOR),
            "DD_60": dd60,
            "LOG_RS20_HALF": 0.5 * math.log(rs20 + LOG_FLOOR),
            "VOL_RATIO_5_60": 0.5 * math.log((rs5 + LOG_FLOOR) / (rs60 + LOG_FLOOR)),
            "INTRADAY_20": sum(daily_intraday[idx - 19 : idx + 1]),
            "TREND_120": None,
        }
        if idx >= WARMUP_R:
            sma120 = sum(closes[idx - 119 : idx + 1]) / 120.0
            rec["TREND_120"] = closes[idx] / sma120 - 1.0
        features[idx] = rec
    return features


def regime_label_from_return(ret, band):
    if ret > band:
        return "BULL"
    if ret < -band:
        return "BEAR"
    return "FLAT"


def compute_regime_targets(base_targets, features, *, vol_scaled=False):
    """Attach purely forward H20 BULL/FLAT/BEAR classes for idx >= WARMUP_R."""
    out = [None] * len(base_targets)
    for idx, tgt in enumerate(base_targets):
        if tgt is None or idx < WARMUP_R or features[idx] is None:
            continue
        band = (
            REGIME_VOL_MULT * math.sqrt(20.0 * features[idx]["RV60"])
            if vol_scaled
            else REGIME_FIXED_BAND
        )
        out[idx] = tgt | {
            "band": band,
            "economic_class": regime_label_from_return(tgt["economic_return"], band),
            "price_class": regime_label_from_return(tgt["price_return"], band),
        }
    return out


def compute_sample_weights(train_idxs, fit_cutoff_idx, half_life=None):
    """Normalized causal sample weights using fit-local cutoff index."""
    if not train_idxs:
        raise ValueError("empty training indices for weighting")
    if any(idx > fit_cutoff_idx for idx in train_idxs):
        raise ValueError("causal violation: training index exceeds fit_cutoff_idx")
    if half_life is None:
        n = len(train_idxs)
        w = [1.0 / n] * n
        return w, float(n)
    raw = [2.0 ** (-(fit_cutoff_idx - idx) / half_life) for idx in train_idxs]
    total = sum(raw)
    w = [v / total for v in raw]
    n_eff = 1.0 / sum(v * v for v in w)
    return w, n_eff


def weighted_standardize(raw_x, weights):
    """Compute fit-local weighted mean/std standardization."""
    n = len(raw_x)
    d = len(raw_x[0])
    means = [sum(weights[i] * raw_x[i][j] for i in range(n)) for j in range(d)]
    scales = []
    for j in range(d):
        var = sum(weights[i] * ((raw_x[i][j] - means[j]) ** 2) for i in range(n))
        std = math.sqrt(max(var, 0.0))
        scales.append(std if std > 1e-12 else 1.0)
    z_mat = [[(row[j] - means[j]) / scales[j] for j in range(d)] for row in raw_x]
    return z_mat, means, scales


def qlike_glm_objective_grad_hess(z_mat, y_eff, weights, w, b, alpha):
    """Exact unclamped weighted-average QLIKE objective, gradient, and Hessian."""
    n = len(z_mat)
    d = len(w)
    obj = 0.0
    r_vals = [0.0] * n
    for i in range(n):
        eta = b + sum(w[j] * z_mat[i][j] for j in range(d))
        if abs(eta) > ETA_MAX_ABS or not math.isfinite(eta):
            return math.inf, None, None
        r_i = y_eff[i] * math.exp(-eta)
        term = r_i + eta - math.log(y_eff[i]) - 1.0
        if not math.isfinite(r_i) or not math.isfinite(term):
            return math.inf, None, None
        r_vals[i] = r_i
        obj += weights[i] * term
    obj += 0.5 * alpha * sum(wj * wj for wj in w)
    if not math.isfinite(obj):
        return math.inf, None, None

    grad = [0.0] * (d + 1)
    hess = [[0.0] * (d + 1) for _ in range(d + 1)]
    for i in range(n):
        wi = weights[i]
        ri = r_vals[i]
        diff = 1.0 - ri
        zi = z_mat[i]
        grad[d] += wi * diff
        hess[d][d] += wi * ri
        for j in range(d):
            zj = zi[j]
            grad[j] += wi * diff * zj
            hess[j][d] += wi * ri * zj
            hess[d][j] += wi * ri * zj
            for k in range(j, d):
                hess[j][k] += wi * ri * zj * zi[k]
    for j in range(d):
        grad[j] += alpha * w[j]
        hess[j][j] += alpha
        for k in range(j + 1, d):
            hess[k][j] = hess[j][k]
    return obj, grad, hess


def fit_qlike_glm(raw_x, y, weights, alpha, *, max_iter=100, tol=1e-10):
    """Globally strictly convex log-link QLIKE-GLM solved via damped Newton-Raphson."""
    if not raw_x:
        raise ValueError("empty QLIKE-GLM training set")
    if alpha <= 0.0:
        raise ValueError("QLIKE-GLM alpha must be positive")
    z_mat, means, scales = weighted_standardize(raw_x, weights)
    y_eff = [max(v, TARGET_FLOOR) for v in y]
    d = len(raw_x[0])

    weighted_mean_y = sum(wi * yi for wi, yi in zip(weights, y_eff, strict=True))
    w = [0.0] * d
    b = math.log(max(weighted_mean_y, PRED_FLOOR))

    iterations = 0
    max_grad = math.inf
    for it in range(max_iter):
        obj, grad, hess = qlike_glm_objective_grad_hess(
            z_mat, y_eff, weights, w, b, alpha
        )
        if not math.isfinite(obj) or grad is None:
            raise RuntimeError("QLIKE-GLM reached non-finite iterate")
        max_grad = max(abs(g) for g in grad)
        iterations = it
        if max_grad <= tol:
            return {
                "w": w,
                "b": b,
                "means": means,
                "scales": scales,
                "alpha": alpha,
                "iterations": iterations,
                "max_grad": max_grad,
            }
        try:
            step = _solve_linear_system(hess, [-g for g in grad])
        except ValueError:
            for j in range(d + 1):
                hess[j][j] += 1e-8
            step = _solve_linear_system(hess, [-g for g in grad])

        slope = sum(g * s for g, s in zip(grad, step, strict=True))
        if slope >= 0.0:
            step = [-g for g in grad]
            slope = -sum(g * g for g in grad)

        step_size = 1.0
        accepted = False
        while step_size >= 1e-12:
            w_try = [w[j] + step_size * step[j] for j in range(d)]
            b_try = b + step_size * step[d]
            obj_try, _, _ = qlike_glm_objective_grad_hess(
                z_mat, y_eff, weights, w_try, b_try, alpha
            )
            if obj_try <= obj + 1e-4 * step_size * slope or (
                step_size == 1.0
                and abs(slope) <= 1e-12
                and obj_try <= obj + 1e-14 * max(1.0, abs(obj))
            ):
                w, b = w_try, b_try
                accepted = True
                break
            step_size *= 0.5
        if not accepted:
            raise RuntimeError(
                "QLIKE-GLM Armijo line search failed to decrease objective"
            )

    _, grad, _ = qlike_glm_objective_grad_hess(z_mat, y_eff, weights, w, b, alpha)
    max_grad = max(abs(g) for g in grad) if grad is not None else math.inf
    if max_grad > tol:
        raise RuntimeError(
            f"QLIKE-GLM Newton-Raphson did not converge: max_grad={max_grad:.3e}"
        )
    return {
        "w": w,
        "b": b,
        "means": means,
        "scales": scales,
        "alpha": alpha,
        "iterations": max_iter,
        "max_grad": max_grad,
    }


def predict_qlike_glm(model, raw_x):
    w = model["w"]
    b = model["b"]
    means = model["means"]
    scales = model["scales"]
    d = len(w)
    preds = []
    for row in raw_x:
        eta = b + sum(w[j] * ((row[j] - means[j]) / scales[j]) for j in range(d))
        if abs(eta) > ETA_MAX_ABS or not math.isfinite(eta):
            raise RuntimeError(f"QLIKE-GLM validation eta out of bounds: {eta}")
        preds.append(max(math.exp(eta), PRED_FLOOR))
    return preds


def clip_and_renormalize(probs):
    clipped = [min(max(p, PROB_CLIP), 1.0 - PROB_CLIP) for p in probs]
    total = sum(clipped)
    return tuple(p / total for p in clipped)


def _softmax_3(logits):
    off = max(logits)
    exps = (
        math.exp(logits[0] - off),
        math.exp(logits[1] - off),
        math.exp(logits[2] - off),
    )
    tot = exps[0] + exps[1] + exps[2]
    return (exps[0] / tot, exps[1] / tot, exps[2] / tot), off + math.log(tot)


def softmax_objective_grad_hess(z_mat, y_int, weights, params, d, alpha):
    """Exact weighted-average 3-class Softmax objective, gradient, and Hessian (b0=0)."""
    # params layout: [w0 (d), w1 (d), w2 (d), b1, b2] -> length 3*d + 2
    p_dim = 3 * d + 2
    b_vec = (0.0, params[3 * d], params[3 * d + 1])

    obj = 0.0
    grad = [0.0] * p_dim
    hess = [[0.0] * p_dim for _ in range(p_dim)]

    for i, zi in enumerate(z_mat):
        wi = weights[i]
        yi = y_int[i]
        logits = (
            b_vec[0] + sum(params[j] * zi[j] for j in range(d)),
            b_vec[1] + sum(params[d + j] * zi[j] for j in range(d)),
            b_vec[2] + sum(params[2 * d + j] * zi[j] for j in range(d)),
        )
        if any(abs(v) > ETA_MAX_ABS or not math.isfinite(v) for v in logits):
            return math.inf, None, None
        probs, lse = _softmax_3(logits)
        obj += wi * (lse - logits[yi])

        err = (
            probs[0] - (1.0 if yi == 0 else 0.0),
            probs[1] - (1.0 if yi == 1 else 0.0),
            probs[2] - (1.0 if yi == 2 else 0.0),
        )
        for c in range(3):
            base_c = c * d
            ec = wi * err[c]
            for j in range(d):
                grad[base_c + j] += ec * zi[j]
            if c > 0:
                grad[3 * d + (c - 1)] += ec

        for c in range(3):
            pc = probs[c]
            base_c = c * d
            for k in range(c, 3):
                m_ck = wi * pc * ((1.0 if c == k else 0.0) - probs[k])
                base_k = k * d
                for j in range(d):
                    zj = zi[j]
                    row_idx = base_c + j
                    l_start = j if c == k else 0
                    for col_j in range(l_start, d):
                        hess[row_idx][base_k + col_j] += m_ck * zj * zi[col_j]
                if k > 0:
                    bk_idx = 3 * d + (k - 1)
                    for j in range(d):
                        hess[base_c + j][bk_idx] += m_ck * zi[j]
                if c > 0 and k > c:
                    bc_idx = 3 * d + (c - 1)
                    for j in range(d):
                        hess[base_k + j][bc_idx] += m_ck * zi[j]
                if c > 0 and k > 0:
                    hess[3 * d + (c - 1)][3 * d + (k - 1)] += m_ck

    for idx in range(3 * d):
        obj += 0.5 * alpha * params[idx] * params[idx]
        grad[idx] += alpha * params[idx]
        hess[idx][idx] += alpha

    for r in range(p_dim):
        for c in range(r + 1, p_dim):
            hess[c][r] = hess[r][c]

    if not math.isfinite(obj):
        return math.inf, None, None
    return obj, grad, hess


def fit_softmax_l2(raw_x, y_classes, weights, alpha, *, max_iter=100, tol=1e-10):
    """Deterministic L2-regularized 3-class Softmax (b0=0) via damped Newton-Raphson."""
    if not raw_x:
        raise ValueError("empty softmax training set")
    if alpha <= 0.0:
        raise ValueError("softmax alpha must be positive")
    y_int = [CLASSES.index(c) for c in y_classes]
    if len(set(y_int)) < 3:
        raise ValueError("missing_train_class")

    z_mat, means, scales = weighted_standardize(raw_x, weights)
    d = len(raw_x[0])
    p_dim = 3 * d + 2

    class_w = [0.0, 0.0, 0.0]
    for yi, wi in zip(y_int, weights, strict=True):
        class_w[yi] += wi
    pi = clip_and_renormalize(class_w)

    params = [0.0] * p_dim
    params[3 * d] = math.log(pi[1] / pi[0])
    params[3 * d + 1] = math.log(pi[2] / pi[0])

    iterations = 0
    max_grad = math.inf
    for it in range(max_iter):
        obj, grad, hess = softmax_objective_grad_hess(
            z_mat, y_int, weights, params, d, alpha
        )
        if not math.isfinite(obj) or grad is None:
            raise RuntimeError("softmax reached non-finite iterate")
        max_grad = max(abs(g) for g in grad)
        iterations = it
        if max_grad <= tol:
            return {
                "params": params,
                "d": d,
                "means": means,
                "scales": scales,
                "alpha": alpha,
                "iterations": iterations,
                "max_grad": max_grad,
            }
        try:
            step = _solve_linear_system(hess, [-g for g in grad])
        except ValueError:
            for j in range(p_dim):
                hess[j][j] += 1e-8
            step = _solve_linear_system(hess, [-g for g in grad])

        slope = sum(g * s for g, s in zip(grad, step, strict=True))
        if slope >= 0.0:
            step = [-g for g in grad]
            slope = -sum(g * g for g in grad)

        step_size = 1.0
        accepted = False
        while step_size >= 1e-12:
            p_try = [params[j] + step_size * step[j] for j in range(p_dim)]
            obj_try, _, _ = softmax_objective_grad_hess(
                z_mat, y_int, weights, p_try, d, alpha
            )
            if obj_try <= obj + 1e-4 * step_size * slope or (
                step_size == 1.0
                and abs(slope) <= 1e-12
                and obj_try <= obj + 1e-14 * max(1.0, abs(obj))
            ):
                params = p_try
                accepted = True
                break
            step_size *= 0.5
        if not accepted:
            raise RuntimeError(
                "softmax L2 Armijo line search failed to decrease objective"
            )

    _, grad, _ = softmax_objective_grad_hess(z_mat, y_int, weights, params, d, alpha)
    max_grad = max(abs(g) for g in grad) if grad is not None else math.inf
    if max_grad > tol:
        raise RuntimeError(
            f"softmax L2 Newton-Raphson did not converge: max_grad={max_grad:.3e}"
        )
    return {
        "params": params,
        "d": d,
        "means": means,
        "scales": scales,
        "alpha": alpha,
        "iterations": max_iter,
        "max_grad": max_grad,
    }


def predict_softmax_l2(model, raw_x):
    params = model["params"]
    d = model["d"]
    means = model["means"]
    scales = model["scales"]
    b_vec = (0.0, params[3 * d], params[3 * d + 1])
    out = []
    for row in raw_x:
        z = [(row[j] - means[j]) / scales[j] for j in range(d)]
        logits = (
            b_vec[0] + sum(params[j] * z[j] for j in range(d)),
            b_vec[1] + sum(params[d + j] * z[j] for j in range(d)),
            b_vec[2] + sum(params[2 * d + j] * z[j] for j in range(d)),
        )
        if any(abs(v) > ETA_MAX_ABS or not math.isfinite(v) for v in logits):
            raise RuntimeError(f"softmax validation logits out of bounds: {logits}")
        probs, _ = _softmax_3(logits)
        out.append(clip_and_renormalize(probs))
    return out


def multiclass_brier_loss(probs, true_class):
    y_idx = CLASSES.index(true_class)
    return sum((probs[c] - (1.0 if c == y_idx else 0.0)) ** 2 for c in range(3))


def multiclass_nll_loss(probs, true_class):
    y_idx = CLASSES.index(true_class)
    return -math.log(max(probs[y_idx], PROB_CLIP))


def _build_purged_inner_folds(train_idxs, targets, dates, train_start, domain):
    """Build deterministic expanding 5-block / 4-val-fold purged inner splits."""
    n_outer = len(train_idxs)
    cuts = [(k * n_outer) // 5 for k in range(6)]
    blocks = [train_idxs[cuts[k] : cuts[k + 1]] for k in range(5)]
    inner_folds = []
    for k in range(1, 5):
        inner_val = blocks[k]
        if not inner_val:
            return None, "empty_inner_val_block"
        inner_val_begin = targets[inner_val[0]]["anchor_date"]
        prior_idxs = [
            i for i, d in enumerate(dates) if train_start <= d < inner_val_begin
        ]
        if not prior_idxs:
            return None, "empty_inner_sessions"
        inner_cutoff_idx = prior_idxs[-1]
        inner_cutoff_ts = local_at(dates[inner_cutoff_idx], "18:00")
        inner_train = []
        for idx in train_idxs:
            if idx >= inner_val[0]:
                break
            tgt = targets[idx]
            if tgt["exit_date"] >= inner_val_begin:
                continue
            if domain == "economic":
                mature, _ = economic_label_mature(
                    tgt["observation_end_ts"], tgt["event_avails"], inner_cutoff_ts
                )
                if not mature:
                    continue
            inner_train.append(idx)
        if len(inner_train) < 60 or len(inner_val) < 20:
            return None, "insufficient_inner_samples"
        inner_folds.append((inner_train, inner_val, inner_cutoff_idx))
    return inner_folds, None


def select_alpha_track_v(
    train_idxs,
    features,
    targets,
    feature_keys,
    dates,
    train_start,
    domain,
    y_key,
    half_life,
):
    inner_folds, reason = _build_purged_inner_folds(
        train_idxs, targets, dates, train_start, domain
    )
    if inner_folds is None:
        return QLIKE_FALLBACK_ALPHA, True, reason

    best_alpha = QLIKE_ALPHAS[0]
    best_loss = math.inf
    for alpha in QLIKE_ALPHAS:
        total_loss = 0.0
        for tr_idxs, va_idxs, inner_cutoff_idx in inner_folds:
            tr_w, _ = compute_sample_weights(tr_idxs, inner_cutoff_idx, half_life)
            tr_x = [[features[i][k] for k in feature_keys] for i in tr_idxs]
            tr_y = [targets[i][y_key] for i in tr_idxs]
            va_x = [[features[i][k] for k in feature_keys] for i in va_idxs]
            va_y = [targets[i][y_key] for i in va_idxs]
            model = fit_qlike_glm(tr_x, tr_y, tr_w, alpha)
            preds = predict_qlike_glm(model, va_x)
            for p, y in zip(preds, va_y, strict=True):
                lv = qlike_loss_monotonic(p, y)
                if not math.isfinite(lv):
                    raise RuntimeError("non-finite inner CV QLIKE loss")
                total_loss += lv
        if total_loss < best_loss:
            best_loss = total_loss
            best_alpha = alpha
    return best_alpha, False, None


def select_alpha_track_r(
    train_idxs,
    features,
    targets,
    feature_keys,
    dates,
    train_start,
    domain,
    y_key,
    half_life,
):
    inner_folds, reason = _build_purged_inner_folds(
        train_idxs, targets, dates, train_start, domain
    )
    if inner_folds is None:
        return SOFTMAX_FALLBACK_ALPHA, True, reason

    for tr_idxs, _, _ in inner_folds:
        counts = {c: 0 for c in CLASSES}
        for i in tr_idxs:
            counts[targets[i][y_key]] += 1
        if min(counts.values()) < 3:
            return SOFTMAX_FALLBACK_ALPHA, True, "insufficient_inner_class_count"

    best_alpha = SOFTMAX_ALPHAS[0]
    best_loss = math.inf
    for alpha in SOFTMAX_ALPHAS:
        total_nll = 0.0
        for tr_idxs, va_idxs, inner_cutoff_idx in inner_folds:
            tr_w, _ = compute_sample_weights(tr_idxs, inner_cutoff_idx, half_life)
            tr_x = [[features[i][k] for k in feature_keys] for i in tr_idxs]
            tr_y = [targets[i][y_key] for i in tr_idxs]
            va_x = [[features[i][k] for k in feature_keys] for i in va_idxs]
            va_y = [targets[i][y_key] for i in va_idxs]
            model = fit_softmax_l2(tr_x, tr_y, tr_w, alpha)
            probs_list = predict_softmax_l2(model, va_x)
            for probs, y in zip(probs_list, va_y, strict=True):
                nll = multiclass_nll_loss(probs, y)
                if not math.isfinite(nll):
                    raise RuntimeError("non-finite inner CV NLL loss")
                total_nll += nll
        if total_nll < best_loss:
            best_loss = total_nll
            best_alpha = alpha
    return best_alpha, False, None


def circular_block_bootstrap_r07(
    fold_pairs,
    *,
    metric_kind,
    block_len,
    n_boot=BOOTSTRAP_DRAWS,
    seed=BOOTSTRAP_SEED,
    family_size=FAMILY_SIZE,
):
    """Exact fold-stratified circular block bootstrap using O(1) prefix sums."""
    rng = random.Random(seed)
    total_n = sum(len(cand) for cand, _ in fold_pairs)
    if total_n == 0:
        raise ValueError("empty bootstrap input")

    prep = [(len(cf), _prefix_ext(cf), _prefix_ext(rf)) for cf, rf in fold_pairs]
    replicates = []
    for _ in range(n_boot):
        cand_sum = 0.0
        ctrl_sum = 0.0
        for m, pref_c, pref_r in prep:
            drawn = 0
            while drawn < m:
                start = rng.randrange(m)
                take = min(m - drawn, block_len)
                end = start + take
                cand_sum += pref_c[end] - pref_c[start]
                ctrl_sum += pref_r[end] - pref_r[start]
                drawn += take
        if metric_kind == "qlike_gain":
            stat = (ctrl_sum - cand_sum) / total_n
        elif metric_kind in ("mbss", "brier_skill"):
            stat = 1.0 - cand_sum / ctrl_sum if ctrl_sum > 0.0 else 0.0
        else:
            raise ValueError(f"unknown metric_kind: {metric_kind}")
        replicates.append(stat)

    replicates.sort()
    bonf_alpha_half = 0.05 / (2.0 * family_size)
    return {
        "ci95_low": _quantile(replicates, 0.025),
        "ci95_high": _quantile(replicates, 0.975),
        "bonf_low": _quantile(replicates, bonf_alpha_half),
        "bonf_high": _quantile(replicates, 1.0 - bonf_alpha_half),
    }


def evaluate_r07_gate(
    *, point_estimate, threshold, bonf_ci_low, fold_estimates, lofo_estimates
):
    pos_folds = sum(v > 0.0 for v in fold_estimates)
    fold_frac = pos_folds / len(fold_estimates) if fold_estimates else 0.0
    min_lofo = min(lofo_estimates) if lofo_estimates else 0.0
    point_ok = point_estimate >= threshold
    bonf_gt_zero = bonf_ci_low > 0.0
    folds_ok = fold_frac >= FOLD_POSITIVE_MIN_FRACTION
    lofo_ok = min_lofo > 0.0
    return {
        "positive_folds": pos_folds,
        "total_folds": len(fold_estimates),
        "min_lofo_estimate": min_lofo,
        "point_meets_threshold": point_ok,
        "bonf_low_above_zero": bonf_gt_zero,
        "bonf_low_meets_threshold": bonf_ci_low >= threshold,
        "fold_fraction_ok": folds_ok,
        "all_lofo_positive": lofo_ok,
        "formal_pass": point_ok and bonf_gt_zero and folds_ok and lofo_ok,
    }


def _build_fold_masks_with_cutoff(bars, targets, train_start, folds, domain):
    dates = [r["date"] for r in bars]
    is_econ = domain == "economic"
    fold_data = []
    for fold_idx, (val_begin, val_end) in enumerate(folds, 1):
        prior_idxs = [i for i, d in enumerate(dates) if train_start <= d < val_begin]
        cutoff_idx = prior_idxs[-1]
        train_cutoff = local_at(dates[cutoff_idx], "18:00")
        train_idxs = []
        val_idxs = []
        for idx, tgt in enumerate(targets):
            if tgt is None:
                continue
            a_date = tgt["anchor_date"]
            e_date = tgt["exit_date"]
            if train_start <= a_date < val_begin and e_date < val_begin:
                if is_econ:
                    mature, _ = economic_label_mature(
                        tgt["observation_end_ts"], tgt["event_avails"], train_cutoff
                    )
                    if not mature:
                        continue
                train_idxs.append(idx)
            elif val_begin <= a_date < val_end and e_date < val_end:
                val_idxs.append(idx)
        fold_data.append(
            (fold_idx, val_begin, val_end, cutoff_idx, train_idxs, val_idxs)
        )
    return fold_data


def multiclass_classification_metrics(truth_list, probs_list):
    """Compute Balanced Accuracy, Macro-F1, per-class Precision/Recall/F1/OVR-ECE."""
    preds = [classify(p) for p in probs_list]
    per_class = {}
    recalls = []
    f1s = []
    eces = []
    for c_idx, cls_name in enumerate(CLASSES):
        actual = sum(1 for y in truth_list if y == cls_name)
        predicted = sum(1 for p in preds if p == cls_name)
        tp = sum(
            1
            for y, p in zip(truth_list, preds, strict=True)
            if y == cls_name and p == cls_name
        )
        prec = tp / predicted if predicted > 0 else None
        rec = tp / actual if actual > 0 else None
        f1 = (
            (2.0 * prec * rec / (prec + rec))
            if (tp > 0 and prec is not None and rec is not None)
            else 0.0
        )
        ovr_probs = [p[c_idx] for p in probs_list]
        ovr_y = [1.0 if y == cls_name else 0.0 for y in truth_list]
        ece = ece_10bin(ovr_probs, ovr_y)
        per_class[cls_name] = {
            "actual": actual,
            "predicted": predicted,
            "tp": tp,
            "precision": round(prec, 6) if prec is not None else None,
            "recall": round(rec, 6) if rec is not None else None,
            "f1": round(f1, 6),
            "ovr_ece": round(ece, 6),
        }
        if rec is not None:
            recalls.append(rec)
        f1s.append(f1)
        eces.append(ece)

    bal_acc = sum(recalls) / len(CLASSES) if len(recalls) == len(CLASSES) else None
    macro_f1 = sum(f1s) / len(CLASSES)
    macro_ece = sum(eces) / len(CLASSES)
    mean_mbs = sum(
        multiclass_brier_loss(p, y) for p, y in zip(probs_list, truth_list, strict=True)
    ) / len(truth_list)
    mean_nll = sum(
        multiclass_nll_loss(p, y) for p, y in zip(probs_list, truth_list, strict=True)
    ) / len(truth_list)
    return {
        "mean_mbs": mean_mbs,
        "mean_nll": mean_nll,
        "balanced_accuracy": bal_acc,
        "macro_f1": macro_f1,
        "macro_ovr_ece": macro_ece,
        "per_class": per_class,
    }


def _summarize_comparison(
    *,
    plan_id,
    role,
    track,
    domain,
    horizon,
    target_id,
    cid,
    cand,
    ctrl,
    metric_kind,
    threshold,
    block_main,
    block_sens,
    cand_folds,
    ctrl_folds,
    fold_meta,
    cand_solver_meta=None,
):
    flat_cand = [x for fl in cand_folds for x in fl]
    flat_ctrl = [x for fl in ctrl_folds for x in fl]
    fn = mean_paired_gain if metric_kind == "qlike_gain" else brier_skill
    point = fn(flat_cand, flat_ctrl)
    fold_est = [fn(cf, rf) for cf, rf in zip(cand_folds, ctrl_folds, strict=True)]
    lofo_est = [
        fn(
            [x for j, fl in enumerate(cand_folds) if j != omit for x in fl],
            [x for j, fl in enumerate(ctrl_folds) if j != omit for x in fl],
        )
        for omit in range(len(cand_folds))
    ]
    fold_pairs = list(zip(cand_folds, ctrl_folds, strict=True))
    ci_main = circular_block_bootstrap_r07(
        fold_pairs, metric_kind=metric_kind, block_len=block_main
    )
    ci_short = circular_block_bootstrap_r07(
        fold_pairs, metric_kind=metric_kind, block_len=block_sens[0]
    )
    ci_long = circular_block_bootstrap_r07(
        fold_pairs, metric_kind=metric_kind, block_len=block_sens[1]
    )
    gate = evaluate_r07_gate(
        point_estimate=point,
        threshold=threshold,
        bonf_ci_low=ci_main["bonf_low"],
        fold_estimates=fold_est,
        lofo_estimates=lofo_est,
    )
    comp_row = {
        "plan_id": plan_id,
        "comparison_role": role,
        "track": track,
        "domain": domain,
        "horizon": horizon,
        "target_id": target_id,
        "comparison_id": cid,
        "candidate_model": cand,
        "control_model": ctrl,
        "n_validation": len(flat_cand),
        "metric_name": metric_kind,
        "point_estimate": round(point, 8),
        "threshold": threshold,
        "block_main": block_main,
        "ci95_low": round(ci_main["ci95_low"], 8),
        "ci95_high": round(ci_main["ci95_high"], 8),
        "bonf9875_low": round(ci_main["bonf_low"], 8),
        "bonf9875_high": round(ci_main["bonf_high"], 8),
        "sens_short_block": block_sens[0],
        "sens_short_bonf_low": round(ci_short["bonf_low"], 8),
        "sens_long_block": block_sens[1],
        "sens_long_bonf_low": round(ci_long["bonf_low"], 8),
        "positive_folds": gate["positive_folds"],
        "total_folds": gate["total_folds"],
        "min_lofo_estimate": round(gate["min_lofo_estimate"], 8),
        "point_meets_threshold": gate["point_meets_threshold"],
        "bonf_low_above_zero": gate["bonf_low_above_zero"],
        "bonf_low_meets_threshold": gate["bonf_low_meets_threshold"],
        "fold_fraction_ok": gate["fold_fraction_ok"],
        "all_lofo_positive": gate["all_lofo_positive"],
        "formal_pass": gate["formal_pass"],
        "evidence_tier": EVIDENCE_TIER,
        "strict_pit_certified": False,
    }
    fold_rows = []
    for f_pos, (f_idx, vb, ve, n_tr, n_va) in enumerate(fold_meta):
        s_meta = cand_solver_meta[f_pos] if cand_solver_meta is not None else {}
        fold_rows.append(
            {
                "plan_id": plan_id,
                "comparison_role": role,
                "track": track,
                "domain": domain,
                "horizon": horizon,
                "comparison_id": cid,
                "candidate_model": cand,
                "control_model": ctrl,
                "fold": f_idx,
                "validation_start": vb,
                "validation_end_exclusive": ve,
                "n_train_matured": n_tr,
                "n_eff_train": round(s_meta["n_eff"], 2)
                if s_meta.get("n_eff") is not None
                else "",
                "n_validation": n_va,
                "cand_mean_loss": round(
                    sum(cand_folds[f_pos]) / len(cand_folds[f_pos]), 10
                ),
                "ctrl_mean_loss": round(
                    sum(ctrl_folds[f_pos]) / len(ctrl_folds[f_pos]), 10
                ),
                "fold_estimate": round(fold_est[f_pos], 8),
                "selected_alpha": s_meta.get("alpha", ""),
                "used_fallback": s_meta.get("used_fallback", ""),
                "fallback_reason": s_meta.get("fallback_reason") or "",
                "solver_iterations": s_meta.get("iterations", ""),
                "solver_max_grad": (
                    f"{s_meta['max_grad']:.3e}"
                    if s_meta.get("max_grad") is not None
                    else ""
                ),
                "evidence_tier": EVIDENCE_TIER,
                "strict_pit_certified": False,
            }
        )
    return comp_row, fold_rows


def _ex_div_window_sensitivity(
    bars,
    actions,
    val_idxs_by_fold,
    cand_losses_by_fold,
    ctrl_losses_by_fold,
    metric_kind,
):
    dates = [r["date"] for r in bars]
    ex_dates = {a["effective_ex_date"] for a in actions}
    flat_idxs = [i for fl in val_idxs_by_fold for i in fl]
    flat_cand = [x for fl in cand_losses_by_fold for x in fl]
    flat_ctrl = [x for fl in ctrl_losses_by_fold for x in fl]
    fn = mean_paired_gain if metric_kind == "qlike_gain" else brier_skill

    report = {}
    for win_len in (20, 60):
        ex_c, ex_r = [], []
        no_c, no_r = [], []
        for idx, lc, lr in zip(flat_idxs, flat_cand, flat_ctrl, strict=True):
            start = max(0, idx - win_len + 1)
            has_ex = any(dates[k] in ex_dates for k in range(start, idx + 1))
            if has_ex:
                ex_c.append(lc)
                ex_r.append(lr)
            else:
                no_c.append(lc)
                no_r.append(lr)
        report[f"window_{win_len}d"] = {
            f"ex_div_window_{win_len}d": {
                "n": len(ex_c),
                "metric_estimate": round(fn(ex_c, ex_r), 8) if ex_c else None,
            },
            f"no_ex_div_window_{win_len}d": {
                "n": len(no_c),
                "metric_estimate": round(fn(no_c, no_r), 8) if no_c else None,
            },
        }
    return report


def _run_d1_log_diagnostic(plan_id, bars, actions, vintage_by_id, features):
    cfg = PLANS[plan_id]
    d1_targets = compute_d1_targets(bars, actions, vintage_by_id)
    fold_masks = _build_d1_fold_masks(
        bars, d1_targets, cfg["train_start"], cfg["folds"], "economic"
    )
    models = {
        "DB0": None,
        "LR_RV20_RAW": ("RV20",),
        "DIAG_D1_LOG_RV20": ("LOG_RV20",),
        "DIAG_D1_LOG_RS": ("LOG_RS20", "DD_60"),
    }
    preds_by_fold = {m: [] for m in models}
    losses_by_fold = {m: [] for m in models}
    actuals_by_fold = []
    for _, _, _, train_idxs, val_idxs in fold_masks:
        tr_y = [d1_targets[i]["economic_target"] for i in train_idxs]
        va_y = [d1_targets[i]["economic_target"] for i in val_idxs]
        actuals_by_fold.append(va_y)
        for m, keys in models.items():
            if keys is None:
                p0 = min(max(sum(tr_y) / len(tr_y), PROB_CLIP), 1.0 - PROB_CLIP)
                preds = [p0] * len(va_y)
            else:
                tr_x = [[features[i][k] for k in keys] for i in train_idxs]
                va_x = [[features[i][k] for k in keys] for i in val_idxs]
                fit_m = fit_logistic_l2(tr_x, tr_y, lam=LOGISTIC_LAMBDA)
                preds = predict_logistic(fit_m, va_x)
            losses = [(p - y) ** 2 for p, y in zip(preds, va_y, strict=True)]
            preds_by_fold[m].append(preds)
            losses_by_fold[m].append(losses)

    flat_y = [y for fl in actuals_by_fold for y in fl]
    out = {"plan_id": plan_id, "target_id": "T3-X-ER", "n_validation": len(flat_y)}
    model_stats = {}
    for m in models:
        flat_p = [p for fl in preds_by_fold[m] for p in fl]
        flat_l = [x for fl in losses_by_fold[m] for x in fl]
        raw_fold_ics = [
            spearman_ic(pf, yf)
            for pf, yf in zip(preds_by_fold[m], actuals_by_fold, strict=True)
        ]
        fold_ics = [round(v, 6) for v in raw_fold_ics]
        model_stats[m] = {
            "mean_brier": round(sum(flat_l) / len(flat_l), 8),
            "roc_auc": round(roc_auc_tie_aware(flat_p, flat_y), 6),
            "ece_10bin": round(ece_10bin(flat_p, flat_y), 6),
            "pooled_spearman_ic": round(spearman_ic(flat_p, flat_y), 6),
            "mean_fold_ic": round(sum(raw_fold_ics) / len(raw_fold_ics), 6),
            "fold_ics": fold_ics,
        }
    out["models"] = model_stats
    comps = {}
    for cid, cand, ctrl in (
        ("DIAG-D1-LOG-RV20-VS-DB0", "DIAG_D1_LOG_RV20", "DB0"),
        ("DIAG-D1-LOG-RV20-VS-RAW", "DIAG_D1_LOG_RV20", "LR_RV20_RAW"),
        ("DIAG-D1-LOG-RS-VS-DB0", "DIAG_D1_LOG_RS", "DB0"),
        ("DIAG-D1-LOG-RS-VS-RAW", "DIAG_D1_LOG_RS", "LR_RV20_RAW"),
    ):
        flat_c = [x for fl in losses_by_fold[cand] for x in fl]
        flat_r = [x for fl in losses_by_fold[ctrl] for x in fl]
        pt = brier_skill(flat_c, flat_r)
        f_est = [
            brier_skill(cf, rf)
            for cf, rf in zip(losses_by_fold[cand], losses_by_fold[ctrl], strict=True)
        ]
        paired_folds = list(
            zip(losses_by_fold[cand], losses_by_fold[ctrl], strict=True)
        )
        ci20 = circular_block_bootstrap_r07(
            paired_folds,
            metric_kind="brier_skill",
            block_len=20,
        )
        ci10 = circular_block_bootstrap_r07(
            paired_folds,
            metric_kind="brier_skill",
            block_len=10,
        )
        ci40 = circular_block_bootstrap_r07(
            paired_folds,
            metric_kind="brier_skill",
            block_len=40,
        )
        comps[cid] = {
            "point_estimate": round(pt, 8),
            "block_main": 20,
            "ci95_low": round(ci20["ci95_low"], 8),
            "ci95_high": round(ci20["ci95_high"], 8),
            "bonf9875_low": round(ci20["bonf_low"], 8),
            "bonf9875_high": round(ci20["bonf_high"], 8),
            "sens_short_block": 10,
            "sens_short_bonf_low": round(ci10["bonf_low"], 8),
            "sens_long_block": 40,
            "sens_long_bonf_low": round(ci40["bonf_low"], 8),
            "positive_folds": f"{sum(v > 0.0 for v in f_est)}/{len(f_est)}",
        }
    out["comparisons"] = comps
    return out


def _run_volband_sensitivity(plan_id, bars, base_targets, features):
    cfg = PLANS[plan_id]
    dates = [r["date"] for r in bars]
    vol_targets = compute_regime_targets(base_targets, features, vol_scaled=True)
    fold_masks = _build_fold_masks_with_cutoff(
        bars, vol_targets, cfg["train_start"], cfg["folds"], "economic"
    )
    loss_fold = {m: [] for m in TRACK_R_MODEL_SPECS}
    probs_fold = {m: [] for m in TRACK_R_MODEL_SPECS}
    actuals_fold = []
    fallbacks = {m: [] for m in ("REGIME_SOFTMAX_EXP", "REGIME_SOFTMAX_DECAY")}
    for _, _, _, cutoff_idx, train_idxs, val_idxs in fold_masks:
        tr_y = [vol_targets[i]["economic_class"] for i in train_idxs]
        va_y = [vol_targets[i]["economic_class"] for i in val_idxs]
        actuals_fold.append(va_y)
        tr_x = [[features[i][k] for k in TRACK_R_FEATURE_KEYS] for i in train_idxs]
        va_x = [[features[i][k] for k in TRACK_R_FEATURE_KEYS] for i in val_idxs]
        for m, spec in TRACK_R_MODEL_SPECS.items():
            w, _ = compute_sample_weights(train_idxs, cutoff_idx, spec["half_life"])
            if spec["kind"] == "freq":
                cw = [0.0, 0.0, 0.0]
                for yi, wi in zip(tr_y, w, strict=True):
                    cw[CLASSES.index(yi)] += wi
                pi = clip_and_renormalize(cw)
                preds = [pi] * len(va_y)
            else:
                alpha, fb, fb_r = select_alpha_track_r(
                    train_idxs,
                    features,
                    vol_targets,
                    TRACK_R_FEATURE_KEYS,
                    dates,
                    cfg["train_start"],
                    "economic",
                    "economic_class",
                    spec["half_life"],
                )
                fallbacks[m].append(
                    {"alpha": alpha, "used_fallback": fb, "reason": fb_r}
                )
                fit_m = fit_softmax_l2(tr_x, tr_y, w, alpha)
                preds = predict_softmax_l2(fit_m, va_x)
            probs_fold[m].append(preds)
            loss_fold[m].append(
                [multiclass_brier_loss(p, y) for p, y in zip(preds, va_y, strict=True)]
            )

    flat_y = [y for fl in actuals_fold for y in fl]
    class_dist = {c: flat_y.count(c) for c in CLASSES}
    comps = {}
    for cid, cand, ctrl in (
        ("VOLBAND-R7-R1", "REGIME_SOFTMAX_EXP", "RB_FREQ"),
        ("VOLBAND-R7-R2", "REGIME_SOFTMAX_DECAY", "RB_FREQ_DECAY"),
        ("VOLBAND-DECAY-VS-FREQ", "REGIME_SOFTMAX_DECAY", "RB_FREQ"),
    ):
        fc = [x for fl in loss_fold[cand] for x in fl]
        fr = [x for fl in loss_fold[ctrl] for x in fl]
        pt = brier_skill(fc, fr)
        f_est = [
            brier_skill(cf, rf)
            for cf, rf in zip(loss_fold[cand], loss_fold[ctrl], strict=True)
        ]
        ci60 = circular_block_bootstrap_r07(
            list(zip(loss_fold[cand], loss_fold[ctrl], strict=True)),
            metric_kind="mbss",
            block_len=60,
        )
        comps[cid] = {
            "point_estimate": round(pt, 8),
            "ci95_low": round(ci60["ci95_low"], 8),
            "ci95_high": round(ci60["ci95_high"], 8),
            "bonf9875_low": round(ci60["bonf_low"], 8),
            "bonf9875_high": round(ci60["bonf_high"], 8),
            "positive_folds": f"{sum(v > 0.0 for v in f_est)}/{len(f_est)}",
        }
    return {
        "plan_id": plan_id,
        "target_id": "T_REGIME_H20_VOLBAND",
        "note": "Causal ±0.5*sqrt(20*RV60) neutral band; RV60 includes 60-day ex-div exposure",
        "n_validation": len(flat_y),
        "class_distribution": class_dist,
        "comparisons": comps,
        "cv_selection": fallbacks,
    }


def run_plan_r07(plan_id, bars, actions, vintage_by_id):
    cfg = PLANS[plan_id]
    dates = [r["date"] for r in bars]
    features = compute_r07_features(bars)
    base_targets = compute_targets(bars, actions, vintage_by_id, horizon=20)
    regime_targets = compute_regime_targets(base_targets, features, vol_scaled=False)

    comp_rows = []
    fold_rows = []
    diag_rows = []
    v_pred_rows = []
    r_pred_rows = []
    supp_rows = []
    primary_weights_log = {}
    primary_ex_div = {}
    primary_class_counts = {}

    for domain in ("economic", "price"):
        if plan_id == "CRE_LONG_6F":
            role = "PRIMARY_CONFIRMATORY" if domain == "economic" else "PRICE_CONTROL"
        else:
            role = (
                "CONTINUITY_CONTROL"
                if domain == "economic"
                else "CONTINUITY_PRICE_CONTROL"
            )

        risk_key = "economic_risk" if domain == "economic" else "price_risk"
        risk_target_id = "economic_open_risk" if domain == "economic" else "open_risk"
        cls_key = "economic_class" if domain == "economic" else "price_class"
        cls_target_id = "T_REGIME_H20" if domain == "economic" else "T_REGIME_H20_PRICE"

        # ---- Track V (WARMUP_V = 60, identical dates to R04 Stage B) ----
        v_masks = _build_fold_masks_with_cutoff(
            bars, base_targets, cfg["train_start"], cfg["folds"], domain
        )
        v_preds_fold = {m: [] for m in TRACK_V_MODEL_SPECS}
        v_loss_fold = {m: [] for m in TRACK_V_MODEL_SPECS}
        v_meta_fold = {m: [] for m in TRACK_V_MODEL_SPECS}
        v_actuals_fold = []
        v_val_idxs_fold = []
        v_fold_meta = []
        v_weights_by_model = {m: [] for m in TRACK_V_MODEL_SPECS if m != "VB0"}

        for fold_idx, vb, ve, cutoff_idx, train_idxs, val_idxs in v_masks:
            tr_y = [base_targets[i][risk_key] for i in train_idxs]
            va_y = [base_targets[i][risk_key] for i in val_idxs]
            v_actuals_fold.append(va_y)
            v_val_idxs_fold.append(val_idxs)
            v_fold_meta.append((fold_idx, vb, ve, len(train_idxs), len(val_idxs)))

            fold_preds = {}
            fold_losses = {}
            for m, spec in TRACK_V_MODEL_SPECS.items():
                kind = spec["kind"]
                keys = spec["keys"]
                hl = spec["half_life"]
                if kind == "mean":
                    mu = max(sum(tr_y) / len(tr_y), PRED_FLOOR)
                    preds = [mu] * len(va_y)
                    s_meta = {"n_eff": float(len(tr_y))}
                elif kind == "nnls":
                    tr_x = [[1.0, *(features[i][k] for k in keys)] for i in train_idxs]
                    va_x = [[1.0, *(features[i][k] for k in keys)] for i in val_idxs]
                    beta = fit_nnls_scaled_r06(tr_x, tr_y)
                    preds = predict_linear(va_x, beta, floor=PRED_FLOOR)
                    s_meta = {"n_eff": float(len(tr_y))}
                    v_weights_by_model[m].append(
                        {
                            "fold": fold_idx,
                            "intercept": beta[0],
                            **{k: beta[pos + 1] for pos, k in enumerate(keys)},
                        }
                    )
                else:
                    tr_w, n_eff = compute_sample_weights(train_idxs, cutoff_idx, hl)
                    alpha, fb, fb_r = select_alpha_track_v(
                        train_idxs,
                        features,
                        base_targets,
                        keys,
                        dates,
                        cfg["train_start"],
                        domain,
                        risk_key,
                        hl,
                    )
                    tr_x = [[features[i][k] for k in keys] for i in train_idxs]
                    va_x = [[features[i][k] for k in keys] for i in val_idxs]
                    fit_m = fit_qlike_glm(tr_x, tr_y, tr_w, alpha)
                    preds = predict_qlike_glm(fit_m, va_x)
                    s_meta = {
                        "n_eff": n_eff,
                        "alpha": alpha,
                        "used_fallback": fb,
                        "fallback_reason": fb_r,
                        "iterations": fit_m["iterations"],
                        "max_grad": fit_m["max_grad"],
                    }
                    v_weights_by_model[m].append(
                        {
                            "fold": fold_idx,
                            "alpha": alpha,
                            "n_eff": round(n_eff, 2),
                            "intercept_b": round(fit_m["b"], 8),
                            **{
                                k: round(fit_m["w"][pos], 8)
                                for pos, k in enumerate(keys)
                            },
                        }
                    )
                losses = [
                    qlike_loss_monotonic(p, y) for p, y in zip(preds, va_y, strict=True)
                ]
                v_preds_fold[m].append(preds)
                v_loss_fold[m].append(losses)
                v_meta_fold[m].append(s_meta)
                fold_preds[m] = preds
                fold_losses[m] = losses

            for pos, i in enumerate(val_idxs):
                tgt = base_targets[i]
                for m in TRACK_V_MODEL_SPECS:
                    v_pred_rows.append(
                        {
                            "plan_id": plan_id,
                            "comparison_role": role,
                            "track": "V",
                            "domain": domain,
                            "horizon": 20,
                            "target_id": risk_target_id,
                            "fold": fold_idx,
                            "anchor_date": tgt["anchor_date"],
                            "entry_date": tgt["entry_date"],
                            "exit_date": tgt["exit_date"],
                            "model_id": m,
                            "prediction": round(fold_preds[m][pos], 12),
                            "actual": round(va_y[pos], 12),
                            "qlike_loss": round(fold_losses[m][pos], 12),
                            "evidence_tier": EVIDENCE_TIER,
                            "strict_pit_certified": False,
                        }
                    )

        # ---- Track R (WARMUP_R = 120, identical validation set) ----
        r_masks = _build_fold_masks_with_cutoff(
            bars, regime_targets, cfg["train_start"], cfg["folds"], domain
        )
        r_probs_fold = {m: [] for m in TRACK_R_MODEL_SPECS}
        r_mbs_fold = {m: [] for m in TRACK_R_MODEL_SPECS}
        r_meta_fold = {m: [] for m in TRACK_R_MODEL_SPECS}
        r_actuals_fold = []
        r_val_idxs_fold = []
        r_fold_meta = []
        r_weights_by_model = {
            "REGIME_SOFTMAX_EXP": [],
            "REGIME_SOFTMAX_DECAY": [],
        }

        for fold_idx, vb, ve, cutoff_idx, train_idxs, val_idxs in r_masks:
            tr_y = [regime_targets[i][cls_key] for i in train_idxs]
            va_y = [regime_targets[i][cls_key] for i in val_idxs]
            r_actuals_fold.append(va_y)
            r_val_idxs_fold.append(val_idxs)
            r_fold_meta.append((fold_idx, vb, ve, len(train_idxs), len(val_idxs)))

            tr_x = [[features[i][k] for k in TRACK_R_FEATURE_KEYS] for i in train_idxs]
            va_x = [[features[i][k] for k in TRACK_R_FEATURE_KEYS] for i in val_idxs]
            fold_probs = {}
            fold_mbs = {}
            fold_nll = {}
            for m, spec in TRACK_R_MODEL_SPECS.items():
                hl = spec["half_life"]
                tr_w, n_eff = compute_sample_weights(train_idxs, cutoff_idx, hl)
                if spec["kind"] == "freq":
                    cw = [0.0, 0.0, 0.0]
                    for yi, wi in zip(tr_y, tr_w, strict=True):
                        cw[CLASSES.index(yi)] += wi
                    pi = clip_and_renormalize(cw)
                    probs_list = [pi] * len(va_y)
                    s_meta = {"n_eff": n_eff}
                else:
                    alpha, fb, fb_r = select_alpha_track_r(
                        train_idxs,
                        features,
                        regime_targets,
                        TRACK_R_FEATURE_KEYS,
                        dates,
                        cfg["train_start"],
                        domain,
                        cls_key,
                        hl,
                    )
                    fit_m = fit_softmax_l2(tr_x, tr_y, tr_w, alpha)
                    probs_list = predict_softmax_l2(fit_m, va_x)
                    s_meta = {
                        "n_eff": n_eff,
                        "alpha": alpha,
                        "used_fallback": fb,
                        "fallback_reason": fb_r,
                        "iterations": fit_m["iterations"],
                        "max_grad": fit_m["max_grad"],
                    }
                    d = fit_m["d"]
                    params = fit_m["params"]
                    r_weights_by_model[m].append(
                        {
                            "fold": fold_idx,
                            "alpha": alpha,
                            "used_fallback": fb,
                            "fallback_reason": fb_r,
                            "n_eff": round(n_eff, 2),
                            "b_flat": 0.0,
                            "b_bear": round(params[3 * d], 6),
                            "b_bull": round(params[3 * d + 1], 6),
                            "w_flat": {
                                k: round(params[j], 6)
                                for j, k in enumerate(TRACK_R_FEATURE_KEYS)
                            },
                            "w_bear": {
                                k: round(params[d + j], 6)
                                for j, k in enumerate(TRACK_R_FEATURE_KEYS)
                            },
                            "w_bull": {
                                k: round(params[2 * d + j], 6)
                                for j, k in enumerate(TRACK_R_FEATURE_KEYS)
                            },
                        }
                    )
                mbs_list = [
                    multiclass_brier_loss(p, y)
                    for p, y in zip(probs_list, va_y, strict=True)
                ]
                nll_list = [
                    multiclass_nll_loss(p, y)
                    for p, y in zip(probs_list, va_y, strict=True)
                ]
                r_probs_fold[m].append(probs_list)
                r_mbs_fold[m].append(mbs_list)
                r_meta_fold[m].append(s_meta)
                fold_probs[m] = probs_list
                fold_mbs[m] = mbs_list
                fold_nll[m] = nll_list

            for pos, i in enumerate(val_idxs):
                tgt = regime_targets[i]
                for m in TRACK_R_MODEL_SPECS:
                    p = fold_probs[m][pos]
                    r_pred_rows.append(
                        {
                            "plan_id": plan_id,
                            "comparison_role": role,
                            "track": "R",
                            "domain": domain,
                            "horizon": 20,
                            "target_id": cls_target_id,
                            "fold": fold_idx,
                            "anchor_date": tgt["anchor_date"],
                            "entry_date": tgt["entry_date"],
                            "exit_date": tgt["exit_date"],
                            "model_id": m,
                            "p_flat": round(p[0], 10),
                            "p_bear": round(p[1], 10),
                            "p_bull": round(p[2], 10),
                            "predicted_class": classify(p),
                            "actual_class": va_y[pos],
                            "mbs_loss": round(fold_mbs[m][pos], 12),
                            "nll_loss": round(fold_nll[m][pos], 12),
                            "evidence_tier": EVIDENCE_TIER,
                            "strict_pit_certified": False,
                        }
                    )

        # ---- 4 Orthogonal Primary Confirmatory Comparisons ----
        for cid, cand, ctrl in (
            ("R7-V1", "QLIKE_HAR_CC", "VMX"),
            ("R7-V2", "QLIKE_HAR_RS_DECAY", "QLIKE_HAR_CC"),
        ):
            c_row, f_rows = _summarize_comparison(
                plan_id=plan_id,
                role=role,
                track="V",
                domain=domain,
                horizon=20,
                target_id=risk_target_id,
                cid=cid,
                cand=cand,
                ctrl=ctrl,
                metric_kind="qlike_gain",
                threshold=QLIKE_THRESHOLD,
                block_main=60,
                block_sens=(40, 80),
                cand_folds=v_loss_fold[cand],
                ctrl_folds=v_loss_fold[ctrl],
                fold_meta=v_fold_meta,
                cand_solver_meta=v_meta_fold[cand],
            )
            comp_rows.append(c_row)
            fold_rows.extend(f_rows)

        for cid, cand, ctrl in (
            ("R7-R1", "REGIME_SOFTMAX_EXP", "RB_FREQ"),
            ("R7-R2", "REGIME_SOFTMAX_DECAY", "RB_FREQ_DECAY"),
        ):
            c_row, f_rows = _summarize_comparison(
                plan_id=plan_id,
                role=role,
                track="R",
                domain=domain,
                horizon=20,
                target_id=cls_target_id,
                cid=cid,
                cand=cand,
                ctrl=ctrl,
                metric_kind="mbss",
                threshold=MBSS_THRESHOLD,
                block_main=60,
                block_sens=(40, 80),
                cand_folds=r_mbs_fold[cand],
                ctrl_folds=r_mbs_fold[ctrl],
                fold_meta=r_fold_meta,
                cand_solver_meta=r_meta_fold[cand],
            )
            comp_rows.append(c_row)
            fold_rows.extend(f_rows)

        # ---- Supplementary Ablation Comparisons (CRE_LONG_6F economic + controls) ----
        for cid, track, target_id, cand, ctrl, m_kind, thr, loss_map, f_meta in (
            (
                "DIAG-V-RS-DECAY-VS-VMX",
                "V",
                risk_target_id,
                "QLIKE_HAR_RS_DECAY",
                "VMX",
                "qlike_gain",
                QLIKE_THRESHOLD,
                v_loss_fold,
                v_fold_meta,
            ),
            (
                "DIAG-V-RS-DECAY-VS-VB0",
                "V",
                risk_target_id,
                "QLIKE_HAR_RS_DECAY",
                "VB0",
                "qlike_gain",
                QLIKE_THRESHOLD,
                v_loss_fold,
                v_fold_meta,
            ),
            (
                "DIAG-V-CC-VS-VB0",
                "V",
                risk_target_id,
                "QLIKE_HAR_CC",
                "VB0",
                "qlike_gain",
                QLIKE_THRESHOLD,
                v_loss_fold,
                v_fold_meta,
            ),
            (
                "DIAG-V-RS-EXP-VS-CC",
                "V",
                risk_target_id,
                "QLIKE_HAR_RS_EXP",
                "QLIKE_HAR_CC",
                "qlike_gain",
                QLIKE_THRESHOLD,
                v_loss_fold,
                v_fold_meta,
            ),
            (
                "DIAG-V-CC-DECAY-VS-CC",
                "V",
                risk_target_id,
                "QLIKE_HAR_CC_DECAY",
                "QLIKE_HAR_CC",
                "qlike_gain",
                QLIKE_THRESHOLD,
                v_loss_fold,
                v_fold_meta,
            ),
            (
                "DIAG-V-OHLC-DECAY-VS-RS-DECAY",
                "V",
                risk_target_id,
                "QLIKE_HAR_OHLC_DECAY",
                "QLIKE_HAR_RS_DECAY",
                "qlike_gain",
                QLIKE_THRESHOLD,
                v_loss_fold,
                v_fold_meta,
            ),
            (
                "DIAG-V-OHLC-EXP-VS-RS-EXP",
                "V",
                risk_target_id,
                "QLIKE_HAR_OHLC_EXP",
                "QLIKE_HAR_RS_EXP",
                "qlike_gain",
                QLIKE_THRESHOLD,
                v_loss_fold,
                v_fold_meta,
            ),
            (
                "DIAG-R-DECAY-VS-FREQ",
                "R",
                cls_target_id,
                "REGIME_SOFTMAX_DECAY",
                "RB_FREQ",
                "mbss",
                MBSS_THRESHOLD,
                r_mbs_fold,
                r_fold_meta,
            ),
            (
                "DIAG-R-DECAY-FREQ-VS-FREQ",
                "R",
                cls_target_id,
                "RB_FREQ_DECAY",
                "RB_FREQ",
                "mbss",
                MBSS_THRESHOLD,
                r_mbs_fold,
                r_fold_meta,
            ),
            (
                "DIAG-R-DECAY-VS-EXP",
                "R",
                cls_target_id,
                "REGIME_SOFTMAX_DECAY",
                "REGIME_SOFTMAX_EXP",
                "mbss",
                MBSS_THRESHOLD,
                r_mbs_fold,
                r_fold_meta,
            ),
        ):
            s_row, _ = _summarize_comparison(
                plan_id=plan_id,
                role="SUPPLEMENTARY_DIAGNOSTIC",
                track=track,
                domain=domain,
                horizon=20,
                target_id=target_id,
                cid=cid,
                cand=cand,
                ctrl=ctrl,
                metric_kind=m_kind,
                threshold=thr,
                block_main=60,
                block_sens=(40, 80),
                cand_folds=loss_map[cand],
                ctrl_folds=loss_map[ctrl],
                fold_meta=f_meta,
            )
            supp_rows.append(s_row)

        # ---- Diagnostics (Within-Fold AND Pooled) ----
        flat_va_risk = [y for fl in v_actuals_fold for y in fl]
        for m in TRACK_V_MODEL_SPECS:
            flat_p = [p for fl in v_preds_fold[m] for p in fl]
            flat_l = [x for fl in v_loss_fold[m] for x in fl]
            rdiag = risk_diagnostics(flat_p, flat_va_risk)
            raw_fold_ics = [
                spearman_ic(pf, yf)
                for pf, yf in zip(v_preds_fold[m], v_actuals_fold, strict=True)
            ]
            fold_ics = [round(v, 6) for v in raw_fold_ics]
            fold_cals = [
                round((sum(yf) / len(yf)) / (sum(pf) / len(pf)), 4)
                for pf, yf in zip(v_preds_fold[m], v_actuals_fold, strict=True)
            ]
            diag_rows.append(
                {
                    "plan_id": plan_id,
                    "comparison_role": role,
                    "track": "V",
                    "domain": domain,
                    "horizon": 20,
                    "objective": "risk",
                    "model_id": m,
                    "n_validation": len(flat_p),
                    "mean_loss": round(sum(flat_l) / len(flat_l), 10),
                    "pooled_spearman_ic": round(spearman_ic(flat_p, flat_va_risk), 6),
                    "mean_fold_ic": round(sum(raw_fold_ics) / len(raw_fold_ics), 6),
                    "fold_ics": json.dumps(fold_ics),
                    "calibration_ratio": (
                        round(rdiag["calibration_ratio"], 6)
                        if rdiag["calibration_ratio"] is not None
                        else ""
                    ),
                    "fold_cal_ratios": json.dumps(fold_cals),
                    "tertile_risk_ratio": (
                        round(rdiag["tertile_risk_ratio"], 6)
                        if rdiag["tertile_risk_ratio"] is not None
                        else ""
                    ),
                    "mean_nll": "",
                    "balanced_accuracy": "",
                    "macro_f1": "",
                    "macro_ovr_ece": "",
                    "fold_balanced_accuracies": "",
                    "per_class_metrics": "",
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )

        flat_va_cls = [y for fl in r_actuals_fold for y in fl]
        for m in TRACK_R_MODEL_SPECS:
            flat_pr = [p for fl in r_probs_fold[m] for p in fl]
            cm = multiclass_classification_metrics(flat_va_cls, flat_pr)
            fold_bacs = []
            for pf, yf in zip(r_probs_fold[m], r_actuals_fold, strict=True):
                f_cm = multiclass_classification_metrics(yf, pf)
                fold_bacs.append(
                    round(f_cm["balanced_accuracy"], 6)
                    if f_cm["balanced_accuracy"] is not None
                    else None
                )
            diag_rows.append(
                {
                    "plan_id": plan_id,
                    "comparison_role": role,
                    "track": "R",
                    "domain": domain,
                    "horizon": 20,
                    "objective": "regime_3class",
                    "model_id": m,
                    "n_validation": len(flat_pr),
                    "mean_loss": round(cm["mean_mbs"], 10),
                    "pooled_spearman_ic": "",
                    "mean_fold_ic": "",
                    "fold_ics": "",
                    "calibration_ratio": "",
                    "fold_cal_ratios": "",
                    "tertile_risk_ratio": "",
                    "mean_nll": round(cm["mean_nll"], 10),
                    "balanced_accuracy": (
                        round(cm["balanced_accuracy"], 6)
                        if cm["balanced_accuracy"] is not None
                        else ""
                    ),
                    "macro_f1": round(cm["macro_f1"], 6),
                    "macro_ovr_ece": round(cm["macro_ovr_ece"], 6),
                    "fold_balanced_accuracies": json.dumps(fold_bacs),
                    "per_class_metrics": json.dumps(cm["per_class"], sort_keys=True),
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )

        if plan_id == "CRE_LONG_6F" and domain == "economic":
            primary_weights_log = {
                "track_v": v_weights_by_model,
                "track_r": r_weights_by_model,
            }
            primary_class_counts = {
                "total": {c: flat_va_cls.count(c) for c in CLASSES},
                "by_fold": [
                    {
                        "fold": idx + 1,
                        "n": len(yf),
                        **{c: yf.count(c) for c in CLASSES},
                    }
                    for idx, yf in enumerate(r_actuals_fold)
                ],
            }
            primary_ex_div = {
                "R7-V1": _ex_div_window_sensitivity(
                    bars,
                    actions,
                    v_val_idxs_fold,
                    v_loss_fold["QLIKE_HAR_CC"],
                    v_loss_fold["VMX"],
                    "qlike_gain",
                ),
                "R7-V2": _ex_div_window_sensitivity(
                    bars,
                    actions,
                    v_val_idxs_fold,
                    v_loss_fold["QLIKE_HAR_RS_DECAY"],
                    v_loss_fold["QLIKE_HAR_CC"],
                    "qlike_gain",
                ),
                "DIAG-V-OHLC-DECAY-VS-RS-DECAY": _ex_div_window_sensitivity(
                    bars,
                    actions,
                    v_val_idxs_fold,
                    v_loss_fold["QLIKE_HAR_OHLC_DECAY"],
                    v_loss_fold["QLIKE_HAR_RS_DECAY"],
                    "qlike_gain",
                ),
                "R7-R1": _ex_div_window_sensitivity(
                    bars,
                    actions,
                    r_val_idxs_fold,
                    r_mbs_fold["REGIME_SOFTMAX_EXP"],
                    r_mbs_fold["RB_FREQ"],
                    "mbss",
                ),
                "R7-R2": _ex_div_window_sensitivity(
                    bars,
                    actions,
                    r_val_idxs_fold,
                    r_mbs_fold["REGIME_SOFTMAX_DECAY"],
                    r_mbs_fold["RB_FREQ_DECAY"],
                    "mbss",
                ),
            }

    d1_diag = _run_d1_log_diagnostic(plan_id, bars, actions, vintage_by_id, features)
    volband_diag = _run_volband_sensitivity(plan_id, bars, base_targets, features)

    return (
        comp_rows,
        fold_rows,
        diag_rows,
        v_pred_rows,
        r_pred_rows,
        supp_rows,
        primary_weights_log,
        primary_ex_div,
        primary_class_counts,
        d1_diag,
        volband_diag,
    )


def run(output):
    for folder in (CORE_DIR, PRIOR_R03A, PRIOR_R04A):
        verify_sha256sums(folder)
    frozen_matrix_sha = verify_frozen_admission_matrix()
    reconciled, _, core_bars, cre_long_bars, all_actions, vintage_by_id = (
        load_local_panels()
    )
    core_actions = [a for a in all_actions if a["effective_ex_date"] >= CORE_START]
    cre_actions = [a for a in all_actions if a["effective_ex_date"] >= CRE_LONG_START]

    core_eval = evaluate_subset(
        "0050-m3b-v1",
        core_bars,
        core_actions,
        reconciled,
        vintage_by_id,
        min_allowed_date=CORE_START,
        expect_stitch=False,
    )
    long_eval = evaluate_subset(
        "0050-cre-long-2015-2024",
        cre_long_bars,
        cre_actions,
        reconciled,
        vintage_by_id,
        min_allowed_date=CRE_LONG_START,
        expect_stitch=True,
    )
    if not (
        core_eval["price_ok"]
        and core_eval["econ_ok"]
        and long_eval["price_ok"]
        and long_eval["econ_ok"]
    ):
        raise RuntimeError("CRE-1..CRE-7 mechanical verification failed")

    all_comp = []
    all_fold = []
    all_diag = []
    all_v_pred = []
    all_r_pred = []
    all_supp = []
    primary_weights_log = {}
    primary_ex_div = {}
    primary_class_counts = {}
    d1_diags = {}
    volband_diags = {}

    for plan_id, bars, acts in (
        ("CRE_LONG_6F", cre_long_bars, cre_actions),
        ("LEGACY_CORE_4F", core_bars, core_actions),
    ):
        (
            c_rows,
            f_rows,
            d_rows,
            vp_rows,
            rp_rows,
            s_rows,
            w_log,
            exd,
            cls_cnt,
            d1_d,
            vb_d,
        ) = run_plan_r07(plan_id, bars, acts, vintage_by_id)
        all_comp.extend(c_rows)
        all_fold.extend(f_rows)
        all_diag.extend(d_rows)
        all_v_pred.extend(vp_rows)
        all_r_pred.extend(rp_rows)
        all_supp.extend(s_rows)
        d1_diags[plan_id] = d1_d
        volband_diags[plan_id] = vb_d
        if plan_id == "CRE_LONG_6F":
            primary_weights_log = w_log
            primary_ex_div = exd
            primary_class_counts = cls_cnt

    _write_csv(output, "r07-primary-comparisons.csv", all_comp)
    _write_csv(output, "r07-fold-breakdown.csv", all_fold)
    _write_csv(output, "r07-decision-diagnostics.csv", all_diag)
    _write_csv_gz(output, "r07-track-v-predictions.csv.gz", all_v_pred)
    _write_csv_gz(output, "r07-track-r-predictions.csv.gz", all_r_pred)

    primary_conf = [
        r for r in all_comp if r["comparison_role"] == "PRIMARY_CONFIRMATORY"
    ]
    supp_primary = [
        r
        for r in all_supp
        if r["plan_id"] == "CRE_LONG_6F" and r["domain"] == "economic"
    ]

    summary = {
        "r07_id": "R07A-Endogenous-Reset-v1.1",
        "adr_reference": "decisions/ADR-039.md",
        "design_reference": "research/r07-design-proposal.md",
        "owner_decisions": {
            "R7-Q1": "A (fixed ±2% economic band)",
            "R7-Q2": "A (CRE-5 unchanged; QLIKE_HAR_RS_DECAY primary)",
            "R7-Q3": "A (fixed half-life 504 sessions)",
            "R7-Q4": "A (split R07A pure predictive vs R07B economic)",
        },
        "evidence_tier": EVIDENCE_TIER,
        "strict_pit_certified": False,
        "frozen_dataset_admission_matrix_sha256": frozen_matrix_sha,
        "frozen_dataset_admission_matrix_unchanged": True,
        "new_strict_pit_observations": 0,
        "decision_contract": "DC1 (18:00 Asia/Taipei)",
        "cre_verification": {
            "0050-m3b-v1": {
                "price_ok": core_eval["price_ok"],
                "econ_ok": core_eval["econ_ok"],
            },
            "0050-cre-long-2015-2024": {
                "price_ok": long_eval["price_ok"],
                "econ_ok": long_eval["econ_ok"],
            },
        },
        "bootstrap": {
            "seed": BOOTSTRAP_SEED,
            "draws": BOOTSTRAP_DRAWS,
            "family_size": FAMILY_SIZE,
            "bonferroni_ci_level": "98.75%",
            "block_main": 60,
            "block_sensitivity": [40, 80],
        },
        "primary_confirmatory_results": [
            {
                "comparison_id": r["comparison_id"],
                "track": r["track"],
                "target_id": r["target_id"],
                "candidate_model": r["candidate_model"],
                "control_model": r["control_model"],
                "n_validation": r["n_validation"],
                "point_estimate": r["point_estimate"],
                "ci95_low": r["ci95_low"],
                "ci95_high": r["ci95_high"],
                "bonf9875_low": r["bonf9875_low"],
                "bonf9875_high": r["bonf9875_high"],
                "positive_folds": f"{r['positive_folds']}/{r['total_folds']}",
                "min_lofo_estimate": r["min_lofo_estimate"],
                "formal_pass": r["formal_pass"],
            }
            for r in primary_conf
        ],
        "supplementary_ablations_cre_long_economic": [
            {
                "comparison_id": r["comparison_id"],
                "track": r["track"],
                "candidate_model": r["candidate_model"],
                "control_model": r["control_model"],
                "point_estimate": r["point_estimate"],
                "ci95_low": r["ci95_low"],
                "ci95_high": r["ci95_high"],
                "bonf9875_low": r["bonf9875_low"],
                "bonf9875_high": r["bonf9875_high"],
                "positive_folds": f"{r['positive_folds']}/{r['total_folds']}",
                "min_lofo_estimate": r["min_lofo_estimate"],
            }
            for r in supp_primary
        ],
        "regime_validation_class_counts_cre_long_economic": primary_class_counts,
        "fitted_weights_cre_long_economic": primary_weights_log,
        "ex_div_sensitivity_cre_long_economic": primary_ex_div,
        "diag_d1_log_h5": d1_diags,
        "diag_volband_h20": volband_diags,
        "any_primary_formal_pass": any(r["formal_pass"] for r in primary_conf),
        "any_control_formal_pass": any(
            r["formal_pass"]
            for r in all_comp
            if r["comparison_role"] != "PRIMARY_CONFIRMATORY"
        ),
        "r06b_authorized": False,
        "r07b_authorized": False,
        "e09_holdout_untouched": True,
    }
    (output / "r07-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1])
    target.mkdir(parents=True)
    run(target)
