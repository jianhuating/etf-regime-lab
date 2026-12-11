"""R04 Stage B (ADR-033): Multi-horizon CRE target & scale comparison without strategy backtesting."""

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

PRED_FLOOR = 1e-8
TARGET_FLOOR = 1e-12
BOOTSTRAP_SEED = 20261209
BOOTSTRAP_DRAWS = 2000
FAMILY_SIZE = 7
RETURN_SKILL_THRESHOLD = 0.02
RISK_QLIKE_THRESHOLD = 0.01
FOLD_POSITIVE_MIN_FRACTION = 0.75
WARMUP_L = 60

PLANS = {
    "CRE_LONG_6F": {
        "subset_id": "0050-cre-long-2015-2024",
        "train_start": CRE_LONG_START,
        "folds": [(f"{y}-01-01", f"{y + 1}-01-01") for y in range(2019, 2025)],
    },
    "LEGACY_CORE_4F": {
        "subset_id": "0050-m3b-v1",
        "train_start": CORE_START,
        "folds": [(f"{y}-01-01", f"{y + 1}-01-01") for y in range(2021, 2025)],
    },
}

RETURN_COMPARISONS = (
    ("P-R1", "RM5", "RB1"),
    ("P-R2", "RM20", "RB1"),
    ("P-R3", "RM60", "RB1"),
    ("P-R4", "RMX", "RM20"),
)

RISK_COMPARISONS = (
    ("P-V1", "VB20", "VB0"),
    ("P-V2", "VM20", "VB20"),
    ("P-V3", "VMX", "VM20"),
)


def compute_price_features(bars):
    """Compute strictly causal P0/P1 momentum M_L and realized squared-return RV_L."""
    closes = [float(r["close"]) for r in bars]
    n = len(closes)
    daily_sq = [0.0]
    for idx in range(1, n):
        ret = closes[idx] / closes[idx - 1] - 1.0
        daily_sq.append(ret * ret)

    features = [None] * n
    for idx in range(WARMUP_L, n):
        features[idx] = {
            "M5": closes[idx] / closes[idx - 5] - 1.0,
            "M20": closes[idx] / closes[idx - 20] - 1.0,
            "M60": closes[idx] / closes[idx - 60] - 1.0,
            "RV5": sum(daily_sq[idx - 4 : idx + 1]) / 5.0,
            "RV20": sum(daily_sq[idx - 19 : idx + 1]) / 20.0,
            "RV60": sum(daily_sq[idx - 59 : idx + 1]) / 60.0,
        }
    return features


def compute_targets(bars, actions, vintage_by_id, horizon):
    """Compute open-to-open return & holding-period risk targets for price & economic domains."""
    n = len(bars)
    dates = [r["date"] for r in bars]
    opens = [float(r["open"]) for r in bars]
    closes = [float(r["close"]) for r in bars]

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
        if ex_d not in avail_by_date:
            avail_by_date[ex_d] = []
        avail_by_date[ex_d].append(ts)

    targets = [None] * n
    for idx in range(WARMUP_L, n - horizon - 1):
        entry_idx = idx + 1
        exit_idx = idx + horizon + 1
        entry_date = dates[entry_idx]
        exit_date = dates[exit_idx]
        entry_open = opens[entry_idx]
        exit_open = opens[exit_idx]

        # T2-X: pure price open-to-open return
        price_ret = exit_open / entry_open - 1.0

        # T2-X-ER: Prediction Contract v2.0 entitlement open-to-open gross economic return
        entitled_cash = 0.0
        event_avails = []
        for ex_d, cash in cash_by_date.items():
            if entry_date < ex_d <= exit_date:
                entitled_cash += cash
                event_avails.extend(avail_by_date[ex_d])
        econ_ret = (exit_open + entitled_cash) / entry_open - 1.0

        # Realized open-anchored daily squared-return mean over H sessions:
        # Day 1: entry_open -> close[entry_idx] (no ex-date entitlement on entry day)
        # Days 2..H: close[j-1] -> close[j] (+ cash[j] for economic_open_risk)
        d1 = closes[entry_idx] / entry_open - 1.0
        price_sq_sum = d1 * d1
        econ_sq_sum = d1 * d1
        for j in range(entry_idx + 1, idx + horizon + 1):
            dr_price = closes[j] / closes[j - 1] - 1.0
            cash_j = cash_by_date.get(dates[j], 0.0)
            dr_econ = (closes[j] + cash_j) / closes[j - 1] - 1.0
            price_sq_sum += dr_price * dr_price
            econ_sq_sum += dr_econ * dr_econ

        targets[idx] = {
            "anchor_date": dates[idx],
            "entry_date": entry_date,
            "exit_date": exit_date,
            "observation_end_ts": local_at(exit_date, "09:00"),
            "event_avails": event_avails,
            "price_return": price_ret,
            "economic_return": econ_ret,
            "price_risk": price_sq_sum / horizon,
            "economic_risk": econ_sq_sum / horizon,
        }
    return targets


def _solve_linear_system(matrix, rhs):
    """Exact Gaussian elimination with partial pivoting for small dense systems."""
    k = len(rhs)
    aug = [list(row) + [rhs[r]] for r, row in enumerate(matrix)]
    for col in range(k):
        piv = max(range(col, k), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-15:
            raise ValueError("singular linear system")
        if piv != col:
            aug[col], aug[piv] = aug[piv], aug[col]
        diag = aug[col][col]
        for j in range(col, k + 1):
            aug[col][j] /= diag
        for r in range(k):
            if r != col and aug[r][col] != 0.0:
                factor = aug[r][col]
                for j in range(col, k + 1):
                    aug[r][j] -= factor * aug[col][j]
    return [aug[r][k] for r in range(k)]


def fit_ols(design_rows, targets):
    """Fit exact OLS coefficients via normal equations."""
    if not design_rows:
        raise ValueError("empty OLS training set")
    p = len(design_rows[0])
    xtx = [[0.0] * p for _ in range(p)]
    xty = [0.0] * p
    for x, y in zip(design_rows, targets, strict=True):
        for i in range(p):
            xi = x[i]
            xty[i] += xi * y
            for j in range(p):
                xtx[i][j] += xi * x[j]
    return _solve_linear_system(xtx, xty)


def _rss(design_rows, targets, beta):
    total = 0.0
    for x, y in zip(design_rows, targets, strict=True):
        pred = sum(b * xi for b, xi in zip(beta, x, strict=True))
        diff = pred - y
        total += diff * diff
    return total


def fit_nnls(design_rows, targets):
    """Exact global NNLS solver by 2^p active-set enumeration (p <= 4)."""
    if not design_rows:
        raise ValueError("empty NNLS training set")
    p = len(design_rows[0])
    if p > 6:
        raise ValueError(f"exact enumeration limited to p <= 6, got {p}")

    best_beta = [0.0] * p
    best_rss = sum(y * y for y in targets)
    for mask in range(1, 1 << p):
        cols = [c for c in range(p) if (mask >> c) & 1]
        sub_x = [[x[c] for c in cols] for x in design_rows]
        try:
            sub_beta = fit_ols(sub_x, targets)
        except ValueError:
            continue
        if any(b < 0.0 for b in sub_beta):
            continue
        candidate = [0.0] * p
        for c, b in zip(cols, sub_beta, strict=True):
            candidate[c] = b
        rss = _rss(design_rows, targets, candidate)
        if rss < best_rss:
            best_rss = rss
            best_beta = candidate
    return best_beta


def predict_linear(design_rows, beta, floor=None):
    preds = [sum(b * xi for b, xi in zip(beta, x, strict=True)) for x in design_rows]
    if floor is not None:
        return [max(p, floor) for p in preds]
    return preds


def qlike_loss(v_hat, y):
    pred_eff = max(v_hat, PRED_FLOOR)
    y_eff = y if y > 0.0 else TARGET_FLOOR
    ratio = y_eff / pred_eff
    return ratio - math.log(ratio) - 1.0


def mse_skill(cand_losses, ctrl_losses):
    ctrl_mse = sum(ctrl_losses) / len(ctrl_losses)
    if ctrl_mse <= 0.0:
        return 0.0
    cand_mse = sum(cand_losses) / len(cand_losses)
    return 1.0 - cand_mse / ctrl_mse


def mean_paired_diff(cand_losses, ctrl_losses):
    return sum(c - x for x, c in zip(cand_losses, ctrl_losses, strict=True)) / len(
        cand_losses
    )


def _quantile(sorted_vals, q):
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def circular_block_bootstrap(
    fold_pairs,
    *,
    metric_kind,
    block_len,
    n_boot=BOOTSTRAP_DRAWS,
    seed=BOOTSTRAP_SEED,
):
    """Fold-stratified circular block bootstrap preserving within-fold autocorrelation."""
    rng = random.Random(seed)
    total_n = sum(len(cand) for cand, _ in fold_pairs)
    if total_n == 0:
        raise ValueError("empty bootstrap input")

    replicates = []
    for _ in range(n_boot):
        cand_sum = 0.0
        ctrl_sum = 0.0
        for cand_f, ctrl_f in fold_pairs:
            m = len(cand_f)
            drawn = 0
            while drawn < m:
                start = rng.randrange(m)
                take = min(block_len, m - drawn)
                for offset in range(take):
                    pos = (start + offset) % m
                    cand_sum += cand_f[pos]
                    ctrl_sum += ctrl_f[pos]
                drawn += take
        if metric_kind == "return_mse_skill":
            stat = 1.0 - cand_sum / ctrl_sum if ctrl_sum > 0.0 else 0.0
        elif metric_kind == "risk_qlike_gain":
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


def _average_ranks(values):
    indexed = sorted(enumerate(values), key=lambda pair: pair[1])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(indexed):
        j = i + 1
        while j < len(indexed) and indexed[j][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j - 1) / 2.0 + 1.0
        for k in range(i, j):
            ranks[indexed[k][0]] = avg_rank
        i = j
    return ranks


def spearman_ic(preds, actuals):
    if len(preds) < 3 or len(set(preds)) <= 1 or len(set(actuals)) <= 1:
        return 0.0
    rp = _average_ranks(preds)
    ra = _average_ranks(actuals)
    mp = sum(rp) / len(rp)
    ma = sum(ra) / len(ra)
    num = sum((a - mp) * (b - ma) for a, b in zip(rp, ra, strict=True))
    den_p = math.sqrt(sum((a - mp) ** 2 for a in rp))
    den_a = math.sqrt(sum((b - ma) ** 2 for b in ra))
    if den_p == 0.0 or den_a == 0.0:
        return 0.0
    return num / (den_p * den_a)


def return_diagnostics(preds, econ_actuals):
    if len(preds) < 3 or len(set(preds)) <= 1:
        return {"spearman_ic": 0.0, "tertile_econ_spread": 0.0}
    k = len(preds) // 3
    if k == 0:
        return {
            "spearman_ic": spearman_ic(preds, econ_actuals),
            "tertile_econ_spread": 0.0,
        }
    ordered = sorted(zip(preds, econ_actuals, strict=True), key=lambda x: x[0])
    bot_mean = sum(y for _, y in ordered[:k]) / k
    top_mean = sum(y for _, y in ordered[-k:]) / k
    return {
        "spearman_ic": spearman_ic(preds, econ_actuals),
        "tertile_econ_spread": top_mean - bot_mean,
    }


def risk_diagnostics(preds, realized_risks):
    mean_pred = sum(preds) / len(preds)
    mean_real = sum(realized_risks) / len(realized_risks)
    cal_ratio = mean_real / mean_pred if mean_pred > 0.0 else None
    if len(preds) < 3 or len(set(preds)) <= 1:
        return {"calibration_ratio": cal_ratio, "tertile_risk_ratio": 1.0}
    k = len(preds) // 3
    ordered = sorted(zip(preds, realized_risks, strict=True), key=lambda x: x[0])
    bot_mean = sum(y for _, y in ordered[:k]) / k
    top_mean = sum(y for _, y in ordered[-k:]) / k
    ratio = top_mean / bot_mean if bot_mean > 0.0 else None
    return {"calibration_ratio": cal_ratio, "tertile_risk_ratio": ratio}


def evaluate_acceptance_gate(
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


def _design_return(feat, model_id):
    if model_id == "RM5":
        return [1.0, feat["M5"]]
    if model_id == "RM20":
        return [1.0, feat["M20"]]
    if model_id == "RM60":
        return [1.0, feat["M60"]]
    if model_id == "RMX":
        return [1.0, feat["M5"], feat["M20"], feat["M60"]]
    raise ValueError(f"unknown return model: {model_id}")


def _design_risk(feat, model_id):
    if model_id == "VM20":
        return [1.0, feat["RV20"]]
    if model_id == "VMX":
        return [1.0, feat["RV5"], feat["RV20"], feat["RV60"]]
    raise ValueError(f"unknown risk model: {model_id}")


def _fit_and_predict_return(model_id, train_feats, train_y, val_feats):
    if model_id == "RB0":
        return [0.0] * len(val_feats)
    if model_id == "RB1":
        mean_y = sum(train_y) / len(train_y)
        return [mean_y] * len(val_feats)
    beta = fit_ols([_design_return(f, model_id) for f in train_feats], train_y)
    return predict_linear([_design_return(f, model_id) for f in val_feats], beta)


def _fit_and_predict_risk(model_id, train_feats, train_y, val_feats):
    if model_id == "VB0":
        mean_y = max(sum(train_y) / len(train_y), PRED_FLOOR)
        return [mean_y] * len(val_feats)
    if model_id == "VB20":
        return [max(f["RV20"], PRED_FLOOR) for f in val_feats]
    beta = fit_nnls([_design_risk(f, model_id) for f in train_feats], train_y)
    return predict_linear(
        [_design_risk(f, model_id) for f in val_feats], beta, floor=PRED_FLOOR
    )


def _build_fold_masks(bars, targets, train_start, folds, domain):
    """Build exact matured training and validation indices per walk-forward fold."""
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
        fold_data.append((fold_idx, val_begin, val_end, train_idxs, val_idxs))
    return fold_data


def run_plan_horizon(
    plan_id,
    bars,
    actions,
    vintage_by_id,
    *,
    horizon,
    role,
    block_main,
    block_sens,
):
    cfg = PLANS[plan_id]
    features = compute_price_features(bars)
    targets = compute_targets(bars, actions, vintage_by_id, horizon)

    comparisons_rows = []
    fold_rows = []
    diag_rows = []
    pred_rows = []

    for domain in ("economic", "price"):
        ret_key = "economic_return" if domain == "economic" else "price_return"
        risk_key = "economic_risk" if domain == "economic" else "price_risk"
        ret_target_name = "T2-X-ER" if domain == "economic" else "T2-X"
        risk_target_name = "economic_open_risk" if domain == "economic" else "open_risk"

        fold_masks = _build_fold_masks(
            bars, targets, cfg["train_start"], cfg["folds"], domain
        )

        # Collect per-model predictions and losses across all folds
        ret_models = ("RB0", "RB1", "RM5", "RM20", "RM60", "RMX")
        risk_models = ("VB0", "VB20", "VM20", "VMX")

        ret_preds_by_fold = {m: [] for m in ret_models}
        ret_losses_by_fold = {m: [] for m in ret_models}
        risk_preds_by_fold = {m: [] for m in risk_models}
        risk_losses_by_fold = {m: [] for m in risk_models}
        actuals_ret_by_fold = []
        actuals_econ_ret_by_fold = []
        actuals_risk_by_fold = []
        fold_meta = []

        for fold_idx, val_begin, val_end, train_idxs, val_idxs in fold_masks:
            train_feats = [features[i] for i in train_idxs]
            val_feats = [features[i] for i in val_idxs]
            train_ret = [targets[i][ret_key] for i in train_idxs]
            val_ret = [targets[i][ret_key] for i in val_idxs]
            val_econ_ret = [targets[i]["economic_return"] for i in val_idxs]
            train_risk = [targets[i][risk_key] for i in train_idxs]
            val_risk = [targets[i][risk_key] for i in val_idxs]

            actuals_ret_by_fold.append(val_ret)
            actuals_econ_ret_by_fold.append(val_econ_ret)
            actuals_risk_by_fold.append(val_risk)
            fold_meta.append(
                (fold_idx, val_begin, val_end, len(train_idxs), len(val_idxs))
            )

            fold_ret_preds = {}
            for m in ret_models:
                preds = _fit_and_predict_return(m, train_feats, train_ret, val_feats)
                losses = [(p - y) ** 2 for p, y in zip(preds, val_ret, strict=True)]
                ret_preds_by_fold[m].append(preds)
                ret_losses_by_fold[m].append(losses)
                fold_ret_preds[m] = (preds, losses)

            fold_risk_preds = {}
            for m in risk_models:
                preds = _fit_and_predict_risk(m, train_feats, train_risk, val_feats)
                losses = [
                    qlike_loss(p, y) for p, y in zip(preds, val_risk, strict=True)
                ]
                risk_preds_by_fold[m].append(preds)
                risk_losses_by_fold[m].append(losses)
                fold_risk_preds[m] = (preds, losses)

            for pos, i in enumerate(val_idxs):
                tgt = targets[i]
                for m in ret_models:
                    p, l_val = fold_ret_preds[m]
                    pred_rows.append(
                        {
                            "plan_id": plan_id,
                            "comparison_role": role,
                            "domain": domain,
                            "horizon": horizon,
                            "target_id": ret_target_name,
                            "fold": fold_idx,
                            "anchor_date": tgt["anchor_date"],
                            "entry_date": tgt["entry_date"],
                            "exit_date": tgt["exit_date"],
                            "model_id": m,
                            "prediction": round(p[pos], 10),
                            "actual": round(val_ret[pos], 10),
                            "loss": round(l_val[pos], 12),
                            "evidence_tier": EVIDENCE_TIER,
                            "strict_pit_certified": False,
                        }
                    )
                for m in risk_models:
                    p, l_val = fold_risk_preds[m]
                    pred_rows.append(
                        {
                            "plan_id": plan_id,
                            "comparison_role": role,
                            "domain": domain,
                            "horizon": horizon,
                            "target_id": risk_target_name,
                            "fold": fold_idx,
                            "anchor_date": tgt["anchor_date"],
                            "entry_date": tgt["entry_date"],
                            "exit_date": tgt["exit_date"],
                            "model_id": m,
                            "prediction": round(p[pos], 12),
                            "actual": round(val_risk[pos], 12),
                            "loss": round(l_val[pos], 12),
                            "evidence_tier": EVIDENCE_TIER,
                            "strict_pit_certified": False,
                        }
                    )

        # Evaluate 7 primary comparisons (4 return + 3 risk)
        all_specs = [
            (
                cid,
                "return",
                ret_target_name,
                cand,
                ctrl,
                "return_mse_skill",
                RETURN_SKILL_THRESHOLD,
                ret_losses_by_fold,
            )
            for cid, cand, ctrl in RETURN_COMPARISONS
        ] + [
            (
                cid,
                "risk",
                risk_target_name,
                cand,
                ctrl,
                "risk_qlike_gain",
                RISK_QLIKE_THRESHOLD,
                risk_losses_by_fold,
            )
            for cid, cand, ctrl in RISK_COMPARISONS
        ]

        for (
            cid,
            objective,
            target_id,
            cand,
            ctrl,
            metric_kind,
            threshold,
            loss_store,
        ) in all_specs:
            cand_folds = loss_store[cand]
            ctrl_folds = loss_store[ctrl]
            flat_cand = [x for fl in cand_folds for x in fl]
            flat_ctrl = [x for fl in ctrl_folds for x in fl]

            if metric_kind == "return_mse_skill":
                point = mse_skill(flat_cand, flat_ctrl)
                fold_est = [
                    mse_skill(cf, rf)
                    for cf, rf in zip(cand_folds, ctrl_folds, strict=True)
                ]
                lofo_est = [
                    mse_skill(
                        [x for j, fl in enumerate(cand_folds) if j != omit for x in fl],
                        [x for j, fl in enumerate(ctrl_folds) if j != omit for x in fl],
                    )
                    for omit in range(len(cand_folds))
                ]
            else:
                point = mean_paired_diff(flat_cand, flat_ctrl)
                fold_est = [
                    mean_paired_diff(cf, rf)
                    for cf, rf in zip(cand_folds, ctrl_folds, strict=True)
                ]
                lofo_est = [
                    mean_paired_diff(
                        [x for j, fl in enumerate(cand_folds) if j != omit for x in fl],
                        [x for j, fl in enumerate(ctrl_folds) if j != omit for x in fl],
                    )
                    for omit in range(len(cand_folds))
                ]

            fold_pairs = list(zip(cand_folds, ctrl_folds, strict=True))
            ci_main = circular_block_bootstrap(
                fold_pairs, metric_kind=metric_kind, block_len=block_main
            )
            ci_short = circular_block_bootstrap(
                fold_pairs, metric_kind=metric_kind, block_len=block_sens[0]
            )
            ci_long = circular_block_bootstrap(
                fold_pairs, metric_kind=metric_kind, block_len=block_sens[1]
            )
            gate = evaluate_acceptance_gate(
                point_estimate=point,
                threshold=threshold,
                bonf_ci_low=ci_main["bonf_low"],
                fold_estimates=fold_est,
                lofo_estimates=lofo_est,
            )

            comparisons_rows.append(
                {
                    "plan_id": plan_id,
                    "comparison_role": role,
                    "domain": domain,
                    "horizon": horizon,
                    "target_id": target_id,
                    "comparison_id": cid,
                    "objective": objective,
                    "candidate_model": cand,
                    "control_model": ctrl,
                    "n_validation": len(flat_cand),
                    "metric_name": metric_kind,
                    "point_estimate": round(point, 8),
                    "threshold": threshold,
                    "block_main": block_main,
                    "ci95_low": round(ci_main["ci95_low"], 8),
                    "ci95_high": round(ci_main["ci95_high"], 8),
                    "bonf99286_low": round(ci_main["bonf_low"], 8),
                    "bonf99286_high": round(ci_main["bonf_high"], 8),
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
            )

            for (f_idx, vb, ve, n_tr, n_val), est, cf, rf in zip(
                fold_meta, fold_est, cand_folds, ctrl_folds, strict=True
            ):
                fold_rows.append(
                    {
                        "plan_id": plan_id,
                        "comparison_role": role,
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
                )

        # Decision relevance diagnostics (ranking / calibration only, no policy optimization)
        flat_econ_ret = [x for fl in actuals_econ_ret_by_fold for x in fl]
        flat_ret = [x for fl in actuals_ret_by_fold for x in fl]
        flat_risk = [x for fl in actuals_risk_by_fold for x in fl]

        for m in ret_models:
            flat_p = [x for fl in ret_preds_by_fold[m] for x in fl]
            flat_l = [x for fl in ret_losses_by_fold[m] for x in fl]
            diag = return_diagnostics(flat_p, flat_econ_ret)
            mse_val = sum(flat_l) / len(flat_l)
            diag_rows.append(
                {
                    "plan_id": plan_id,
                    "comparison_role": role,
                    "domain": domain,
                    "horizon": horizon,
                    "objective": "return",
                    "model_id": m,
                    "n_validation": len(flat_p),
                    "mean_prediction": round(sum(flat_p) / len(flat_p), 8),
                    "mean_actual": round(sum(flat_ret) / len(flat_ret), 8),
                    "mean_loss": round(mse_val, 10),
                    "spearman_ic": round(diag["spearman_ic"], 6),
                    "tertile_econ_spread": round(diag["tertile_econ_spread"], 8),
                    "calibration_ratio": "",
                    "tertile_risk_ratio": "",
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )

        for m in risk_models:
            flat_p = [x for fl in risk_preds_by_fold[m] for x in fl]
            flat_l = [x for fl in risk_losses_by_fold[m] for x in fl]
            diag = risk_diagnostics(flat_p, flat_risk)
            ql_val = sum(flat_l) / len(flat_l)
            diag_rows.append(
                {
                    "plan_id": plan_id,
                    "comparison_role": role,
                    "domain": domain,
                    "horizon": horizon,
                    "objective": "risk",
                    "model_id": m,
                    "n_validation": len(flat_p),
                    "mean_prediction": round(sum(flat_p) / len(flat_p), 10),
                    "mean_actual": round(sum(flat_risk) / len(flat_risk), 10),
                    "mean_loss": round(ql_val, 10),
                    "spearman_ic": round(spearman_ic(flat_p, flat_risk), 6),
                    "tertile_econ_spread": "",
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

    return comparisons_rows, fold_rows, diag_rows, pred_rows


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

    configs = [
        (
            "CRE_LONG_6F",
            cre_long_bars,
            [a for a in all_actions if a["effective_ex_date"] >= CRE_LONG_START],
            20,
            "PRIMARY_CONFIRMATORY",
            60,
            (40, 80),
        ),
        (
            "LEGACY_CORE_4F",
            core_bars,
            [a for a in all_actions if a["effective_ex_date"] >= CORE_START],
            20,
            "CONTINUITY_CONTROL",
            60,
            (40, 80),
        ),
        (
            "CRE_LONG_6F",
            cre_long_bars,
            [a for a in all_actions if a["effective_ex_date"] >= CRE_LONG_START],
            5,
            "HISTORICAL_REFERENCE_ONLY",
            20,
            (10, 40),
        ),
        (
            "LEGACY_CORE_4F",
            core_bars,
            [a for a in all_actions if a["effective_ex_date"] >= CORE_START],
            5,
            "HISTORICAL_REFERENCE_ONLY",
            20,
            (10, 40),
        ),
    ]

    for plan_id, bars, acts, horizon, role, b_main, b_sens in configs:
        c_rows, f_rows, d_rows, p_rows = run_plan_horizon(
            plan_id,
            bars,
            acts,
            vintage_by_id,
            horizon=horizon,
            role=role,
            block_main=b_main,
            block_sens=b_sens,
        )
        all_comp.extend(c_rows)
        all_fold.extend(f_rows)
        all_diag.extend(d_rows)
        all_pred.extend(p_rows)

    _write_csv(output, "stage-b-primary-comparisons.csv", all_comp)
    _write_csv(output, "stage-b-fold-breakdown.csv", all_fold)
    _write_csv(output, "stage-b-decision-diagnostics.csv", all_diag)
    _write_csv_gz(output, "stage-b-predictions.csv.gz", all_pred)

    primary_h20_econ = [
        r
        for r in all_comp
        if r["plan_id"] == "CRE_LONG_6F"
        and r["horizon"] == 20
        and r["domain"] == "economic"
    ]
    summary = {
        "stage_b_id": "R04-Stage-B-v1.0",
        "adr_reference": "decisions/ADR-033.md",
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
            "h20_primary_block": 60,
            "h20_sensitivity_blocks": [40, 80],
            "h5_reference_block": 20,
        },
        "h60_disposition": "DEFERRED_FROM_FORMAL_INFERENCE",
        "primary_cre_long_6f_h20_economic_results": [
            {
                "comparison_id": r["comparison_id"],
                "candidate_model": r["candidate_model"],
                "control_model": r["control_model"],
                "point_estimate": r["point_estimate"],
                "bonf99286_low": r["bonf99286_low"],
                "bonf99286_high": r["bonf99286_high"],
                "positive_folds": f"{r['positive_folds']}/{r['total_folds']}",
                "min_lofo_estimate": r["min_lofo_estimate"],
                "formal_pass": r["formal_pass"],
            }
            for r in primary_h20_econ
        ],
        "any_primary_formal_pass": any(r["formal_pass"] for r in primary_h20_econ),
        "any_h20_any_plan_formal_pass": any(
            r["formal_pass"] for r in all_comp if r["horizon"] == 20
        ),
        "r05_authorized": False,
        "e09_holdout_untouched": True,
    }
    (output / "stage-b-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1])
    target.mkdir(parents=True)
    run(target)
