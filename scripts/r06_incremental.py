"""R06 (ADR-037): Zero-download TAIEX cross-sectional incremental evaluation."""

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
    verify_frozen_admission_matrix,
    verify_sha256sums,
)
from scripts.r04_pit import local_at
from scripts.r04_stage_b import (
    FOLD_POSITIVE_MIN_FRACTION,
    PLANS,
    _quantile,
    _rss,
    _solve_linear_system,
    compute_targets,
    predict_linear,
    return_diagnostics,
    risk_diagnostics,
    spearman_ic,
)
from scripts.r05_downside import (
    _prefix_ext,
    _write_csv,
    _write_csv_gz,
    compute_d2_targets,
    qlike_loss_monotonic,
    semivar_diagnostics,
)

PRED_FLOOR = 1e-8
TARGET_FLOOR = 1e-12
LOG_FLOOR = 1e-12
NNLS_FEATURE_SCALE = 1e4
MAX_NNLS_P = 8
RIDGE_ALPHAS = (4.0, 1.0, 0.25, 0.05)
RIDGE_FALLBACK_ALPHA = 1.0
BOOTSTRAP_SEED = 20261209
BOOTSTRAP_DRAWS = 5000
FAMILY_SIZE = 4
QLIKE_THRESHOLD = 0.01
RETURN_SKILL_THRESHOLD = 0.02
WARMUP_L = 60

TAIEX_EXT_START = "201505"
TAIEX_EXT_END = "201712"
STITCH_LEFT = "2017-12-29"
STITCH_RIGHT = "2018-01-02"

TAIEX_FEATURE_KEYS = ("MKT_RV20", "DISP20", "RS20_NEG_SQ")


def verify_taiex_panel(cre_long_bars, core_bars):
    """Load and fail-closed verify 2,364 locally sealed TAIEX daily closes (<= DC1)."""
    for folder in (CORE_DIR, PRIOR_R03A, PRIOR_R04A):
        verify_sha256sums(folder)

    raw_dir = PRIOR_R03A / "raw-snapshots"
    taiex_15_17 = {}
    snap_files = sorted(raw_dir.glob("calendar-*.1.raw"))
    used_snaps = 0
    for sf in snap_files:
        ym = sf.name.split("-")[1].split(".")[0]
        if not (TAIEX_EXT_START <= ym <= TAIEX_EXT_END):
            continue
        used_snaps += 1
        obj = json.loads(sf.read_bytes().decode("utf-8"))
        for row in obj.get("data", []):
            parts = row[0].strip().split("/")
            if len(parts) != 3:
                continue
            d_iso = (
                f"{int(parts[0]) + 1911:04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
            )
            if CRE_LONG_START <= d_iso <= "2017-12-31":
                val = float(row[4].replace(",", ""))
                if not (math.isfinite(val) and val > 0.0):
                    raise ValueError(f"non-positive TAIEX close in {sf.name}: {d_iso}")
                taiex_15_17[d_iso] = val

    if used_snaps != 32:
        raise ValueError(
            f"expected 32 monthly FMTQIK snapshots 201505..201712, got {used_snaps}"
        )

    cal_payload = json.loads((CORE_DIR / "calendar.json").read_text(encoding="utf-8"))
    rows18 = (
        cal_payload["data"]
        if isinstance(cal_payload, dict) and "data" in cal_payload
        else cal_payload
    )
    taiex_18_24 = {}
    spread_18_01_02 = None
    for row in rows18:
        if row.get("stock_id") != "TAIEX":
            raise ValueError(f"unexpected calendar stock_id: {row.get('stock_id')}")
        d_iso = row["date"]
        val = float(row["close"])
        if not (math.isfinite(val) and val > 0.0):
            raise ValueError(f"non-positive TAIEX close in calendar.json: {d_iso}")
        taiex_18_24[d_iso] = val
        if d_iso == STITCH_RIGHT:
            spread_18_01_02 = float(row["spread"])

    cre_dates = [r["date"] for r in cre_long_bars]
    core_dates = [r["date"] for r in core_bars]
    taiex_all = taiex_15_17 | taiex_18_24

    if set(taiex_all) != set(cre_dates) or len(taiex_all) != len(cre_dates):
        raise ValueError(
            f"TAIEX/CRE date mismatch: missing={sorted(set(cre_dates) - set(taiex_all))[:5]}"
        )
    if set(taiex_18_24) != set(core_dates) or len(taiex_18_24) != len(core_dates):
        raise ValueError("TAIEX 2018-2024 vs core_bars date mismatch")

    c17 = taiex_all.get(STITCH_LEFT)
    c18 = taiex_all.get(STITCH_RIGHT)
    if c17 is None or c18 is None or spread_18_01_02 is None:
        raise ValueError("missing TAIEX stitch boundary dates")
    seam_diff = abs((c18 - spread_18_01_02) - c17)
    seam_ret = abs(c18 / c17 - 1.0)
    if seam_diff > 1e-6 or seam_ret > 0.10:
        raise ValueError(
            f"TAIEX seam continuity failure: diff={seam_diff:.8f}, ret={seam_ret:.6f}"
        )

    meta = {
        "taiex_total_sessions": len(taiex_all),
        "fmtqik_2015_2017_sessions": len(taiex_15_17),
        "calendar_2018_2024_sessions": len(taiex_18_24),
        "stitch_left_date": STITCH_LEFT,
        "stitch_left_close": c17,
        "stitch_right_date": STITCH_RIGHT,
        "stitch_right_close": c18,
        "stitch_right_spread": spread_18_01_02,
        "stitch_implied_diff": round(seam_diff, 10),
        "provenance_note": "2015-05..2017-12 TWSE FMTQIK raw-snapshots + 2018..2024 0050-m3b-v1 vendor calendar.json TAIEX",
    }
    return taiex_all, meta


def compute_r06_features(bars, taiex_by_date):
    """Compute strictly causal 0050 P0/P1 features plus 3 TAIEX constructs (<= i)."""
    n = len(bars)
    dates = [r["date"] for r in bars]
    closes = [float(r["close"]) for r in bars]
    t_closes = [float(taiex_by_date[d]) for d in dates]

    daily_sq = [0.0]
    daily_neg_sq = [0.0]
    mkt_sq = [0.0]
    disp_sq = [0.0]
    for idx in range(1, n):
        r0 = closes[idx] / closes[idx - 1] - 1.0
        rt = t_closes[idx] / t_closes[idx - 1] - 1.0
        daily_sq.append(r0 * r0)
        neg0 = min(r0, 0.0)
        daily_neg_sq.append(neg0 * neg0)
        mkt_sq.append(rt * rt)
        diff = r0 - rt
        disp_sq.append(diff * diff)

    features = [None] * n
    for idx in range(WARMUP_L, n):
        m20_0050 = closes[idx] / closes[idx - 20] - 1.0
        m20_taiex = t_closes[idx] / t_closes[idx - 20] - 1.0
        rs20 = m20_0050 - m20_taiex
        mkt_rv20 = sum(mkt_sq[idx - 19 : idx + 1]) / 20.0
        disp20 = sum(disp_sq[idx - 19 : idx + 1]) / 20.0
        rs20_neg = max(-rs20, 0.0)
        features[idx] = {
            "M20": m20_0050,
            "RV5": sum(daily_sq[idx - 4 : idx + 1]) / 5.0,
            "RV20": sum(daily_sq[idx - 19 : idx + 1]) / 20.0,
            "RV60": sum(daily_sq[idx - 59 : idx + 1]) / 60.0,
            "RVN20": sum(daily_neg_sq[idx - 19 : idx + 1]) / 20.0,
            "MKT_RV20": mkt_rv20,
            "DISP20": disp20,
            "RS20": rs20,
            "RS20_NEG_SQ": (rs20_neg * rs20_neg) / 20.0,
            "LOG_MKT_RV20": 0.5 * math.log(mkt_rv20 + LOG_FLOOR),
            "LOG_DISP20": 0.5 * math.log(disp20 + LOG_FLOOR),
        }
    return features


def fit_nnls_r06(design_rows, targets, *, max_p=MAX_NNLS_P):
    """Exact global active-set NNLS solver supporting p <= max_p via precomputed Gram."""
    if not design_rows:
        raise ValueError("empty NNLS training set")
    p = len(design_rows[0])
    if p > max_p:
        raise ValueError(f"exact enumeration limited to p <= {max_p}, got {p}")

    xtx = [[0.0] * p for _ in range(p)]
    xty = [0.0] * p
    for x, y in zip(design_rows, targets, strict=True):
        for i in range(p):
            xi = x[i]
            xty[i] += xi * y
            for j in range(i, p):
                xtx[i][j] += xi * x[j]
    for i in range(p):
        for j in range(i):
            xtx[i][j] = xtx[j][i]

    best_beta = [0.0] * p
    best_rss = sum(y * y for y in targets)
    for mask in range(1, 1 << p):
        cols = [c for c in range(p) if (mask >> c) & 1]
        sub_xtx = [[xtx[r][c] for c in cols] for r in cols]
        sub_xty = [xty[c] for c in cols]
        try:
            sub_beta = _solve_linear_system(sub_xtx, sub_xty)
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


def fit_nnls_scaled_r06(
    design_rows, targets, *, scale=NNLS_FEATURE_SCALE, max_p=MAX_NNLS_P
):
    """Solve exact 2^p NNLS with positive feature scaling on slopes for conditioning."""
    scaled_rows = [[row[0], *(v * scale for v in row[1:])] for row in design_rows]
    beta_scaled = fit_nnls_r06(scaled_rows, targets, max_p=max_p)
    return [beta_scaled[0], *(b * scale for b in beta_scaled[1:])]


def fit_ridge_l2(raw_x, y, alpha):
    """Deterministic standardized L2 Ridge with unpenalized intercept & proportional alpha."""
    if not raw_x:
        raise ValueError("empty Ridge training set")
    n = len(raw_x)
    d = len(raw_x[0])
    means = [sum(row[j] for row in raw_x) / n for j in range(d)]
    scales = []
    for j in range(d):
        var = sum((row[j] - means[j]) ** 2 for row in raw_x) / n
        std = math.sqrt(var)
        scales.append(std if std > 1e-12 else 1.0)

    b = sum(y) / n
    z_mat = [[(row[j] - means[j]) / scales[j] for j in range(d)] for row in raw_x]

    xtx = [[0.0] * d for _ in range(d)]
    xty = [0.0] * d
    for zi, yi in zip(z_mat, y, strict=True):
        yc = yi - b
        for j in range(d):
            xty[j] += zi[j] * yc
            for k in range(j, d):
                xtx[j][k] += zi[j] * zi[k]
    for j in range(d):
        for k in range(j):
            xtx[j][k] = xtx[k][j]
        xtx[j][j] = xtx[j][j] / n + alpha
        for k in range(d):
            if k != j:
                xtx[j][k] /= n
        xty[j] /= n

    w = _solve_linear_system(xtx, xty)
    return {"w": w, "b": b, "means": means, "scales": scales, "alpha": alpha}


def predict_ridge(model, raw_x):
    w = model["w"]
    b = model["b"]
    means = model["means"]
    scales = model["scales"]
    d = len(w)
    return [
        b + sum(w[j] * ((row[j] - means[j]) / scales[j]) for j in range(d))
        for row in raw_x
    ]


def select_ridge_alpha_purged(
    train_idxs,
    features,
    targets,
    feature_keys,
    dates,
    train_start,
    domain,
    y_key,
):
    """Select proportional Ridge alpha via expanding 5-block / 4-val-fold purged inner CV."""
    n_outer = len(train_idxs)
    cuts = [(k * n_outer) // 5 for k in range(6)]
    blocks = [train_idxs[cuts[k] : cuts[k + 1]] for k in range(5)]

    inner_folds = []
    for k in range(1, 5):
        inner_val = blocks[k]
        if not inner_val:
            return RIDGE_FALLBACK_ALPHA, True
        inner_val_begin = targets[inner_val[0]]["anchor_date"]
        inner_sessions = [d for d in dates if train_start <= d < inner_val_begin]
        if not inner_sessions:
            return RIDGE_FALLBACK_ALPHA, True
        inner_cutoff = local_at(inner_sessions[-1], "18:00")
        inner_train = []
        for idx in train_idxs:
            if idx >= inner_val[0]:
                break
            tgt = targets[idx]
            if tgt["exit_date"] >= inner_val_begin:
                continue
            if domain == "economic":
                mature, _ = economic_label_mature(
                    tgt["observation_end_ts"], tgt["event_avails"], inner_cutoff
                )
                if not mature:
                    continue
            inner_train.append(idx)
        if len(inner_train) < 60 or len(inner_val) < 20:
            return RIDGE_FALLBACK_ALPHA, True
        inner_folds.append((inner_train, inner_val))

    best_alpha = RIDGE_ALPHAS[0]
    best_sse = math.inf
    for alpha in RIDGE_ALPHAS:
        total_sse = 0.0
        for tr_idxs, va_idxs in inner_folds:
            tr_x = [[features[i][f] for f in feature_keys] for i in tr_idxs]
            tr_y = [targets[i][y_key] for i in tr_idxs]
            va_x = [[features[i][f] for f in feature_keys] for i in va_idxs]
            va_y = [targets[i][y_key] for i in va_idxs]
            model = fit_ridge_l2(tr_x, tr_y, alpha)
            preds = predict_ridge(model, va_x)
            total_sse += sum((p - y) ** 2 for p, y in zip(preds, va_y, strict=True))
        if total_sse < best_sse:
            best_sse = total_sse
            best_alpha = alpha

    return best_alpha, False


def _mean_paired_gain(cand_losses, ctrl_losses):
    return sum(c - x for x, c in zip(cand_losses, ctrl_losses, strict=True)) / len(
        cand_losses
    )


def _mse_skill(cand_losses, ctrl_losses):
    ctrl_mse = sum(ctrl_losses) / len(ctrl_losses)
    if ctrl_mse <= 0.0:
        return 0.0
    cand_mse = sum(cand_losses) / len(cand_losses)
    return 1.0 - cand_mse / ctrl_mse


def circular_block_bootstrap_r06(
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
        if metric_kind == "return_mse_skill":
            stat = 1.0 - cand_sum / ctrl_sum if ctrl_sum > 0.0 else 0.0
        elif metric_kind == "qlike_gain":
            stat = (ctrl_sum - cand_sum) / total_n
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


def evaluate_r06_gate(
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


def _build_fold_masks(bars, targets, end_key, train_start, folds, domain):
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
            e_date = tgt[end_key]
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


def _x1_keys(model_id):
    return {
        "VMX": ("RV5", "RV20", "RV60"),
        "VMX+TAIEX_3F": ("RV5", "RV20", "RV60", "MKT_RV20", "DISP20", "RS20_NEG_SQ"),
    }[model_id]


def _x2_keys(model_id):
    return {
        "SM_MULTI": ("RV5", "RV20", "RV60", "RVN20"),
        "SM_MULTI+TAIEX_3F": (
            "RV5",
            "RV20",
            "RV60",
            "RVN20",
            "MKT_RV20",
            "DISP20",
            "RS20_NEG_SQ",
        ),
    }[model_id]


def _x3_keys(model_id):
    return {
        "RET_RS20": ("RS20",),
        "RET_TAIEX_3F": ("RS20", "LOG_MKT_RV20", "LOG_DISP20"),
        "RET_M20": ("M20",),
    }[model_id]


def _fit_predict_nnls_track(model_id, key_fn, train_feats, train_y, val_feats):
    if model_id in ("VB0", "SB0"):
        val = max(sum(train_y) / len(train_y), PRED_FLOOR)
        return [val] * len(val_feats), None
    keys = key_fn(model_id)
    tr_x = [[1.0, *(f[k] for k in keys)] for f in train_feats]
    va_x = [[1.0, *(f[k] for k in keys)] for f in val_feats]
    beta = fit_nnls_scaled_r06(tr_x, train_y)
    preds = predict_linear(va_x, beta, floor=PRED_FLOOR)
    weights = {"intercept": beta[0], **{k: beta[idx + 1] for idx, k in enumerate(keys)}}
    return preds, weights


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
    ridge_alphas_by_fold=None,
):
    flat_cand = [x for fl in cand_folds for x in fl]
    flat_ctrl = [x for fl in ctrl_folds for x in fl]
    fn = _mse_skill if metric_kind == "return_mse_skill" else _mean_paired_gain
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
    ci_main = circular_block_bootstrap_r06(
        fold_pairs, metric_kind=metric_kind, block_len=block_main
    )
    ci_short = circular_block_bootstrap_r06(
        fold_pairs, metric_kind=metric_kind, block_len=block_sens[0]
    )
    ci_long = circular_block_bootstrap_r06(
        fold_pairs, metric_kind=metric_kind, block_len=block_sens[1]
    )
    gate = evaluate_r06_gate(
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
            "selected_ridge_alpha": ridge_alphas_by_fold[idx]
            if ridge_alphas_by_fold is not None
            else "",
            "evidence_tier": EVIDENCE_TIER,
            "strict_pit_certified": False,
        }
        for idx, ((f_idx, vb, ve, n_tr, n_val), est, cf, rf) in enumerate(
            zip(fold_meta, fold_est, cand_folds, ctrl_folds, strict=True)
        )
    ]
    return comp_row, fold_rows


def _ex_div_sensitivity(
    bars, actions, features, val_idxs_by_fold, cand_folds, ctrl_folds, *, metric_kind
):
    """Non-confirmatory split comparing validation windows with vs without 0050 ex-date in (i-20, i]."""
    dates = [r["date"] for r in bars]
    ex_set = {a["effective_ex_date"] for a in actions}
    groups = {
        True: {"cand": [], "ctrl": [], "rs20": [], "disp20": []},
        False: {"cand": [], "ctrl": [], "rs20": [], "disp20": []},
    }
    for va_idxs, cf, rf in zip(val_idxs_by_fold, cand_folds, ctrl_folds, strict=True):
        for idx, cl, rl in zip(va_idxs, cf, rf, strict=True):
            has_ex = any(dates[j] in ex_set for j in range(idx - 19, idx + 1))
            g = groups[has_ex]
            g["cand"].append(cl)
            g["ctrl"].append(rl)
            g["rs20"].append(features[idx]["RS20"])
            g["disp20"].append(features[idx]["DISP20"])

    out = {}
    for flag, label in ((True, "ex_div_window_20d"), (False, "no_ex_div_window_20d")):
        g = groups[flag]
        n = len(g["cand"])
        if n == 0:
            out[label] = {"n": 0}
            continue
        est = (
            _mse_skill(g["cand"], g["ctrl"])
            if metric_kind == "return_mse_skill"
            else _mean_paired_gain(g["cand"], g["ctrl"])
        )
        out[label] = {
            "n": n,
            "mean_rs20": round(sum(g["rs20"]) / n, 6),
            "mean_disp20": round(sum(g["disp20"]) / n, 10),
            "metric_estimate": round(est, 8),
        }
    return out


def run_plan_r06(plan_id, bars, actions, vintage_by_id, taiex_by_date):
    cfg = PLANS[plan_id]
    dates = [r["date"] for r in bars]
    features = compute_r06_features(bars, taiex_by_date)
    h20_targets = compute_targets(bars, actions, vintage_by_id, 20)
    d2_targets = compute_d2_targets(bars, actions, vintage_by_id)

    comp_rows = []
    fold_rows = []
    diag_rows = []
    pred_rows = []
    supp_rows = []
    nnls_weights = {}
    ridge_selection_log = {}
    ex_div_diag = {}

    x1_models = ("VB0", "VMX", "VMX+TAIEX_3F")
    x2_models = ("SB0", "SM_MULTI", "SM_MULTI+TAIEX_3F")
    x3_models = ("RB1", "RET_M20", "RET_RS20", "RET_TAIEX_3F")

    for domain in ("economic", "price"):
        if plan_id == "CRE_LONG_6F":
            role = "PRIMARY_CONFIRMATORY" if domain == "economic" else "PRICE_CONTROL"
        else:
            role = (
                "CONTINUITY_CONTROL"
                if domain == "economic"
                else "CONTINUITY_PRICE_CONTROL"
            )

        # --- Tracks X1 (risk) & X3 (return) anchored identically on compute_targets(..., 20) ---
        x13_masks = _build_fold_masks(
            bars, h20_targets, "exit_date", cfg["train_start"], cfg["folds"], domain
        )
        risk_key = "economic_risk" if domain == "economic" else "price_risk"
        ret_key = "economic_return" if domain == "economic" else "price_return"
        x1_tid = "economic_open_risk" if domain == "economic" else "open_risk"
        x3_tid = "T2-X-ER" if domain == "economic" else "T2-X"

        x1_preds_fold = {m: [] for m in x1_models}
        x1_loss_fold = {m: [] for m in x1_models}
        x1_actuals_fold = []
        x3_preds_fold = {m: [] for m in x3_models}
        x3_loss_fold = {m: [] for m in x3_models}
        x3_actuals_fold = []
        x3_econ_actuals_fold = []
        x13_val_idxs_fold = []
        x13_meta = []
        ridge_alphas = {m: [] for m in ("RET_M20", "RET_RS20", "RET_TAIEX_3F")}
        ridge_fallbacks = {m: [] for m in ("RET_M20", "RET_RS20", "RET_TAIEX_3F")}
        x1_fold_weights = []

        for f_idx, vb, ve, tr_idxs, va_idxs in x13_masks:
            tr_f = [features[i] for i in tr_idxs]
            va_f = [features[i] for i in va_idxs]
            tr_risk = [h20_targets[i][risk_key] for i in tr_idxs]
            va_risk = [h20_targets[i][risk_key] for i in va_idxs]
            tr_ret = [h20_targets[i][ret_key] for i in tr_idxs]
            va_ret = [h20_targets[i][ret_key] for i in va_idxs]
            va_econ_ret = [h20_targets[i]["economic_return"] for i in va_idxs]

            x1_actuals_fold.append(va_risk)
            x3_actuals_fold.append(va_ret)
            x3_econ_actuals_fold.append(va_econ_ret)
            x13_val_idxs_fold.append(va_idxs)
            x13_meta.append((f_idx, vb, ve, len(tr_idxs), len(va_idxs)))

            x1_cache = {}
            for m in x1_models:
                preds, weights = _fit_predict_nnls_track(
                    m, _x1_keys, tr_f, tr_risk, va_f
                )
                losses = [
                    qlike_loss_monotonic(p, y)
                    for p, y in zip(preds, va_risk, strict=True)
                ]
                x1_preds_fold[m].append(preds)
                x1_loss_fold[m].append(losses)
                x1_cache[m] = (preds, losses)
                if m == "VMX+TAIEX_3F":
                    x1_fold_weights.append({"fold": f_idx, **weights})

            x3_cache = {}
            mean_ret = sum(tr_ret) / len(tr_ret)
            rb1_preds = [mean_ret] * len(va_f)
            rb1_losses = [(p - y) ** 2 for p, y in zip(rb1_preds, va_ret, strict=True)]
            x3_preds_fold["RB1"].append(rb1_preds)
            x3_loss_fold["RB1"].append(rb1_losses)
            x3_cache["RB1"] = (rb1_preds, rb1_losses)

            for m in ("RET_M20", "RET_RS20", "RET_TAIEX_3F"):
                keys = _x3_keys(m)
                alpha, used_fb = select_ridge_alpha_purged(
                    tr_idxs,
                    features,
                    h20_targets,
                    keys,
                    dates,
                    cfg["train_start"],
                    domain,
                    ret_key,
                )
                ridge_alphas[m].append(alpha)
                ridge_fallbacks[m].append(used_fb)
                tr_x = [[f[k] for k in keys] for f in tr_f]
                va_x = [[f[k] for k in keys] for f in va_f]
                rmod = fit_ridge_l2(tr_x, tr_ret, alpha)
                preds = predict_ridge(rmod, va_x)
                losses = [(p - y) ** 2 for p, y in zip(preds, va_ret, strict=True)]
                x3_preds_fold[m].append(preds)
                x3_loss_fold[m].append(losses)
                x3_cache[m] = (preds, losses)

            for pos, i in enumerate(va_idxs):
                tgt = h20_targets[i]
                for m in x1_models:
                    p, lv = x1_cache[m]
                    pred_rows.append(
                        {
                            "plan_id": plan_id,
                            "comparison_role": role,
                            "track": "X1",
                            "domain": domain,
                            "horizon": 20,
                            "target_id": x1_tid,
                            "fold": f_idx,
                            "anchor_date": tgt["anchor_date"],
                            "entry_date": tgt["entry_date"],
                            "obs_end_date": tgt["exit_date"],
                            "model_id": m,
                            "prediction": round(p[pos], 12),
                            "actual": round(va_risk[pos], 12),
                            "loss": round(lv[pos], 12),
                            "evidence_tier": EVIDENCE_TIER,
                            "strict_pit_certified": False,
                        }
                    )
                for m in x3_models:
                    p, lv = x3_cache[m]
                    pred_rows.append(
                        {
                            "plan_id": plan_id,
                            "comparison_role": role,
                            "track": "X3",
                            "domain": domain,
                            "horizon": 20,
                            "target_id": x3_tid,
                            "fold": f_idx,
                            "anchor_date": tgt["anchor_date"],
                            "entry_date": tgt["entry_date"],
                            "obs_end_date": tgt["exit_date"],
                            "model_id": m,
                            "prediction": round(p[pos], 10),
                            "actual": round(va_ret[pos], 10),
                            "loss": round(lv[pos], 12),
                            "evidence_tier": EVIDENCE_TIER,
                            "strict_pit_certified": False,
                        }
                    )

        # Primary X1 (R6-V1) and Primary X3 (R6-R1, R6-R2)
        c_row, f_rows = _summarize_comparison(
            plan_id=plan_id,
            role=role,
            track="X1",
            domain=domain,
            horizon=20,
            target_id=x1_tid,
            cid="R6-V1",
            cand="VMX+TAIEX_3F",
            ctrl="VMX",
            metric_kind="qlike_gain",
            threshold=QLIKE_THRESHOLD,
            block_main=60,
            block_sens=(40, 80),
            cand_folds=x1_loss_fold["VMX+TAIEX_3F"],
            ctrl_folds=x1_loss_fold["VMX"],
            fold_meta=x13_meta,
        )
        comp_rows.append(c_row)
        fold_rows.extend(f_rows)

        for cid, cand in (("R6-R1", "RET_RS20"), ("R6-R2", "RET_TAIEX_3F")):
            c_row, f_rows = _summarize_comparison(
                plan_id=plan_id,
                role=role,
                track="X3",
                domain=domain,
                horizon=20,
                target_id=x3_tid,
                cid=cid,
                cand=cand,
                ctrl="RB1",
                metric_kind="return_mse_skill",
                threshold=RETURN_SKILL_THRESHOLD,
                block_main=60,
                block_sens=(40, 80),
                cand_folds=x3_loss_fold[cand],
                ctrl_folds=x3_loss_fold["RB1"],
                fold_meta=x13_meta,
                ridge_alphas_by_fold=ridge_alphas[cand],
            )
            comp_rows.append(c_row)
            fold_rows.extend(f_rows)

        # Supplementary X1 & X3 diagnostics
        for sid, trk, tid, cand, ctrl, mkind, thr, lstore, ralphas in (
            (
                "DIAG-V-TAIEX-VS-MEAN",
                "X1",
                x1_tid,
                "VMX+TAIEX_3F",
                "VB0",
                "qlike_gain",
                QLIKE_THRESHOLD,
                x1_loss_fold,
                None,
            ),
            (
                "DIAG-V-PRICE-VS-MEAN",
                "X1",
                x1_tid,
                "VMX",
                "VB0",
                "qlike_gain",
                QLIKE_THRESHOLD,
                x1_loss_fold,
                None,
            ),
            (
                "DIAG-R-M20-VS-MEAN",
                "X3",
                x3_tid,
                "RET_M20",
                "RB1",
                "return_mse_skill",
                RETURN_SKILL_THRESHOLD,
                x3_loss_fold,
                ridge_alphas["RET_M20"],
            ),
            (
                "DIAG-R-RS20-VS-M20",
                "X3",
                x3_tid,
                "RET_RS20",
                "RET_M20",
                "return_mse_skill",
                RETURN_SKILL_THRESHOLD,
                x3_loss_fold,
                ridge_alphas["RET_RS20"],
            ),
        ):
            s_row, _ = _summarize_comparison(
                plan_id=plan_id,
                role="SUPPLEMENTARY_DIAGNOSTIC",
                track=trk,
                domain=domain,
                horizon=20,
                target_id=tid,
                cid=sid,
                cand=cand,
                ctrl=ctrl,
                metric_kind=mkind,
                threshold=thr,
                block_main=60,
                block_sens=(40, 80),
                cand_folds=lstore[cand],
                ctrl_folds=lstore[ctrl],
                fold_meta=x13_meta,
                ridge_alphas_by_fold=ralphas,
            )
            supp_rows.append(s_row)

        # Decision diagnostics for X1 & X3
        flat_x1_y = [x for fl in x1_actuals_fold for x in fl]
        for m in x1_models:
            flat_p = [x for fl in x1_preds_fold[m] for x in fl]
            flat_l = [x for fl in x1_loss_fold[m] for x in fl]
            diag = risk_diagnostics(flat_p, flat_x1_y)
            nz_counts = (
                {
                    k: sum(1 for fw in x1_fold_weights if fw[k] > 0.0)
                    for k in TAIEX_FEATURE_KEYS
                }
                if m == "VMX+TAIEX_3F"
                else ""
            )
            diag_rows.append(
                {
                    "plan_id": plan_id,
                    "comparison_role": role,
                    "track": "X1",
                    "domain": domain,
                    "horizon": 20,
                    "objective": "risk",
                    "model_id": m,
                    "n_validation": len(flat_p),
                    "mean_prediction": round(sum(flat_p) / len(flat_p), 10),
                    "mean_actual": round(sum(flat_x1_y) / len(flat_x1_y), 10),
                    "mean_loss": round(sum(flat_l) / len(flat_l), 10),
                    "spearman_ic": round(spearman_ic(flat_p, flat_x1_y), 6),
                    "tertile_econ_spread": "",
                    "calibration_ratio": round(diag["calibration_ratio"], 6)
                    if diag["calibration_ratio"] is not None
                    else "",
                    "tertile_risk_ratio": round(diag["tertile_risk_ratio"], 6)
                    if diag["tertile_risk_ratio"] is not None
                    else "",
                    "taiex_nonzero_folds": json.dumps(nz_counts, sort_keys=True)
                    if nz_counts
                    else "",
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )

        flat_x3_y = [x for fl in x3_actuals_fold for x in fl]
        flat_x3_ey = [x for fl in x3_econ_actuals_fold for x in fl]
        for m in x3_models:
            flat_p = [x for fl in x3_preds_fold[m] for x in fl]
            flat_l = [x for fl in x3_loss_fold[m] for x in fl]
            diag = return_diagnostics(flat_p, flat_x3_ey)
            diag_rows.append(
                {
                    "plan_id": plan_id,
                    "comparison_role": role,
                    "track": "X3",
                    "domain": domain,
                    "horizon": 20,
                    "objective": "return",
                    "model_id": m,
                    "n_validation": len(flat_p),
                    "mean_prediction": round(sum(flat_p) / len(flat_p), 8),
                    "mean_actual": round(sum(flat_x3_y) / len(flat_x3_y), 8),
                    "mean_loss": round(sum(flat_l) / len(flat_l), 10),
                    "spearman_ic": round(diag["spearman_ic"], 6),
                    "tertile_econ_spread": round(diag["tertile_econ_spread"], 8),
                    "calibration_ratio": "",
                    "tertile_risk_ratio": "",
                    "taiex_nonzero_folds": "",
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )

        # --- Track X2 (H20 semivariance, obs_end_date = dates[i+20], n=1,338) ---
        x2_masks = _build_fold_masks(
            bars, d2_targets, "obs_end_date", cfg["train_start"], cfg["folds"], domain
        )
        x2_tid = "economic_open_semivar" if domain == "economic" else "open_semivar"
        x2_preds_fold = {m: [] for m in x2_models}
        x2_loss_fold = {m: [] for m in x2_models}
        x2_actuals_fold = []
        x2_val_idxs_fold = []
        x2_meta = []
        x2_fold_weights = []

        for f_idx, vb, ve, tr_idxs, va_idxs in x2_masks:
            tr_f = [features[i] for i in tr_idxs]
            va_f = [features[i] for i in va_idxs]
            t_key = "economic_target" if domain == "economic" else "price_target"
            tr_y = [d2_targets[i][t_key] for i in tr_idxs]
            va_y = [d2_targets[i][t_key] for i in va_idxs]
            x2_actuals_fold.append(va_y)
            x2_val_idxs_fold.append(va_idxs)
            x2_meta.append((f_idx, vb, ve, len(tr_idxs), len(va_idxs)))

            x2_cache = {}
            for m in x2_models:
                preds, weights = _fit_predict_nnls_track(m, _x2_keys, tr_f, tr_y, va_f)
                losses = [
                    qlike_loss_monotonic(p, y) for p, y in zip(preds, va_y, strict=True)
                ]
                x2_preds_fold[m].append(preds)
                x2_loss_fold[m].append(losses)
                x2_cache[m] = (preds, losses)
                if m == "SM_MULTI+TAIEX_3F":
                    x2_fold_weights.append({"fold": f_idx, **weights})

            for pos, i in enumerate(va_idxs):
                tgt = d2_targets[i]
                for m in x2_models:
                    p, lv = x2_cache[m]
                    pred_rows.append(
                        {
                            "plan_id": plan_id,
                            "comparison_role": role,
                            "track": "X2",
                            "domain": domain,
                            "horizon": 20,
                            "target_id": x2_tid,
                            "fold": f_idx,
                            "anchor_date": tgt["anchor_date"],
                            "entry_date": tgt["entry_date"],
                            "obs_end_date": tgt["obs_end_date"],
                            "model_id": m,
                            "prediction": round(p[pos], 12),
                            "actual": round(va_y[pos], 12),
                            "loss": round(lv[pos], 12),
                            "evidence_tier": EVIDENCE_TIER,
                            "strict_pit_certified": False,
                        }
                    )

        c_row, f_rows = _summarize_comparison(
            plan_id=plan_id,
            role=role,
            track="X2",
            domain=domain,
            horizon=20,
            target_id=x2_tid,
            cid="R6-S1",
            cand="SM_MULTI+TAIEX_3F",
            ctrl="SM_MULTI",
            metric_kind="qlike_gain",
            threshold=QLIKE_THRESHOLD,
            block_main=60,
            block_sens=(40, 80),
            cand_folds=x2_loss_fold["SM_MULTI+TAIEX_3F"],
            ctrl_folds=x2_loss_fold["SM_MULTI"],
            fold_meta=x2_meta,
        )
        comp_rows.append(c_row)
        fold_rows.extend(f_rows)

        for sid, cand, ctrl in (
            ("DIAG-S-TAIEX-VS-MEAN", "SM_MULTI+TAIEX_3F", "SB0"),
            ("DIAG-S-PRICE-VS-MEAN", "SM_MULTI", "SB0"),
        ):
            s_row, _ = _summarize_comparison(
                plan_id=plan_id,
                role="SUPPLEMENTARY_DIAGNOSTIC",
                track="X2",
                domain=domain,
                horizon=20,
                target_id=x2_tid,
                cid=sid,
                cand=cand,
                ctrl=ctrl,
                metric_kind="qlike_gain",
                threshold=QLIKE_THRESHOLD,
                block_main=60,
                block_sens=(40, 80),
                cand_folds=x2_loss_fold[cand],
                ctrl_folds=x2_loss_fold[ctrl],
                fold_meta=x2_meta,
            )
            supp_rows.append(s_row)

        flat_x2_y = [x for fl in x2_actuals_fold for x in fl]
        for m in x2_models:
            flat_p = [x for fl in x2_preds_fold[m] for x in fl]
            flat_l = [x for fl in x2_loss_fold[m] for x in fl]
            diag = semivar_diagnostics(flat_p, flat_x2_y)
            nz_counts = (
                {
                    k: sum(1 for fw in x2_fold_weights if fw[k] > 0.0)
                    for k in TAIEX_FEATURE_KEYS
                }
                if m == "SM_MULTI+TAIEX_3F"
                else ""
            )
            diag_rows.append(
                {
                    "plan_id": plan_id,
                    "comparison_role": role,
                    "track": "X2",
                    "domain": domain,
                    "horizon": 20,
                    "objective": "semivariance",
                    "model_id": m,
                    "n_validation": len(flat_p),
                    "mean_prediction": round(sum(flat_p) / len(flat_p), 10),
                    "mean_actual": round(sum(flat_x2_y) / len(flat_x2_y), 10),
                    "mean_loss": round(sum(flat_l) / len(flat_l), 10),
                    "spearman_ic": round(spearman_ic(flat_p, flat_x2_y), 6),
                    "tertile_econ_spread": "",
                    "calibration_ratio": round(diag["calibration_ratio"], 6)
                    if diag["calibration_ratio"] is not None
                    else "",
                    "tertile_risk_ratio": round(diag["tertile_risk_ratio"], 6)
                    if diag["tertile_risk_ratio"] is not None
                    else "",
                    "taiex_nonzero_folds": json.dumps(nz_counts, sort_keys=True)
                    if nz_counts
                    else "",
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )

        if plan_id == "CRE_LONG_6F" and domain == "economic":
            nnls_weights = {
                "X1_VMX_PLUS_TAIEX_3F": x1_fold_weights,
                "X2_SM_MULTI_PLUS_TAIEX_3F": x2_fold_weights,
            }
            ridge_selection_log = {
                m: {
                    "alphas": ridge_alphas[m],
                    "used_fallback": ridge_fallbacks[m],
                }
                for m in ("RET_M20", "RET_RS20", "RET_TAIEX_3F")
            }
            ex_div_diag = {
                "R6-V1": _ex_div_sensitivity(
                    bars,
                    actions,
                    features,
                    x13_val_idxs_fold,
                    x1_loss_fold["VMX+TAIEX_3F"],
                    x1_loss_fold["VMX"],
                    metric_kind="qlike_gain",
                ),
                "R6-S1": _ex_div_sensitivity(
                    bars,
                    actions,
                    features,
                    x2_val_idxs_fold,
                    x2_loss_fold["SM_MULTI+TAIEX_3F"],
                    x2_loss_fold["SM_MULTI"],
                    metric_kind="qlike_gain",
                ),
                "R6-R1": _ex_div_sensitivity(
                    bars,
                    actions,
                    features,
                    x13_val_idxs_fold,
                    x3_loss_fold["RET_RS20"],
                    x3_loss_fold["RB1"],
                    metric_kind="return_mse_skill",
                ),
                "R6-R2": _ex_div_sensitivity(
                    bars,
                    actions,
                    features,
                    x13_val_idxs_fold,
                    x3_loss_fold["RET_TAIEX_3F"],
                    x3_loss_fold["RB1"],
                    metric_kind="return_mse_skill",
                ),
            }

    return (
        comp_rows,
        fold_rows,
        diag_rows,
        pred_rows,
        supp_rows,
        nnls_weights,
        ridge_selection_log,
        ex_div_diag,
    )


def run(output):
    frozen_matrix_sha = verify_frozen_admission_matrix()
    reconciled, _, core_bars, cre_long_bars, all_actions, vintage_by_id = (
        load_local_panels()
    )
    taiex_by_date, taiex_meta = verify_taiex_panel(cre_long_bars, core_bars)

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
    assert core_eval["price_ok"] and core_eval["econ_ok"]
    assert long_eval["price_ok"] and long_eval["econ_ok"]

    all_comp = []
    all_fold = []
    all_diag = []
    all_pred = []
    all_supp = []
    primary_nnls_weights = {}
    primary_ridge_log = {}
    primary_ex_div = {}

    for plan_id, bars, acts in (
        ("CRE_LONG_6F", cre_long_bars, cre_actions),
        ("LEGACY_CORE_4F", core_bars, core_actions),
    ):
        c_rows, f_rows, d_rows, p_rows, s_rows, nw, rl, exd = run_plan_r06(
            plan_id, bars, acts, vintage_by_id, taiex_by_date
        )
        all_comp.extend(c_rows)
        all_fold.extend(f_rows)
        all_diag.extend(d_rows)
        all_pred.extend(p_rows)
        all_supp.extend(s_rows)
        if plan_id == "CRE_LONG_6F":
            primary_nnls_weights = nw
            primary_ridge_log = rl
            primary_ex_div = exd

    _write_csv(output, "r06-primary-comparisons.csv", all_comp)
    _write_csv(output, "r06-fold-breakdown.csv", all_fold)
    _write_csv(output, "r06-decision-diagnostics.csv", all_diag)
    _write_csv_gz(output, "r06-predictions.csv.gz", all_pred)

    primary_conf = [
        r for r in all_comp if r["comparison_role"] == "PRIMARY_CONFIRMATORY"
    ]
    supp_primary = [
        r
        for r in all_supp
        if r["plan_id"] == "CRE_LONG_6F" and r["domain"] == "economic"
    ]
    summary = {
        "r06_id": "R06-Incremental-TAIEX-v1.1",
        "adr_reference": "decisions/ADR-037.md",
        "design_reference": "research/r06-design-proposal.md",
        "evidence_tier": EVIDENCE_TIER,
        "strict_pit_certified": False,
        "frozen_dataset_admission_matrix_sha256": frozen_matrix_sha,
        "frozen_dataset_admission_matrix_unchanged": True,
        "new_strict_pit_observations": 0,
        "decision_contract": "DC1 (18:00 Asia/Taipei)",
        "taiex_panel_verification": taiex_meta,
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
                "bonf9875_low": r["bonf9875_low"],
                "bonf9875_high": r["bonf9875_high"],
                "positive_folds": f"{r['positive_folds']}/{r['total_folds']}",
                "min_lofo_estimate": r["min_lofo_estimate"],
                "formal_pass": r["formal_pass"],
            }
            for r in primary_conf
        ],
        "supplementary_diagnostics_cre_long_economic": [
            {
                "comparison_id": r["comparison_id"],
                "track": r["track"],
                "candidate_model": r["candidate_model"],
                "control_model": r["control_model"],
                "point_estimate": r["point_estimate"],
                "bonf9875_low": r["bonf9875_low"],
                "bonf9875_high": r["bonf9875_high"],
                "positive_folds": f"{r['positive_folds']}/{r['total_folds']}",
                "min_lofo_estimate": r["min_lofo_estimate"],
            }
            for r in supp_primary
        ],
        "taiex_nnls_nonzero_weights_cre_long_economic": primary_nnls_weights,
        "selected_ridge_alphas_cre_long_economic": primary_ridge_log,
        "ex_div_sensitivity_cre_long_economic": primary_ex_div,
        "any_primary_formal_pass": any(r["formal_pass"] for r in primary_conf),
        "any_control_formal_pass": any(
            r["formal_pass"]
            for r in all_comp
            if r["comparison_role"] != "PRIMARY_CONFIRMATORY"
        ),
        "r06b_authorized": False,
        "e09_holdout_untouched": True,
    }
    (output / "r06-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1])
    target.mkdir(parents=True)
    run(target)
