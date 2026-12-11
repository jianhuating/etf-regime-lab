"""R05 (ADR-035): Downside event (H5 T3-X-ER) & semi-variance (H20) evaluation."""

import csv
import gzip
import io
import json
import math
import random
from pathlib import Path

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
    parse_t3_timestamp,
    verify_frozen_admission_matrix,
    verify_sha256sums,
)
from scripts.r04_pit import local_at
from scripts.r04_stage_b import (
    PLANS,
    _average_ranks,
    _quantile,
    _solve_linear_system,
    fit_nnls,
    predict_linear,
    spearman_ic,
)

PROB_CLIP = 1e-6
PRED_FLOOR = 1e-8
TARGET_FLOOR = 1e-12
NNLS_FEATURE_SCALE = 1e4
LOGISTIC_LAMBDA = 1.0
BOOTSTRAP_SEED = 20261209
BOOTSTRAP_DRAWS = 5000
FAMILY_SIZE = 6
D1_BSS_THRESHOLD = 0.02
D2_QLIKE_THRESHOLD = 0.01
FOLD_POSITIVE_MIN_FRACTION = 0.75
WARMUP_L = 60

D1_COMPARISONS = (
    ("R5-D1", "LR_RV20", "DB0"),
    ("R5-D2", "LR_RVN20", "LR_RV20"),
    ("R5-D3", "LR_MULTI", "LR_RV20"),
)

D2_COMPARISONS = (
    ("R5-S1", "SB_RVN20", "SB0"),
    ("R5-S2", "SM_RVN20", "SB_RVN20"),
    ("R5-S3", "SM_MULTI", "SM_RVN20"),
)


def compute_r05_features(bars):
    """Compute strictly causal P0/P1 price features at anchor idx >= 60."""
    closes = [float(r["close"]) for r in bars]
    n = len(closes)
    daily_r = [0.0]
    daily_sq = [0.0]
    daily_neg_sq = [0.0]
    for idx in range(1, n):
        ret = closes[idx] / closes[idx - 1] - 1.0
        daily_r.append(ret)
        daily_sq.append(ret * ret)
        neg = min(ret, 0.0)
        daily_neg_sq.append(neg * neg)

    features = [None] * n
    for idx in range(WARMUP_L, n):
        features[idx] = {
            "M20": closes[idx] / closes[idx - 20] - 1.0,
            "RV5": sum(daily_sq[idx - 4 : idx + 1]) / 5.0,
            "RV20": sum(daily_sq[idx - 19 : idx + 1]) / 20.0,
            "RV60": sum(daily_sq[idx - 59 : idx + 1]) / 60.0,
            "RVN20": sum(daily_neg_sq[idx - 19 : idx + 1]) / 20.0,
        }
    return features


def _index_actions(actions, vintage_by_id):
    cash_by_date = {}
    avail_by_date = {}
    for act in actions:
        ex_d = act["effective_ex_date"]
        cash = float(act["gross_cash"])
        ts = (
            parse_t3_timestamp(vintage_by_id.get(act["action_id"], ""))
            if act.get("C3") == "True"
            else None
        )
        cash_by_date[ex_d] = cash_by_date.get(ex_d, 0.0) + cash
        avail_by_date.setdefault(ex_d, []).append(ts)
    return cash_by_date, avail_by_date


def compute_d1_targets(bars, actions, vintage_by_id):
    """Compute H5 T3-X-ER (economic) & T3-X (price) binary downside event targets."""
    n = len(bars)
    dates = [r["date"] for r in bars]
    opens = [float(r["open"]) for r in bars]
    closes = [float(r["close"]) for r in bars]
    cash_by_date, avail_by_date = _index_actions(actions, vintage_by_id)

    targets = [None] * n
    for idx in range(WARMUP_L, n - 5):
        entry_idx = idx + 1
        end_idx = idx + 5
        entry_open = opens[entry_idx]
        obs_end_date = dates[end_idx]

        cum_cash = 0.0
        min_price_rel = closes[entry_idx] / entry_open - 1.0
        min_econ_rel = min_price_rel
        event_avails = []
        for step in range(1, 5):
            j = entry_idx + step
            d_j = dates[j]
            if d_j in cash_by_date:
                cum_cash += cash_by_date[d_j]
                event_avails.extend(avail_by_date[d_j])
            p_rel = closes[j] / entry_open - 1.0
            e_rel = (closes[j] + cum_cash) / entry_open - 1.0
            min_price_rel = min(min_price_rel, p_rel)
            min_econ_rel = min(min_econ_rel, e_rel)

        targets[idx] = {
            "anchor_date": dates[idx],
            "entry_date": dates[entry_idx],
            "obs_end_date": obs_end_date,
            "observation_end_ts": local_at(obs_end_date, "13:30"),
            "event_avails": event_avails,
            "price_target": 1.0 if min_price_rel <= -0.02 else 0.0,
            "economic_target": 1.0 if min_econ_rel <= -0.02 else 0.0,
        }
    return targets


def compute_d2_targets(bars, actions, vintage_by_id):
    """Compute H20 economic_open_semivar & open_semivar (obs_end = date[i+20] 13:30)."""
    n = len(bars)
    dates = [r["date"] for r in bars]
    opens = [float(r["open"]) for r in bars]
    closes = [float(r["close"]) for r in bars]
    cash_by_date, avail_by_date = _index_actions(actions, vintage_by_id)

    targets = [None] * n
    for idx in range(WARMUP_L, n - 20):
        entry_idx = idx + 1
        end_idx = idx + 20
        obs_end_date = dates[end_idx]

        d1 = closes[entry_idx] / opens[entry_idx] - 1.0
        neg1 = min(d1, 0.0)
        price_sum = neg1 * neg1
        econ_sum = neg1 * neg1
        event_avails = []

        for j in range(entry_idx + 1, end_idx + 1):
            d_j = dates[j]
            dr_price = closes[j] / closes[j - 1] - 1.0
            cash_j = cash_by_date.get(d_j, 0.0)
            if d_j in avail_by_date:
                event_avails.extend(avail_by_date[d_j])
            dr_econ = (closes[j] + cash_j) / closes[j - 1] - 1.0
            np_j = min(dr_price, 0.0)
            ne_j = min(dr_econ, 0.0)
            price_sum += np_j * np_j
            econ_sum += ne_j * ne_j

        targets[idx] = {
            "anchor_date": dates[idx],
            "entry_date": dates[entry_idx],
            "obs_end_date": obs_end_date,
            "observation_end_ts": local_at(obs_end_date, "13:30"),
            "event_avails": event_avails,
            "price_target": price_sum / 20.0,
            "economic_target": econ_sum / 20.0,
        }
    return targets


def _clip_prob(p):
    return min(max(p, PROB_CLIP), 1.0 - PROB_CLIP)


def _sigmoid(eta):
    if eta >= 0.0:
        z = math.exp(-eta)
        return 1.0 / (1.0 + z)
    z = math.exp(eta)
    return z / (1.0 + z)


def fit_logistic_l2(raw_x, y, lam=LOGISTIC_LAMBDA):
    """Fit L2-regularized logistic regression (unpenalized intercept, sum-NLL lambda)."""
    if not raw_x:
        raise ValueError("empty logistic training set")
    n = len(raw_x)
    d = len(raw_x[0])

    means = [sum(row[j] for row in raw_x) / n for j in range(d)]
    scales = []
    for j in range(d):
        var = sum((row[j] - means[j]) ** 2 for row in raw_x) / n
        std = math.sqrt(var)
        scales.append(std if std > 1e-12 else 1.0)

    z_mat = [[(row[j] - means[j]) / scales[j] for j in range(d)] for row in raw_x]

    p0 = _clip_prob(sum(y) / n)
    w = [0.0] * d
    b = math.log(p0 / (1.0 - p0))

    def eval_state(weights, bias):
        nll = 0.0
        probs = [0.0] * n
        for idx in range(n):
            eta = bias + sum(weights[j] * z_mat[idx][j] for j in range(d))
            nll += max(eta, 0.0) - y[idx] * eta + math.log1p(math.exp(-abs(eta)))
            probs[idx] = _sigmoid(eta)
        obj = nll / n + (lam / (2.0 * n)) * sum(wj * wj for wj in weights)
        return obj, probs

    def grad_hess(weights, probs):
        grad = [0.0] * (d + 1)
        hess = [[0.0] * (d + 1) for _ in range(d + 1)]
        for idx in range(n):
            err = probs[idx] - y[idx]
            wt = probs[idx] * (1.0 - probs[idx])
            zi = z_mat[idx]
            grad[d] += err
            hess[d][d] += wt
            for j in range(d):
                zj = zi[j]
                grad[j] += err * zj
                hess[j][d] += wt * zj
                hess[d][j] += wt * zj
                for k in range(j, d):
                    hess[j][k] += wt * zj * zi[k]
        for j in range(d):
            grad[j] = (grad[j] + lam * weights[j]) / n
            hess[j][d] /= n
            hess[d][j] /= n
            for k in range(j, d):
                val = hess[j][k] / n + (lam / n if j == k else 0.0)
                hess[j][k] = val
                hess[k][j] = val
        grad[d] /= n
        hess[d][d] = hess[d][d] / n + 1e-12
        return grad, hess

    for _ in range(100):
        obj, probs = eval_state(w, b)
        grad, hess = grad_hess(w, probs)
        if max(abs(g) for g in grad) <= 1e-10:
            return {"w": w, "b": b, "means": means, "scales": scales}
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

        alpha = 1.0
        accepted = False
        while alpha >= 1e-12:
            w_try = [w[j] + alpha * step[j] for j in range(d)]
            b_try = b + alpha * step[d]
            obj_try, _ = eval_state(w_try, b_try)
            # Allow 1-2 ULPs of float64 rounding when quadratic step is near machine precision.
            if obj_try <= obj + 1e-4 * alpha * slope or (
                alpha == 1.0
                and abs(slope) <= 1e-12
                and obj_try <= obj + 1e-14 * max(1.0, abs(obj))
            ):
                w, b = w_try, b_try
                accepted = True
                break
            alpha *= 0.5
        if not accepted:
            raise RuntimeError(
                "logistic L2 Armijo line search failed to decrease objective"
            )

    _, probs = eval_state(w, b)
    grad, _ = grad_hess(w, probs)
    if max(abs(g) for g in grad) > 1e-10:
        raise RuntimeError(
            f"logistic L2 Newton-Raphson did not converge: max_grad={max(abs(g) for g in grad):.3e}"
        )
    return {"w": w, "b": b, "means": means, "scales": scales}


def predict_logistic(model, raw_x):
    w = model["w"]
    b = model["b"]
    means = model["means"]
    scales = model["scales"]
    d = len(w)
    out = []
    for row in raw_x:
        eta = b + sum(w[j] * ((row[j] - means[j]) / scales[j]) for j in range(d))
        out.append(_clip_prob(_sigmoid(eta)))
    return out


def fit_nnls_scaled(design_rows, targets, scale=NNLS_FEATURE_SCALE):
    """Solve exact 2^p NNLS with positive feature scaling on slopes for conditioning."""
    scaled_rows = [[row[0], *(v * scale for v in row[1:])] for row in design_rows]
    beta_scaled = fit_nnls(scaled_rows, targets)
    return [beta_scaled[0], *(b * scale for b in beta_scaled[1:])]


def qlike_loss_monotonic(v_hat, y):
    pred_eff = max(v_hat, PRED_FLOOR)
    y_eff = max(y, TARGET_FLOOR)
    ratio = y_eff / pred_eff
    return ratio - math.log(ratio) - 1.0


def brier_skill(cand_losses, ctrl_losses):
    ctrl_bs = sum(ctrl_losses) / len(ctrl_losses)
    if ctrl_bs <= 0.0:
        return 0.0
    cand_bs = sum(cand_losses) / len(cand_losses)
    return 1.0 - cand_bs / ctrl_bs


def mean_paired_gain(cand_losses, ctrl_losses):
    return sum(c - x for x, c in zip(cand_losses, ctrl_losses, strict=True)) / len(
        cand_losses
    )


def _prefix_ext(arr):
    ext = [*arr, *arr]
    pref = [0.0] * (len(ext) + 1)
    acc = 0.0
    for idx, val in enumerate(ext, 1):
        acc += val
        pref[idx] = acc
    return pref


def circular_block_bootstrap_r05(
    fold_pairs,
    *,
    metric_kind,
    block_len,
    n_boot=BOOTSTRAP_DRAWS,
    seed=BOOTSTRAP_SEED,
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
        if metric_kind == "brier_skill":
            stat = 1.0 - cand_sum / ctrl_sum if ctrl_sum > 0.0 else 0.0
        elif metric_kind == "qlike_gain":
            stat = (ctrl_sum - cand_sum) / total_n
        else:
            raise ValueError(f"unknown metric_kind: {metric_kind}")
        replicates.append(stat)

    replicates.sort()
    bonf_alpha_half = 0.05 / (2.0 * FAMILY_SIZE)
    return {
        "ci95_low": _quantile(replicates, 0.025),
        "ci95_high": _quantile(replicates, 0.975),
        "bonf_low": _quantile(replicates, bonf_alpha_half),
        "bonf_high": _quantile(replicates, 1.0 - bonf_alpha_half),
    }


def roc_auc_tie_aware(preds, y_binary):
    n_pos = sum(1 for y in y_binary if y > 0.5)
    n_neg = len(y_binary) - n_pos
    if n_pos == 0 or n_neg == 0:
        return 0.5
    ranks = _average_ranks(preds)
    pos_rank_sum = sum(r for r, y in zip(ranks, y_binary, strict=True) if y > 0.5)
    return (pos_rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def ece_10bin(preds, y_binary):
    bins_p = [[] for _ in range(10)]
    bins_y = [[] for _ in range(10)]
    for p, y in zip(preds, y_binary, strict=True):
        idx = min(int(p * 10.0), 9)
        bins_p[idx].append(p)
        bins_y[idx].append(y)
    n = len(preds)
    ece = 0.0
    for bp, by in zip(bins_p, bins_y, strict=True):
        if bp:
            ece += (len(bp) / n) * abs(sum(by) / len(by) - sum(bp) / len(bp))
    return ece


def semivar_diagnostics(preds, actuals):
    mean_pred = sum(preds) / len(preds)
    mean_real = sum(actuals) / len(actuals)
    cal_ratio = mean_real / mean_pred if mean_pred > 0.0 else None
    if len(preds) < 3 or len(set(preds)) <= 1:
        return {"calibration_ratio": cal_ratio, "tertile_risk_ratio": 1.0}
    k = len(preds) // 3
    ordered = sorted(zip(preds, actuals, strict=True), key=lambda x: x[0])
    bot_mean = sum(y for _, y in ordered[:k]) / k
    top_mean = sum(y for _, y in ordered[-k:]) / k
    ratio = top_mean / bot_mean if bot_mean > 0.0 else None
    return {"calibration_ratio": cal_ratio, "tertile_risk_ratio": ratio}


def evaluate_r05_gate(
    *,
    point_estimate,
    threshold,
    bonf_ci_low,
    fold_estimates,
    lofo_estimates,
):
    pos_folds = sum(v > 0.0 for v in fold_estimates)
    fold_frac = pos_folds / len(fold_estimates) if fold_estimates else 0.0
    min_lofo = min(lofo_estimates) if lofo_estimates else 0.0
    point_ok = point_estimate >= threshold
    bonf_gt_zero = bonf_ci_low > 0.0
    folds_ok = fold_frac >= FOLD_POSITIVE_MIN_FRACTION
    lofo_ok = min_lofo > 0.0
    return {
        "point_meets_threshold": point_ok,
        "bonf_low_above_zero": bonf_gt_zero,
        "bonf_low_meets_threshold": bonf_ci_low >= threshold,
        "positive_folds": pos_folds,
        "total_folds": len(fold_estimates),
        "fold_fraction_ok": folds_ok,
        "min_lofo_estimate": min_lofo,
        "all_lofo_positive": lofo_ok,
        "formal_pass": point_ok and bonf_gt_zero and folds_ok and lofo_ok,
    }


def _build_fold_masks(bars, targets, train_start, folds, domain):
    dates = [r["date"] for r in bars]
    is_econ = domain == "economic"
    fold_data = []
    for fold_idx, (val_begin, val_end) in enumerate(folds, 1):
        train_sessions = [d for d in dates if train_start <= d < val_begin]
        train_cutoff = local_at(train_sessions[-1], "18:00")
        train_idxs = []
        val_idxs = []
        for idx, tgt in enumerate(targets):
            if tgt is None:
                continue
            a_date = tgt["anchor_date"]
            e_date = tgt["obs_end_date"]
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
        fold_data.append((fold_idx, val_begin, val_end, train_idxs, val_idxs))
    return fold_data


def _d1_feature_keys(model_id):
    return {
        "LR_RV20": ("RV20",),
        "LR_RVN20": ("RVN20",),
        "LR_MULTI": ("RV5", "RV20", "RV60", "RVN20", "M20"),
    }[model_id]


def _d2_feature_keys(model_id):
    return {
        "SM_RVN20": ("RVN20",),
        "SM_MULTI": ("RV5", "RV20", "RV60", "RVN20"),
    }[model_id]


def _fit_predict_d1(model_id, train_feats, train_y, val_feats):
    if model_id == "DB0":
        p = _clip_prob(sum(train_y) / len(train_y))
        return [p] * len(val_feats)
    keys = _d1_feature_keys(model_id)
    tr_x = [[f[k] for k in keys] for f in train_feats]
    va_x = [[f[k] for k in keys] for f in val_feats]
    model = fit_logistic_l2(tr_x, train_y, lam=LOGISTIC_LAMBDA)
    return predict_logistic(model, va_x)


def _fit_predict_d2(model_id, train_feats, train_y, val_feats):
    if model_id == "SB0":
        v = max(sum(train_y) / len(train_y), PRED_FLOOR)
        return [v] * len(val_feats)
    if model_id == "SB_RVN20":
        return [max(f["RVN20"], PRED_FLOOR) for f in val_feats]
    keys = _d2_feature_keys(model_id)
    tr_x = [[1.0, *(f[k] for k in keys)] for f in train_feats]
    va_x = [[1.0, *(f[k] for k in keys)] for f in val_feats]
    beta = fit_nnls_scaled(tr_x, train_y)
    return predict_linear(va_x, beta, floor=PRED_FLOOR)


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
):
    flat_cand = [x for fl in cand_folds for x in fl]
    flat_ctrl = [x for fl in ctrl_folds for x in fl]
    if metric_kind == "brier_skill":
        point = brier_skill(flat_cand, flat_ctrl)
        fold_est = [
            brier_skill(cf, rf) for cf, rf in zip(cand_folds, ctrl_folds, strict=True)
        ]
        lofo_est = [
            brier_skill(
                [x for j, fl in enumerate(cand_folds) if j != omit for x in fl],
                [x for j, fl in enumerate(ctrl_folds) if j != omit for x in fl],
            )
            for omit in range(len(cand_folds))
        ]
    else:
        point = mean_paired_gain(flat_cand, flat_ctrl)
        fold_est = [
            mean_paired_gain(cf, rf)
            for cf, rf in zip(cand_folds, ctrl_folds, strict=True)
        ]
        lofo_est = [
            mean_paired_gain(
                [x for j, fl in enumerate(cand_folds) if j != omit for x in fl],
                [x for j, fl in enumerate(ctrl_folds) if j != omit for x in fl],
            )
            for omit in range(len(cand_folds))
        ]

    fold_pairs = list(zip(cand_folds, ctrl_folds, strict=True))
    ci_main = circular_block_bootstrap_r05(
        fold_pairs, metric_kind=metric_kind, block_len=block_main
    )
    ci_short = circular_block_bootstrap_r05(
        fold_pairs, metric_kind=metric_kind, block_len=block_sens[0]
    )
    ci_long = circular_block_bootstrap_r05(
        fold_pairs, metric_kind=metric_kind, block_len=block_sens[1]
    )
    gate = evaluate_r05_gate(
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
        "bonf99167_low": round(ci_main["bonf_low"], 8),
        "bonf99167_high": round(ci_main["bonf_high"], 8),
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
    fold_rows = [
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
            "n_validation": n_val,
            "cand_mean_loss": round(sum(cf) / len(cf), 10),
            "ctrl_mean_loss": round(sum(rf) / len(rf), 10),
            "fold_estimate": round(est, 8),
            "evidence_tier": EVIDENCE_TIER,
            "strict_pit_certified": False,
        }
        for (f_idx, vb, ve, n_tr, n_val), est, cf, rf in zip(
            fold_meta, fold_est, cand_folds, ctrl_folds, strict=True
        )
    ]
    return comp_row, fold_rows


def run_plan(plan_id, bars, actions):
    raise AssertionError("vintage_by_id required")  # pragma: no cover


def run_plan_r05(plan_id, bars, actions, vintage_by_id):
    cfg = PLANS[plan_id]
    features = compute_r05_features(bars)
    d1_targets = compute_d1_targets(bars, actions, vintage_by_id)
    d2_targets = compute_d2_targets(bars, actions, vintage_by_id)

    comp_rows = []
    fold_rows = []
    diag_rows = []
    pred_rows = []
    supp_d2 = []

    d1_models = ("DB0", "LR_RV20", "LR_RVN20", "LR_MULTI")
    d2_models = ("SB0", "SB_RVN20", "SM_RVN20", "SM_MULTI")

    for domain in ("economic", "price"):
        if plan_id == "CRE_LONG_6F":
            role = "PRIMARY_CONFIRMATORY" if domain == "economic" else "PRICE_CONTROL"
        else:
            role = (
                "CONTINUITY_CONTROL"
                if domain == "economic"
                else "CONTINUITY_PRICE_CONTROL"
            )
        t_key = "economic_target" if domain == "economic" else "price_target"

        # --- Track D1: H5 T3-X-ER / T3-X ---
        d1_id = "T3-X-ER" if domain == "economic" else "T3-X"
        d1_masks = _build_fold_masks(
            bars, d1_targets, cfg["train_start"], cfg["folds"], domain
        )
        d1_preds_fold = {m: [] for m in d1_models}
        d1_loss_fold = {m: [] for m in d1_models}
        d1_actuals_fold = []
        d1_meta = []

        for f_idx, vb, ve, tr_idxs, va_idxs in d1_masks:
            tr_f = [features[i] for i in tr_idxs]
            va_f = [features[i] for i in va_idxs]
            tr_y = [d1_targets[i][t_key] for i in tr_idxs]
            va_y = [d1_targets[i][t_key] for i in va_idxs]
            d1_actuals_fold.append(va_y)
            d1_meta.append((f_idx, vb, ve, len(tr_idxs), len(va_idxs)))

            fold_cache = {}
            for m in d1_models:
                preds = _fit_predict_d1(m, tr_f, tr_y, va_f)
                losses = [(p - y) ** 2 for p, y in zip(preds, va_y, strict=True)]
                d1_preds_fold[m].append(preds)
                d1_loss_fold[m].append(losses)
                fold_cache[m] = (preds, losses)

            for pos, i in enumerate(va_idxs):
                tgt = d1_targets[i]
                for m in d1_models:
                    p, l_val = fold_cache[m]
                    pred_rows.append(
                        {
                            "plan_id": plan_id,
                            "comparison_role": role,
                            "track": "D1",
                            "domain": domain,
                            "horizon": 5,
                            "target_id": d1_id,
                            "fold": f_idx,
                            "anchor_date": tgt["anchor_date"],
                            "entry_date": tgt["entry_date"],
                            "obs_end_date": tgt["obs_end_date"],
                            "model_id": m,
                            "prediction": round(p[pos], 10),
                            "actual": int(va_y[pos]),
                            "loss": round(l_val[pos], 12),
                            "evidence_tier": EVIDENCE_TIER,
                            "strict_pit_certified": False,
                        }
                    )

        for cid, cand, ctrl in D1_COMPARISONS:
            c_row, f_rows = _summarize_comparison(
                plan_id=plan_id,
                role=role,
                track="D1",
                domain=domain,
                horizon=5,
                target_id=d1_id,
                cid=cid,
                cand=cand,
                ctrl=ctrl,
                metric_kind="brier_skill",
                threshold=D1_BSS_THRESHOLD,
                block_main=20,
                block_sens=(10, 40),
                cand_folds=d1_loss_fold[cand],
                ctrl_folds=d1_loss_fold[ctrl],
                fold_meta=d1_meta,
            )
            comp_rows.append(c_row)
            fold_rows.extend(f_rows)

        flat_d1_y = [x for fl in d1_actuals_fold for x in fl]
        for m in d1_models:
            flat_p = [x for fl in d1_preds_fold[m] for x in fl]
            flat_l = [x for fl in d1_loss_fold[m] for x in fl]
            logloss = -sum(
                y * math.log(p) + (1.0 - y) * math.log(1.0 - p)
                for p, y in zip(flat_p, flat_d1_y, strict=True)
            ) / len(flat_p)
            diag_rows.append(
                {
                    "plan_id": plan_id,
                    "comparison_role": role,
                    "track": "D1",
                    "domain": domain,
                    "horizon": 5,
                    "objective": "downside_event",
                    "model_id": m,
                    "n_validation": len(flat_p),
                    "mean_prediction": round(sum(flat_p) / len(flat_p), 8),
                    "mean_actual": round(sum(flat_d1_y) / len(flat_d1_y), 8),
                    "mean_loss": round(sum(flat_l) / len(flat_l), 10),
                    "mean_logloss": round(logloss, 8),
                    "roc_auc": round(roc_auc_tie_aware(flat_p, flat_d1_y), 6),
                    "spearman_ic": round(spearman_ic(flat_p, flat_d1_y), 6),
                    "ece_10bin": round(ece_10bin(flat_p, flat_d1_y), 6),
                    "calibration_ratio": "",
                    "tertile_risk_ratio": "",
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )

        # --- Track D2: H20 economic_open_semivar / open_semivar ---
        d2_id = "economic_open_semivar" if domain == "economic" else "open_semivar"
        d2_masks = _build_fold_masks(
            bars, d2_targets, cfg["train_start"], cfg["folds"], domain
        )
        d2_preds_fold = {m: [] for m in d2_models}
        d2_loss_fold = {m: [] for m in d2_models}
        d2_actuals_fold = []
        d2_meta = []

        for f_idx, vb, ve, tr_idxs, va_idxs in d2_masks:
            tr_f = [features[i] for i in tr_idxs]
            va_f = [features[i] for i in va_idxs]
            tr_y = [d2_targets[i][t_key] for i in tr_idxs]
            va_y = [d2_targets[i][t_key] for i in va_idxs]
            d2_actuals_fold.append(va_y)
            d2_meta.append((f_idx, vb, ve, len(tr_idxs), len(va_idxs)))

            fold_cache = {}
            for m in d2_models:
                preds = _fit_predict_d2(m, tr_f, tr_y, va_f)
                losses = [
                    qlike_loss_monotonic(p, y) for p, y in zip(preds, va_y, strict=True)
                ]
                d2_preds_fold[m].append(preds)
                d2_loss_fold[m].append(losses)
                fold_cache[m] = (preds, losses)

            for pos, i in enumerate(va_idxs):
                tgt = d2_targets[i]
                for m in d2_models:
                    p, l_val = fold_cache[m]
                    pred_rows.append(
                        {
                            "plan_id": plan_id,
                            "comparison_role": role,
                            "track": "D2",
                            "domain": domain,
                            "horizon": 20,
                            "target_id": d2_id,
                            "fold": f_idx,
                            "anchor_date": tgt["anchor_date"],
                            "entry_date": tgt["entry_date"],
                            "obs_end_date": tgt["obs_end_date"],
                            "model_id": m,
                            "prediction": round(p[pos], 12),
                            "actual": round(va_y[pos], 12),
                            "loss": round(l_val[pos], 12),
                            "evidence_tier": EVIDENCE_TIER,
                            "strict_pit_certified": False,
                        }
                    )

        for cid, cand, ctrl in D2_COMPARISONS:
            c_row, f_rows = _summarize_comparison(
                plan_id=plan_id,
                role=role,
                track="D2",
                domain=domain,
                horizon=20,
                target_id=d2_id,
                cid=cid,
                cand=cand,
                ctrl=ctrl,
                metric_kind="qlike_gain",
                threshold=D2_QLIKE_THRESHOLD,
                block_main=60,
                block_sens=(40, 80),
                cand_folds=d2_loss_fold[cand],
                ctrl_folds=d2_loss_fold[ctrl],
                fold_meta=d2_meta,
            )
            comp_rows.append(c_row)
            fold_rows.extend(f_rows)

        # Supplementary D2 comparisons (SM_MULTI vs SB_RVN20 and SM_MULTI vs SB0)
        for supp_id, cand, ctrl in (
            ("DIAG-S-MULTI-VS-PERSIST", "SM_MULTI", "SB_RVN20"),
            ("DIAG-S-MULTI-VS-MEAN", "SM_MULTI", "SB0"),
        ):
            s_row, _ = _summarize_comparison(
                plan_id=plan_id,
                role="SUPPLEMENTARY_DIAGNOSTIC",
                track="D2",
                domain=domain,
                horizon=20,
                target_id=d2_id,
                cid=supp_id,
                cand=cand,
                ctrl=ctrl,
                metric_kind="qlike_gain",
                threshold=D2_QLIKE_THRESHOLD,
                block_main=60,
                block_sens=(40, 80),
                cand_folds=d2_loss_fold[cand],
                ctrl_folds=d2_loss_fold[ctrl],
                fold_meta=d2_meta,
            )
            supp_d2.append(s_row)

        flat_d2_y = [x for fl in d2_actuals_fold for x in fl]
        for m in d2_models:
            flat_p = [x for fl in d2_preds_fold[m] for x in fl]
            flat_l = [x for fl in d2_loss_fold[m] for x in fl]
            diag = semivar_diagnostics(flat_p, flat_d2_y)
            diag_rows.append(
                {
                    "plan_id": plan_id,
                    "comparison_role": role,
                    "track": "D2",
                    "domain": domain,
                    "horizon": 20,
                    "objective": "semivariance",
                    "model_id": m,
                    "n_validation": len(flat_p),
                    "mean_prediction": round(sum(flat_p) / len(flat_p), 10),
                    "mean_actual": round(sum(flat_d2_y) / len(flat_d2_y), 10),
                    "mean_loss": round(sum(flat_l) / len(flat_l), 10),
                    "mean_logloss": "",
                    "roc_auc": "",
                    "spearman_ic": round(spearman_ic(flat_p, flat_d2_y), 6),
                    "ece_10bin": "",
                    "calibration_ratio": round(diag["calibration_ratio"], 6)
                    if diag["calibration_ratio"] is not None
                    else "",
                    "tertile_risk_ratio": round(diag["tertile_risk_ratio"], 6)
                    if diag["tertile_risk_ratio"] is not None
                    else "",
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )

    return comp_rows, fold_rows, diag_rows, pred_rows, supp_d2


def _write_csv(output, name, rows_data):
    records = list(rows_data)
    columns = list(dict.fromkeys(k for r in records for k in r))
    with (output / name).open("x", newline="") as f:
        writer = csv.DictWriter(f, columns)
        writer.writeheader()
        writer.writerows(records)


def _write_csv_gz(output, name, rows_data):
    records = list(rows_data)
    columns = list(dict.fromkeys(k for r in records for k in r))
    with (
        (output / name).open("xb") as raw,
        gzip.GzipFile(
            filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=2
        ) as zf,
        io.TextIOWrapper(zf, encoding="utf-8", newline="") as buf,
    ):
        writer = csv.DictWriter(buf, columns)
        writer.writeheader()
        writer.writerows(records)


def run(output):
    for folder in (CORE_DIR, PRIOR_R03A, PRIOR_R04A):
        verify_sha256sums(folder)
    frozen_matrix_sha = verify_frozen_admission_matrix()

    reconciled, _, core_bars, cre_long_bars, all_actions, vintage_by_id = (
        load_local_panels()
    )
    core_eval = evaluate_subset(
        "0050-m3b-v1",
        core_bars,
        [a for a in all_actions if a["effective_ex_date"] >= CORE_START],
        reconciled,
        vintage_by_id,
        min_allowed_date=CORE_START,
        expect_stitch=False,
    )
    long_eval = evaluate_subset(
        "0050-cre-long-2015-2024",
        cre_long_bars,
        [a for a in all_actions if a["effective_ex_date"] >= CRE_LONG_START],
        reconciled,
        vintage_by_id,
        min_allowed_date=CRE_LONG_START,
        expect_stitch=True,
    )
    assert core_eval["price_ok"] and core_eval["econ_ok"]
    assert long_eval["price_ok"] and long_eval["econ_ok"]

    all_comp = []
    all_fold = []
    all_diag = []
    all_pred = []
    all_supp_d2 = []

    for plan_id, bars, acts in (
        (
            "CRE_LONG_6F",
            cre_long_bars,
            [a for a in all_actions if a["effective_ex_date"] >= CRE_LONG_START],
        ),
        (
            "LEGACY_CORE_4F",
            core_bars,
            [a for a in all_actions if a["effective_ex_date"] >= CORE_START],
        ),
    ):
        c_rows, f_rows, d_rows, p_rows, s_rows = run_plan_r05(
            plan_id, bars, acts, vintage_by_id
        )
        all_comp.extend(c_rows)
        all_fold.extend(f_rows)
        all_diag.extend(d_rows)
        all_pred.extend(p_rows)
        all_supp_d2.extend(s_rows)

    _write_csv(output, "r05-primary-comparisons.csv", all_comp)
    _write_csv(output, "r05-fold-breakdown.csv", all_fold)
    _write_csv(output, "r05-decision-diagnostics.csv", all_diag)
    _write_csv_gz(output, "r05-predictions.csv.gz", all_pred)

    primary_conf = [
        r for r in all_comp if r["comparison_role"] == "PRIMARY_CONFIRMATORY"
    ]
    supp_primary = [
        r
        for r in all_supp_d2
        if r["plan_id"] == "CRE_LONG_6F" and r["domain"] == "economic"
    ]
    summary = {
        "r05_id": "R05-Downside-Risk-v1.0",
        "adr_reference": "decisions/ADR-035.md",
        "design_reference": "research/r05-design-proposal.md",
        "evidence_tier": EVIDENCE_TIER,
        "strict_pit_certified": False,
        "frozen_dataset_admission_matrix_sha256": frozen_matrix_sha,
        "frozen_dataset_admission_matrix_unchanged": True,
        "new_strict_pit_observations": 0,
        "decision_contract": "DC1 (18:00 Asia/Taipei)",
        "bootstrap": {
            "seed": BOOTSTRAP_SEED,
            "draws": BOOTSTRAP_DRAWS,
            "family_size": FAMILY_SIZE,
            "d1_block": 20,
            "d1_sensitivity_blocks": [10, 40],
            "d2_block": 60,
            "d2_sensitivity_blocks": [40, 80],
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
                "bonf99167_low": r["bonf99167_low"],
                "bonf99167_high": r["bonf99167_high"],
                "positive_folds": f"{r['positive_folds']}/{r['total_folds']}",
                "min_lofo_estimate": r["min_lofo_estimate"],
                "formal_pass": r["formal_pass"],
            }
            for r in primary_conf
        ],
        "supplementary_d2_cre_long_economic": [
            {
                "comparison_id": r["comparison_id"],
                "candidate_model": r["candidate_model"],
                "control_model": r["control_model"],
                "point_estimate": r["point_estimate"],
                "bonf99167_low": r["bonf99167_low"],
                "bonf99167_high": r["bonf99167_high"],
                "positive_folds": f"{r['positive_folds']}/{r['total_folds']}",
                "min_lofo_estimate": r["min_lofo_estimate"],
            }
            for r in supp_primary
        ],
        "any_primary_formal_pass": any(r["formal_pass"] for r in primary_conf),
        "any_control_formal_pass": any(
            r["formal_pass"]
            for r in all_comp
            if r["comparison_role"] != "PRIMARY_CONFIRMATORY"
        ),
        "r06_authorized": False,
        "e09_holdout_untouched": True,
    }
    (output / "r05-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1])
    target.mkdir(parents=True)
    run(target)
