"""R08-OOS Stage 2 (ADR-044): 100% offline 2024-12-31 frozen OOS diagnostic (2025-2026).

Strictly zero network or subprocess imports. Reuses sealed CRE (2015-2024) data,
verified R08-OOS external archive (`../owner/research-archives/r08-oos-2025-2026/`),
frozen R04/R06/R07A/R07B model & ledger math, and handles the June 2025 1-for-4 split
without forward leakage or synthetic split jumps.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import random
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from scripts.m3b_model import CLASSES, classify
from scripts.r04_cre import (
    CORE_DIR,
    EVIDENCE_TIER,
    PRIOR_R03A,
    PRIOR_R04A,
    load_local_panels,
    read_csv,
    sha256_file,
    verify_frozen_admission_matrix,
    verify_sha256sums,
)
from scripts.r04_stage_b import (
    _quantile,
    compute_targets,
    predict_linear,
    risk_diagnostics,
    spearman_ic,
)
from scripts.r05_downside import (
    _prefix_ext,
    _write_csv,
    brier_skill,
    mean_paired_gain,
    qlike_loss_monotonic,
)
from scripts.r06_incremental import fit_nnls_scaled_r06
from scripts.r07_endogenous import (
    PRED_FLOOR,
    TRACK_R_FEATURE_KEYS,
    TRACK_R_MODEL_SPECS,
    TRACK_V_MODEL_SPECS,
    _build_fold_masks_with_cutoff,
    clip_and_renormalize,
    compute_r07_features,
    compute_regime_targets,
    compute_sample_weights,
    fit_qlike_glm,
    fit_softmax_l2,
    multiclass_brier_loss,
    multiclass_classification_metrics,
    multiclass_nll_loss,
    predict_qlike_glm,
    predict_softmax_l2,
    select_alpha_track_r,
    select_alpha_track_v,
)
from scripts.r07b_voltarget import (
    ANNUAL_SESSIONS,
    BASE_SLIPPAGE,
    BOOTSTRAP_DRAWS,
    BOOTSTRAP_SEED,
    PRIMARY_DELTA_W,
    SCENARIOS,
    SELL_TAX_RATE,
    ZERO,
    BarRec,
    DivAction,
    LedgerConfig,
    _map_dividends_to_sessions,
    compute_exdiv_clean_rv20,
    compute_fee,
    compute_model_v0_signals,
    compute_portfolio_summary,
    compute_sell_tax,
    compute_sharpe_ddof1,
    daily_returns_from_ledger,
    max_affordable_buy_units,
    min_one_unit_buy_cash,
    unstratified_cbb_and_ledoit_wolf,
)

ROOT = Path.cwd().parent
R08_OOS_ARCHIVE = ROOT / "owner/research-archives/r08-oos-2025-2026"
CRE_LONG_START = "2015-05-04"
MODEL_FREEZE_CUTOFF = "2024-12-31"
OOS_VAL_BEGIN = "2025-01-01"

OOS_TRACK_V_MODELS = (
    "VB0",
    "VB20",
    "VMX",
    "QLIKE_HAR_CC",
    "QLIKE_HAR_RS_EXP",
    "QLIKE_HAR_OHLC_EXP",
)
OOS_TRACK_R_MODELS = (
    "RB_FREQ",
    "RB_FREQ_DECAY",
    "REGIME_SOFTMAX_EXP",
    "REGIME_SOFTMAX_DECAY",
)
OOS_STRATEGIES = (
    "B1",
    "B1_NO_REINV",
    "VT_VMX",
    "VT_QLIKE_CC",
    "VT_RV20",
    "VT_RV20_CLEAN",
    "MODEL_V0",
)

RELATIVE_ARCHIVE_IDS = {
    "core": "../owner/data/0050-m3b-v1",
    "r03a": "../owner/benchmark/r03a-v1.0",
    "r04a": "../owner/benchmark/r04-stage-a-v1.0",
    "r08_oos": "../owner/research-archives/r08-oos-2025-2026",
}


@dataclass(frozen=True)
class SplitAction:
    split_id: str
    effective_split_date: str
    split_ratio: int


def _write_json(output: Path, filename: str, payload: dict) -> None:
    (output / filename).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _write_csv_gz_deterministic(output: Path, filename: str, rows: list[dict]) -> None:
    if not rows:
        raise ValueError(f"refusing to write empty gzip CSV: {filename}")
    cols = list(dict.fromkeys(k for r in rows for k in r))
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    raw = buf.getvalue().encode("utf-8")
    with (
        (output / filename).open("wb") as raw_f,
        gzip.GzipFile(
            filename="", mode="wb", fileobj=raw_f, compresslevel=2, mtime=0
        ) as gz,
    ):
        gz.write(raw)


def _pearson_ic(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx <= 1e-18 or vy <= 1e-18:
        return None
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    return cov / math.sqrt(vx * vy)


# ---------------------------------------------------------------------------
# Split-Aware Data Assembly (CRE 2015-2024 + Verified OOS 2025-2026)
# ---------------------------------------------------------------------------


def build_forward_split_adjusted_series(
    bars: list[dict],
    actions: list[dict],
    splits: list[SplitAction],
) -> tuple[list[dict], list[dict]]:
    """Scale post-split bars & dividends forward by cumulative split ratio.

    Preserves all pre-split bars (including entire 2015-2024 CRE window) bit-identically,
    and eliminates synthetic overnight split drops in returns, RS variance, SMA120,
    DD60, and cross-split H20 total-return targets.
    """
    sorted_splits = sorted(splits, key=lambda s: s.effective_split_date)
    adj_bars: list[dict] = []
    for b in bars:
        mult = 1
        for sp in sorted_splits:
            if b["date"] >= sp.effective_split_date:
                mult *= sp.split_ratio
        if mult == 1:
            adj_bars.append(dict(b))
        else:
            m_dec = Decimal(mult)
            adj_bars.append(
                b
                | {
                    "open": str(Decimal(str(b["open"])) * m_dec),
                    "high": str(Decimal(str(b["high"])) * m_dec),
                    "low": str(Decimal(str(b["low"])) * m_dec),
                    "close": str(Decimal(str(b["close"])) * m_dec),
                }
            )

    adj_actions: list[dict] = []
    for act in actions:
        mult = 1
        for sp in sorted_splits:
            if act["effective_ex_date"] >= sp.effective_split_date:
                mult *= sp.split_ratio
        if mult == 1:
            adj_actions.append(dict(act))
        else:
            adj_actions.append(
                act
                | {
                    "gross_cash": str(Decimal(str(act["gross_cash"])) * Decimal(mult)),
                }
            )
    return adj_bars, adj_actions


def load_cre_plus_oos(archive_dir: Path) -> dict:
    """Verify SHA256SUMS and assemble synchronized raw-execution & split-adjusted panels."""
    matrix_sha = verify_frozen_admission_matrix()
    verify_sha256sums(PRIOR_R03A)
    verify_sha256sums(PRIOR_R04A)
    verify_sha256sums(CORE_DIR)
    verify_sha256sums(archive_dir)

    _, _, _, cre_long_bars, cre_actions, cre_vintage = load_local_panels()
    if (
        cre_long_bars[0]["date"] != CRE_LONG_START
        or cre_long_bars[-1]["date"] != MODEL_FREEZE_CUTOFF
    ):
        raise ValueError(
            f"unexpected CRE_LONG boundaries: {cre_long_bars[0]['date']}..{cre_long_bars[-1]['date']}"
        )

    oos_raw_bars = read_csv(archive_dir / "0050-oos-2025-2026-bars.csv")
    oos_raw_actions = read_csv(archive_dir / "0050-oos-2025-2026-actions.csv")
    oos_raw_splits = read_csv(archive_dir / "0050-oos-2025-2026-splits.csv")

    if not oos_raw_bars or oos_raw_bars[0]["date"] <= MODEL_FREEZE_CUTOFF:
        raise ValueError("OOS bars must strictly follow 2024-12-31")

    for i in range(1, len(oos_raw_bars)):
        if oos_raw_bars[i]["date"] <= oos_raw_bars[i - 1]["date"]:
            raise ValueError("OOS bars not strictly increasing")

    splits = [
        SplitAction(
            split_id=r["split_id"],
            effective_split_date=r["effective_split_date"],
            split_ratio=int(r["split_ratio"]),
        )
        for r in oos_raw_splits
    ]

    oos_actions_norm = []
    vintage_by_id = dict(cre_vintage)
    for r in oos_raw_actions:
        aid = r["action_id"]
        pay_d = r["payment_date"]
        oos_actions_norm.append(
            {
                "action_id": aid,
                "effective_ex_date": r["effective_ex_date"],
                "payment_date": pay_d,
                "gross_cash": r["cash_per_share"],
                "C1": "True",
                "C2": "True",
                "C3": "True",
                "C4": "False",
            }
        )
        vintage_by_id[aid] = f"{pay_d}T18:00:00+08:00"

    raw_bars = cre_long_bars + oos_raw_bars
    raw_actions = [
        a for a in cre_actions if a["effective_ex_date"] >= CRE_LONG_START
    ] + oos_actions_norm

    adj_bars, adj_actions = build_forward_split_adjusted_series(
        raw_bars, raw_actions, splits
    )

    # Assert strict prefix preservation against CRE_LONG
    if adj_bars[: len(cre_long_bars)] != cre_long_bars:
        raise ValueError("forward split adjustment mutated 2015-2024 CRE prefix!")

    return {
        "matrix_sha": matrix_sha,
        "cre_long_bars": cre_long_bars,
        "cre_actions": [
            a for a in cre_actions if a["effective_ex_date"] >= CRE_LONG_START
        ],
        "cre_vintage": cre_vintage,
        "raw_bars": raw_bars,
        "raw_actions": raw_actions,
        "adj_bars": adj_bars,
        "adj_actions": adj_actions,
        "vintage_by_id": vintage_by_id,
        "splits": splits,
        "oos_first_date": oos_raw_bars[0]["date"],
        "oos_last_date": oos_raw_bars[-1]["date"],
    }


# ---------------------------------------------------------------------------
# Strictly 2024-12-31 Frozen Track V & Track R Model Fitting & Evaluation
# ---------------------------------------------------------------------------


def fit_frozen_2024_models(
    *,
    adj_bars: list[dict],
    adj_actions: list[dict],
    vintage_by_id: dict,
    cre_long_bars: list[dict],
    cre_actions: list[dict],
    cre_vintage: dict,
) -> dict:
    """Fit Track V & Track R strictly on matured obs with cutoff <= 2024-12-31 18:00."""
    dates = [r["date"] for r in adj_bars]
    features = compute_r07_features(adj_bars)
    base_targets = compute_targets(adj_bars, adj_actions, vintage_by_id, horizon=20)
    regime_targets = compute_regime_targets(base_targets, features, vol_scaled=False)

    # Assert exact bit-parity of 2015-2024 features and matured targets vs isolated CRE_LONG
    cre_feats = compute_r07_features(cre_long_bars)
    if features[: len(cre_long_bars)] != cre_feats:
        raise ValueError("features before 2025 diverged from isolated CRE_LONG")
    cre_targets = compute_targets(cre_long_bars, cre_actions, cre_vintage, horizon=20)
    for i, ct in enumerate(cre_targets):
        if ct is not None and ct["exit_date"] <= MODEL_FREEZE_CUTOFF:
            bt = base_targets[i]
            if bt is None or abs(bt["economic_risk"] - ct["economic_risk"]) > 1e-15:
                raise ValueError(f"target parity failure at idx={i} ({dates[i]})")

    last_oos_d = dates[-1]
    oos_eval_end = f"{int(last_oos_d[:4]) + 1}-01-01"
    folds = [(OOS_VAL_BEGIN, oos_eval_end)]

    v_masks = _build_fold_masks_with_cutoff(
        adj_bars, base_targets, CRE_LONG_START, folds, "economic"
    )
    r_masks = _build_fold_masks_with_cutoff(
        adj_bars, regime_targets, CRE_LONG_START, folds, "economic"
    )
    _, _, _, v_cutoff_idx, v_train_idxs, v_val_idxs = v_masks[0]
    _, _, _, r_cutoff_idx, r_train_idxs, r_val_idxs = r_masks[0]

    # Strict zero-leakage firewall assertions
    if (
        dates[v_cutoff_idx] != MODEL_FREEZE_CUTOFF
        or dates[r_cutoff_idx] != MODEL_FREEZE_CUTOFF
    ):
        raise ValueError(
            f"unexpected freeze cutoff date: {dates[v_cutoff_idx]} / {dates[r_cutoff_idx]}"
        )
    for i in v_train_idxs:
        tgt = base_targets[i]
        if (
            tgt["anchor_date"] > MODEL_FREEZE_CUTOFF
            or tgt["exit_date"] > MODEL_FREEZE_CUTOFF
        ):
            raise ValueError(f"Track V training leakage detected at {tgt}")
    for i in r_train_idxs:
        tgt = regime_targets[i]
        if (
            tgt["anchor_date"] > MODEL_FREEZE_CUTOFF
            or tgt["exit_date"] > MODEL_FREEZE_CUTOFF
        ):
            raise ValueError(f"Track R training leakage detected at {tgt}")

    # Fit Track V
    v_tr_y = [base_targets[i]["economic_risk"] for i in v_train_idxs]
    vb0_mean = max(sum(v_tr_y) / len(v_tr_y), PRED_FLOOR)
    sigma_target = math.sqrt(ANNUAL_SESSIONS * vb0_mean)
    v_models: dict[str, dict] = {}
    v_serialized: dict[str, dict] = {}

    for m in OOS_TRACK_V_MODELS:
        if m == "VB0":
            v_models[m] = {"kind": "mean", "value": vb0_mean}
            v_serialized[m] = {"kind": "mean", "value": round(vb0_mean, 12)}
        elif m == "VB20":
            v_models[m] = {"kind": "rv20"}
            v_serialized[m] = {"kind": "rv20"}
        else:
            spec = TRACK_V_MODEL_SPECS[m]
            keys = spec["keys"]
            if spec["kind"] == "nnls":
                tr_x = [[1.0, *(features[i][k] for k in keys)] for i in v_train_idxs]
                coef = fit_nnls_scaled_r06(tr_x, v_tr_y)
                v_models[m] = {"kind": "nnls", "keys": keys, "coef": coef}
                v_serialized[m] = {
                    "kind": "nnls",
                    "intercept": round(coef[0], 10),
                    **{k: round(coef[p + 1], 10) for p, k in enumerate(keys)},
                }
            else:
                tr_w, n_eff = compute_sample_weights(v_train_idxs, v_cutoff_idx, None)
                alpha, used_fb, fb_reason = select_alpha_track_v(
                    v_train_idxs,
                    features,
                    base_targets,
                    keys,
                    dates,
                    CRE_LONG_START,
                    "economic",
                    "economic_risk",
                    None,
                )
                tr_x = [[features[i][k] for k in keys] for i in v_train_idxs]
                glm = fit_qlike_glm(tr_x, v_tr_y, tr_w, alpha)
                v_models[m] = {
                    "kind": "qlike_glm",
                    "keys": keys,
                    "model": glm,
                    "alpha": alpha,
                }
                v_serialized[m] = {
                    "kind": "qlike_glm",
                    "alpha": alpha,
                    "used_fallback": used_fb,
                    "fallback_reason": fb_reason,
                    "n_eff": round(n_eff, 2),
                    "intercept_b": round(glm["b"], 8),
                    **{k: round(glm["w"][p], 8) for p, k in enumerate(keys)},
                }

    # Fit Track R
    r_tr_y = [regime_targets[i]["economic_class"] for i in r_train_idxs]
    r_tr_x = [[features[i][k] for k in TRACK_R_FEATURE_KEYS] for i in r_train_idxs]
    r_models: dict[str, dict] = {}
    r_serialized: dict[str, dict] = {}

    for m in OOS_TRACK_R_MODELS:
        spec = TRACK_R_MODEL_SPECS[m]
        hl = spec["half_life"]
        tr_w, n_eff = compute_sample_weights(r_train_idxs, r_cutoff_idx, hl)
        if spec["kind"] == "freq":
            cw = [0.0, 0.0, 0.0]
            for yi, wi in zip(r_tr_y, tr_w, strict=True):
                cw[CLASSES.index(yi)] += wi
            pi = clip_and_renormalize(cw)
            r_models[m] = {"kind": "freq", "probs": pi}
            r_serialized[m] = {
                "kind": "freq",
                "half_life": hl,
                "n_eff": round(n_eff, 2),
                "probs": {c: round(pi[idx], 6) for idx, c in enumerate(CLASSES)},
            }
        else:
            alpha, used_fb, fb_reason = select_alpha_track_r(
                r_train_idxs,
                features,
                regime_targets,
                TRACK_R_FEATURE_KEYS,
                dates,
                CRE_LONG_START,
                "economic",
                "economic_class",
                hl,
            )
            sm = fit_softmax_l2(r_tr_x, r_tr_y, tr_w, alpha)
            r_models[m] = {"kind": "softmax", "model": sm, "alpha": alpha}
            d = sm["d"]
            params = sm["params"]
            r_serialized[m] = {
                "kind": "softmax",
                "half_life": hl,
                "alpha": alpha,
                "used_fallback": used_fb,
                "fallback_reason": fb_reason,
                "n_eff": round(n_eff, 2),
                "b_flat": 0.0,
                "b_bear": round(params[3 * d], 6),
                "b_bull": round(params[3 * d + 1], 6),
                "w_flat": {
                    k: round(params[j], 6) for j, k in enumerate(TRACK_R_FEATURE_KEYS)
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

    return {
        "features": features,
        "base_targets": base_targets,
        "regime_targets": regime_targets,
        "v_cutoff_idx": v_cutoff_idx,
        "v_train_idxs": v_train_idxs,
        "v_val_idxs": v_val_idxs,
        "r_cutoff_idx": r_cutoff_idx,
        "r_train_idxs": r_train_idxs,
        "r_val_idxs": r_val_idxs,
        "vb0_mean": vb0_mean,
        "sigma_target": sigma_target,
        "v_models": v_models,
        "r_models": r_models,
        "v_serialized": v_serialized,
        "r_serialized": r_serialized,
    }


def _predict_frozen_track_v(m_id: str, feat: dict, v_models: dict) -> float:
    mrec = v_models[m_id]
    kind = mrec["kind"]
    if kind == "mean":
        return mrec["value"]
    if kind == "rv20":
        return max(float(feat["RV20"]), PRED_FLOOR)
    keys = mrec["keys"]
    if kind == "nnls":
        x_row = [[1.0, *(feat[k] for k in keys)]]
        return predict_linear(x_row, mrec["coef"], floor=PRED_FLOOR)[0]
    x_row = [[feat[k] for k in keys]]
    return predict_qlike_glm(mrec["model"], x_row)[0]


def _circular_block_bootstrap_1d(
    cand_losses: list[float],
    ctrl_losses: list[float],
    *,
    metric_kind: str,
    block_len: int,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
) -> dict:
    n = len(cand_losses)
    if n < 10:
        return {"ci95_low": None, "ci95_high": None, "p_two_sided": None}
    rng = random.Random(seed)
    pref_c = _prefix_ext(cand_losses)
    pref_r = _prefix_ext(ctrl_losses)
    samples = []
    for _ in range(draws):
        c_sum = 0.0
        r_sum = 0.0
        drawn = 0
        while drawn < n:
            start = rng.randrange(n)
            take = min(n - drawn, block_len)
            end = start + take
            c_sum += pref_c[end] - pref_c[start]
            r_sum += pref_r[end] - pref_r[start]
            drawn += take
        if metric_kind == "qlike_gain":
            samples.append((r_sum - c_sum) / n)
        elif metric_kind == "mbss":
            samples.append(1.0 - c_sum / r_sum if r_sum > 0.0 else 0.0)
        else:
            raise ValueError(f"unsupported metric_kind: {metric_kind}")
    samples.sort()
    ge_zero = sum(1 for s in samples if s >= 0.0)
    le_zero = sum(1 for s in samples if s <= 0.0)
    p_two = min(1.0, 2.0 * (min(ge_zero, le_zero) + 1.0) / (draws + 1.0))
    return {
        "ci95_low": _quantile(samples, 0.025),
        "ci95_high": _quantile(samples, 0.975),
        "p_two_sided": p_two,
    }


def evaluate_track_v_window(
    *,
    window_id: str,
    win_start: str,
    win_end: str,
    bundle: dict,
    adj_bars: list[dict],
) -> tuple[list[dict], list[dict]]:
    features = bundle["features"]
    targets = bundle["base_targets"]
    v_models = bundle["v_models"]

    eval_idxs = [
        i
        for i in bundle["v_val_idxs"]
        if win_start <= targets[i]["anchor_date"] <= win_end
        and targets[i]["exit_date"] <= adj_bars[-1]["date"]
    ]
    preds_by_m: dict[str, list[float]] = {m: [] for m in OOS_TRACK_V_MODELS}
    losses_by_m: dict[str, list[float]] = {m: [] for m in OOS_TRACK_V_MODELS}
    actuals: list[float] = []
    pred_rows: list[dict] = []

    for i in eval_idxs:
        tgt = targets[i]
        y = tgt["economic_risk"]
        actuals.append(y)
        for m in OOS_TRACK_V_MODELS:
            p = _predict_frozen_track_v(m, features[i], v_models)
            lv = qlike_loss_monotonic(p, y)
            preds_by_m[m].append(p)
            losses_by_m[m].append(lv)
            pred_rows.append(
                {
                    "window_id": window_id,
                    "track": "V",
                    "anchor_date": tgt["anchor_date"],
                    "entry_date": tgt["entry_date"],
                    "exit_date": tgt["exit_date"],
                    "model_id": m,
                    "prediction": round(p, 12),
                    "actual": round(y, 12),
                    "qlike_loss": round(lv, 12),
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )

    summary_rows: list[dict] = []
    ctrl_losses = losses_by_m["VB0"]
    for m in OOS_TRACK_V_MODELS:
        preds = preds_by_m[m]
        losses = losses_by_m[m]
        mean_qlike = sum(losses) / len(losses)
        gain_vs_vb0 = mean_paired_gain(losses, ctrl_losses)
        ci20 = (
            _circular_block_bootstrap_1d(
                losses, ctrl_losses, metric_kind="qlike_gain", block_len=20
            )
            if m != "VB0"
            else {"ci95_low": 0.0, "ci95_high": 0.0, "p_two_sided": 1.0}
        )
        ci40 = (
            _circular_block_bootstrap_1d(
                losses, ctrl_losses, metric_kind="qlike_gain", block_len=40
            )
            if m != "VB0"
            else {"ci95_low": 0.0, "ci95_high": 0.0, "p_two_sided": 1.0}
        )
        ci60 = (
            _circular_block_bootstrap_1d(
                losses, ctrl_losses, metric_kind="qlike_gain", block_len=60
            )
            if m != "VB0"
            else {"ci95_low": 0.0, "ci95_high": 0.0, "p_two_sided": 1.0}
        )
        diag = risk_diagnostics(preds, actuals)
        sp_ic = spearman_ic(preds, actuals) if len(set(preds)) > 1 else None
        pe_ic = _pearson_ic(preds, actuals)
        summary_rows.append(
            {
                "window_id": window_id,
                "track": "V",
                "model_id": m,
                "control_id": "VB0",
                "n_eval": len(eval_idxs),
                "first_anchor_date": targets[eval_idxs[0]]["anchor_date"],
                "last_anchor_date": targets[eval_idxs[-1]]["anchor_date"],
                "mean_qlike": round(mean_qlike, 8),
                "qlike_gain_vs_vb0": round(gain_vs_vb0, 8),
                "ci95_b20_low": round(ci20["ci95_low"], 8)
                if ci20["ci95_low"] is not None
                else "",
                "ci95_b20_high": round(ci20["ci95_high"], 8)
                if ci20["ci95_high"] is not None
                else "",
                "ci95_b40_low": round(ci40["ci95_low"], 8)
                if ci40["ci95_low"] is not None
                else "",
                "ci95_b40_high": round(ci40["ci95_high"], 8)
                if ci40["ci95_high"] is not None
                else "",
                "ci95_b60_low": round(ci60["ci95_low"], 8)
                if ci60["ci95_low"] is not None
                else "",
                "ci95_b60_high": round(ci60["ci95_high"], 8)
                if ci60["ci95_high"] is not None
                else "",
                "spearman_ic": round(sp_ic, 6) if sp_ic is not None else "",
                "pearson_ic": round(pe_ic, 6) if pe_ic is not None else "",
                "calibration_ratio": (
                    round(diag["calibration_ratio"], 6)
                    if diag["calibration_ratio"] is not None
                    else ""
                ),
                "tertile_risk_ratio": (
                    round(diag["tertile_risk_ratio"], 6)
                    if diag["tertile_risk_ratio"] is not None
                    else ""
                ),
                "evidence_tier": EVIDENCE_TIER,
                "strict_pit_certified": False,
            }
        )
    return summary_rows, pred_rows


def evaluate_track_r_window(
    *,
    window_id: str,
    win_start: str,
    win_end: str,
    bundle: dict,
    adj_bars: list[dict],
) -> tuple[list[dict], dict]:
    features = bundle["features"]
    targets = bundle["regime_targets"]
    r_models = bundle["r_models"]

    eval_idxs = [
        i
        for i in bundle["r_val_idxs"]
        if win_start <= targets[i]["anchor_date"] <= win_end
        and targets[i]["exit_date"] <= adj_bars[-1]["date"]
    ]
    actuals = [targets[i]["economic_class"] for i in eval_idxs]
    x_eval = [[features[i][k] for k in TRACK_R_FEATURE_KEYS] for i in eval_idxs]

    probs_by_m: dict[str, list[list[float]]] = {}
    mbs_by_m: dict[str, list[float]] = {}
    nll_by_m: dict[str, list[float]] = {}
    for m in OOS_TRACK_R_MODELS:
        mrec = r_models[m]
        if mrec["kind"] == "freq":
            probs_list = [mrec["probs"]] * len(eval_idxs)
        else:
            probs_list = predict_softmax_l2(mrec["model"], x_eval)
        probs_by_m[m] = probs_list
        mbs_by_m[m] = [
            multiclass_brier_loss(p, y)
            for p, y in zip(probs_list, actuals, strict=True)
        ]
        nll_by_m[m] = [
            multiclass_nll_loss(p, y) for p, y in zip(probs_list, actuals, strict=True)
        ]

    summary_rows: list[dict] = []
    details_by_m: dict[str, dict] = {}
    ctrl_mbs = mbs_by_m["RB_FREQ"]
    class_dist = {c: actuals.count(c) for c in CLASSES}

    for m in OOS_TRACK_R_MODELS:
        probs_list = probs_by_m[m]
        mbs_list = mbs_by_m[m]
        clf_m = multiclass_classification_metrics(actuals, probs_list)
        mbss = brier_skill(mbs_list, ctrl_mbs)
        ci40 = (
            _circular_block_bootstrap_1d(
                mbs_list, ctrl_mbs, metric_kind="mbss", block_len=40
            )
            if m != "RB_FREQ"
            else {"ci95_low": 0.0, "ci95_high": 0.0, "p_two_sided": 1.0}
        )
        preds_cls = [classify(p) for p in probs_list]
        cm = {
            act_c: {
                pred_c: sum(
                    1
                    for y, pr in zip(actuals, preds_cls, strict=True)
                    if y == act_c and pr == pred_c
                )
                for pred_c in CLASSES
            }
            for act_c in CLASSES
        }
        per_c = clf_m["per_class"]
        summary_rows.append(
            {
                "window_id": window_id,
                "track": "R",
                "model_id": m,
                "control_id": "RB_FREQ",
                "n_eval": len(eval_idxs),
                "first_anchor_date": targets[eval_idxs[0]]["anchor_date"],
                "last_anchor_date": targets[eval_idxs[-1]]["anchor_date"],
                "mean_mbs": round(clf_m["mean_mbs"], 8),
                "mean_nll": round(clf_m["mean_nll"], 8),
                "mbss_vs_rb_freq": round(mbss, 8),
                "ci95_b40_low": round(ci40["ci95_low"], 8)
                if ci40["ci95_low"] is not None
                else "",
                "ci95_b40_high": round(ci40["ci95_high"], 8)
                if ci40["ci95_high"] is not None
                else "",
                "balanced_accuracy": (
                    round(clf_m["balanced_accuracy"], 6)
                    if clf_m["balanced_accuracy"] is not None
                    else ""
                ),
                "macro_f1": round(clf_m["macro_f1"], 6),
                "actual_bull": class_dist["BULL"],
                "actual_flat": class_dist["FLAT"],
                "actual_bear": class_dist["BEAR"],
                "pred_bull": per_c["BULL"]["predicted"],
                "pred_flat": per_c["FLAT"]["predicted"],
                "pred_bear": per_c["BEAR"]["predicted"],
                "bear_tp": per_c["BEAR"]["tp"],
                "evidence_tier": EVIDENCE_TIER,
                "strict_pit_certified": False,
            }
        )
        details_by_m[m] = {
            "confusion_matrix": cm,
            "per_class": per_c,
        }

    return summary_rows, {
        "window_id": window_id,
        "n_eval": len(eval_idxs),
        "actual_distribution": class_dist,
        "models": details_by_m,
    }


# ---------------------------------------------------------------------------
# Split-Aware Whole-Lot Decimal Ledger & Independent Zero-Tolerance Reconciler
# ---------------------------------------------------------------------------


def build_daily_oos_weight_signals(
    *,
    adj_bars: list[dict],
    features: list[dict | None],
    v_models: dict,
    sigma_target: float,
    rv20_clean: list[float | None],
    model_v0_sig: list[float | None],
) -> dict[str, list[dict | None]]:
    """Build strictly causal 2024-12-31 frozen target weights at each anchor bar index."""
    n = len(adj_bars)
    dates = [r["date"] for r in adj_bars]
    out: dict[str, list[dict | None]] = {s: [None] * n for s in OOS_STRATEGIES}
    strat_to_v = {
        "VT_VMX": "VMX",
        "VT_QLIKE_CC": "QLIKE_HAR_CC",
        "VT_RV20": "RV20",
        "VT_RV20_CLEAN": "RV20_CLEAN",
    }

    for i in range(n):
        d = dates[i]
        out["B1"][i] = {"anchor_date": d, "fold": 0, "w_raw": 1.0}
        out["B1_NO_REINV"][i] = {"anchor_date": d, "fold": 0, "w_raw": 1.0}
        if model_v0_sig[i] is not None:
            out["MODEL_V0"][i] = {
                "anchor_date": d,
                "fold": 0,
                "w_raw": model_v0_sig[i],
            }
        if features[i] is None:
            continue
        for strat, vm in strat_to_v.items():
            if vm == "RV20":
                v_hat = max(float(features[i]["RV20"]), PRED_FLOOR)
            elif vm == "RV20_CLEAN":
                if rv20_clean[i] is None:
                    continue
                v_hat = max(float(rv20_clean[i]), PRED_FLOOR)
            else:
                v_hat = _predict_frozen_track_v(vm, features[i], v_models)
            sigma_hat = math.sqrt(ANNUAL_SESSIONS * max(v_hat, PRED_FLOOR))
            w_raw = min(1.0, max(0.0, sigma_target / sigma_hat))
            out[strat][i] = {
                "anchor_date": d,
                "fold": 0,
                "train_cutoff_date": MODEL_FREEZE_CUTOFF,
                "sigma_target": sigma_target,
                "sigma_hat": sigma_hat,
                "w_raw": w_raw,
            }
    return out


def simulate_r08_ledger(
    *,
    all_bars: list[BarRec],
    sim_start_idx: int,
    sim_end_idx: int,
    anchor_signals: list[dict | None],
    div_actions: list[DivAction],
    splits: list[SplitAction],
    config: LedgerConfig,
    strategy_kind: str,
    delta_w: float = PRIMARY_DELTA_W,
) -> tuple[list[dict], list[dict]]:
    """Split-aware whole-lot Decimal ledger matching R07B mechanics exactly."""
    if sim_start_idx < 1 or sim_end_idx <= sim_start_idx:
        raise ValueError("invalid simulation index bounds")

    sim_sessions = [all_bars[i].date for i in range(sim_start_idx, sim_end_idx)]
    by_ex, by_pay = _map_dividends_to_sessions(sim_sessions, div_actions)
    split_by_date = {sp.effective_split_date: sp for sp in splits}

    eligible_prefix_idxs: list[int] = []
    idx_to_elig_pos: dict[int, int] = {}
    for idx, b in enumerate(all_bars):
        if b.open_available:
            idx_to_elig_pos[idx] = len(eligible_prefix_idxs)
            eligible_prefix_idxs.append(idx)

    cash = config.starting_cash
    shares = 0
    div_receivable = ZERO
    pending_payouts: dict[tuple[str, str], Decimal] = {}
    div_cash_since_buy = ZERO
    initial_entry_done = False

    daily_rf = config.cash_interest_annual / Decimal(ANNUAL_SESSIONS)
    daily_rows: list[dict] = []
    fills: list[dict] = []

    for bar_idx in range(sim_start_idx, sim_end_idx):
        bar = all_bars[bar_idx]
        s_date = bar.date

        # 0. Cash interest (0 in base)
        cash_interest = cash * daily_rf if daily_rf > ZERO else ZERO
        cash += cash_interest

        # 0b. Pre-open stock split share multiplication (exact integer ratio)
        split_ratio = 1
        sp = split_by_date.get(s_date)
        if sp is not None:
            split_ratio = sp.split_ratio
            shares *= split_ratio

        # 1. Pre-open dividend entitlement accrual (uses split-adjusted shares entering open)
        entitlement = ZERO
        for act in by_ex.get(s_date, ()):
            amt = Decimal(shares) * act.cash_per_share
            if amt > ZERO:
                entitlement += amt
                div_receivable += amt
                pending_payouts[(act.ex_date, act.action_id)] = (
                    pending_payouts.get((act.ex_date, act.action_id), ZERO) + amt
                )

        # 2. Pre-open dividend payout (none in 2025-2026)
        div_before_open = ZERO
        for ex_d, act in by_pay.get((s_date, True), ()):
            amt = pending_payouts.pop((ex_d, act.action_id), ZERO)
            if amt > ZERO:
                div_before_open += amt
                div_receivable -= amt
                cash += amt
                div_cash_since_buy += amt

        # 3. Causal signal lookup & prior-close split-continuous portfolio valuation
        open_target_w: float | None = None
        signal_anchor_date: str | None = None
        signal_fold: int | None = None
        trade_reason: str | None = None

        if bar.open_available:
            elig_pos = idx_to_elig_pos[bar_idx]
            anchor_pos = elig_pos - config.delay
            delayed_anchor_idx = (
                eligible_prefix_idxs[anchor_pos] if anchor_pos >= 0 else None
            )
            sig = (
                anchor_signals[delayed_anchor_idx]
                if delayed_anchor_idx is not None
                else None
            )

            # Critical split-continuity guard:
            # prior_shares * prior_close_raw == current_shares_after_split * (prior_close_raw / split_ratio)
            prior_close_raw = all_bars[bar_idx - 1].close
            prior_shares = shares // split_ratio
            prior_risk_mv = Decimal(prior_shares) * prior_close_raw
            prior_close_per_current_share = (
                prior_close_raw / Decimal(split_ratio)
                if split_ratio > 1
                else prior_close_raw
            )

            prior_div_rec_cum = div_receivable - entitlement
            prior_nav_econ = (
                cash
                + (prior_div_rec_cum if config.accrue_dividends else ZERO)
                + prior_risk_mv
            )
            prior_w_actual = (
                float(prior_risk_mv / prior_nav_econ) if prior_nav_econ > ZERO else 0.0
            )
            prior_w_max_ach = (
                float((prior_risk_mv + cash) / prior_nav_econ)
                if prior_nav_econ > ZERO
                else 0.0
            )
            min_buy = min_one_unit_buy_cash(prior_close_per_current_share, config)

            if strategy_kind == "b1_no_reinv":
                if not initial_entry_done:
                    open_target_w = 1.0
                    trade_reason = "initial_entry"
                    initial_entry_done = True
            elif strategy_kind == "b1_reinv":
                if not initial_entry_done:
                    open_target_w = 1.0
                    trade_reason = "initial_entry"
                    initial_entry_done = True
                elif div_cash_since_buy > ZERO and cash >= min_buy:
                    open_target_w = 1.0
                    trade_reason = "dividend_reinvest"
            elif strategy_kind == "model_v0":
                if sig is not None:
                    signal_anchor_date = sig["anchor_date"]
                    signal_fold = sig["fold"]
                    w_raw = float(sig["w_raw"])
                    if w_raw >= 0.5:
                        if shares == 0:
                            if cash >= min_buy:
                                open_target_w = 1.0
                                trade_reason = "model_v0_buy"
                        elif div_cash_since_buy > ZERO and cash >= min_buy:
                            open_target_w = 1.0
                            trade_reason = "dividend_reinvest"
                    elif shares > 0:
                        open_target_w = 0.0
                        trade_reason = "model_v0_sell"
            elif strategy_kind == "vol_target":
                if sig is not None:
                    signal_anchor_date = sig["anchor_date"]
                    signal_fold = sig["fold"]
                    w_raw = float(sig["w_raw"])
                    if not initial_entry_done:
                        if w_raw > 0.0 and cash >= min_buy:
                            open_target_w = w_raw
                            trade_reason = (
                                "initial_entry" if w_raw >= 1.0 else "vol_scale"
                            )
                            initial_entry_done = True
                    else:
                        if (
                            w_raw >= 1.0 - 1e-12
                            and div_cash_since_buy > ZERO
                            and cash >= min_buy
                            and prior_w_actual >= 1.0 - delta_w
                        ):
                            open_target_w = 1.0
                            trade_reason = "dividend_reinvest"
                        elif w_raw < prior_w_actual:
                            if (
                                prior_w_actual - w_raw
                            ) >= delta_w and shares >= config.lot_size:
                                open_target_w = w_raw
                                trade_reason = "vol_scale"
                        elif w_raw > prior_w_actual:
                            w_eff = min(w_raw, prior_w_max_ach)
                            if (w_eff - prior_w_actual) >= delta_w and cash >= min_buy:
                                open_target_w = w_raw
                                trade_reason = "vol_scale"
            else:
                raise ValueError(f"unsupported strategy_kind: {strategy_kind}")

        # 4. Execute whole-lot fill at bar.open
        fill_rec = None
        if open_target_w is not None and bar.open_available:
            open_nav = (
                cash
                + (div_receivable if config.accrue_dividends else ZERO)
                + Decimal(shares) * bar.open
            )
            w_dec = Decimal(str(open_target_w))
            target_units = int(
                (w_dec * open_nav) // (Decimal(config.lot_size) * bar.open)
            )
            target_shares = max(0, target_units) * config.lot_size

            if target_shares > shares:
                desired_buy_units = (target_shares - shares) // config.lot_size
                fill_price = bar.open * (
                    Decimal(1) + config.slippage * Decimal(config.slip_mult)
                )
                buy_units = max_affordable_buy_units(
                    cash,
                    desired_buy_units,
                    config.lot_size,
                    fill_price,
                    config.fee_mode,
                    config.fee_mult,
                )
                if buy_units > 0:
                    qty = buy_units * config.lot_size
                    notional = Decimal(qty) * fill_price
                    fee = compute_fee(notional, config.fee_mode, config.fee_mult)
                    slip_cost = Decimal(qty) * abs(fill_price - bar.open)
                    cash_delta = -notional - fee
                    cash += cash_delta
                    shares += qty
                    div_cash_since_buy = ZERO
                    if cash < ZERO:
                        raise ValueError(f"negative cash after buy on {s_date}: {cash}")
                    fill_rec = {
                        "date": s_date,
                        "side": "buy",
                        "quantity": qty,
                        "desired_units": desired_buy_units,
                        "executed_units": buy_units,
                        "raw_price": bar.open,
                        "fill_price": fill_price,
                        "notional": notional,
                        "commission": fee,
                        "slippage_cost": slip_cost,
                        "sell_tax": ZERO,
                        "cash_change": cash_delta,
                        "target_weight": open_target_w,
                        "reason": trade_reason,
                        "signal_anchor_date": signal_anchor_date,
                        "signal_fold": signal_fold,
                        "delay_opens": config.delay,
                    }
            elif target_shares < shares:
                sell_qty = shares - target_shares
                if sell_qty % config.lot_size != 0:
                    raise ValueError(f"sell_qty not divisible by lot_size on {s_date}")
                fill_price = bar.open * (
                    Decimal(1) - config.slippage * Decimal(config.slip_mult)
                )
                notional = Decimal(sell_qty) * fill_price
                fee = compute_fee(notional, config.fee_mode, config.fee_mult)
                tax = compute_sell_tax(notional, config.sell_tax_rate)
                slip_cost = Decimal(sell_qty) * abs(bar.open - fill_price)
                cash_delta = notional - fee - tax
                cash += cash_delta
                shares -= sell_qty
                div_cash_since_buy = ZERO
                if cash < ZERO or shares < 0:
                    raise ValueError(
                        f"invalid balance after sell on {s_date}: cash={cash}, shares={shares}"
                    )
                fill_rec = {
                    "date": s_date,
                    "side": "sell",
                    "quantity": sell_qty,
                    "desired_units": sell_qty // config.lot_size,
                    "executed_units": sell_qty // config.lot_size,
                    "raw_price": bar.open,
                    "fill_price": fill_price,
                    "notional": notional,
                    "commission": fee,
                    "slippage_cost": slip_cost,
                    "sell_tax": tax,
                    "cash_change": cash_delta,
                    "target_weight": open_target_w,
                    "reason": trade_reason,
                    "signal_anchor_date": signal_anchor_date,
                    "signal_fold": signal_fold,
                    "delay_opens": config.delay,
                }

        if fill_rec is not None:
            fills.append(fill_rec)

        # 5. Close mark & post-close dividend payout
        mark = bar.close
        div_at_close = ZERO
        for ex_d, act in by_pay.get((s_date, False), ()):
            amt = pending_payouts.pop((ex_d, act.action_id), ZERO)
            if amt > ZERO:
                div_at_close += amt
                div_receivable -= amt
                cash += amt
                div_cash_since_buy += amt

        if div_receivable < ZERO:
            raise ValueError(
                f"negative dividend_receivable on {s_date}: {div_receivable}"
            )

        risk_mv = Decimal(shares) * mark
        nav = cash + (div_receivable if config.accrue_dividends else ZERO) + risk_mv
        actual_w = float(risk_mv / nav) if nav > ZERO else 0.0

        daily_rows.append(
            {
                "date": s_date,
                "split_ratio": split_ratio,
                "open_price": bar.open,
                "close_price": mark,
                "shares": shares,
                "cash": cash,
                "cash_interest": cash_interest,
                "dividend_entitlement": entitlement,
                "dividend_before_open": div_before_open,
                "dividend_at_close": div_at_close,
                "dividend_paid": div_before_open + div_at_close,
                "dividend_receivable": div_receivable,
                "risk_market_value": risk_mv,
                "nav": nav,
                "actual_weight": actual_w,
                "open_target_weight": open_target_w,
                "trade_reason": fill_rec["reason"] if fill_rec else None,
                "signal_anchor_date": signal_anchor_date,
                "signal_fold": signal_fold,
            }
        )

    return daily_rows, fills


def reconcile_r08_ledger(
    *,
    daily: list[dict],
    fills: list[dict],
    bars_by_date: dict[str, BarRec],
    div_actions: list[DivAction],
    splits: list[SplitAction],
    config: LedgerConfig,
) -> None:
    """Independent zero-tolerance Decimal reconciler with explicit stock-split verification."""
    sim_sessions = [r["date"] for r in daily]
    by_ex, by_pay = _map_dividends_to_sessions(sim_sessions, div_actions)
    split_by_date = {sp.effective_split_date: sp for sp in splits}
    fills_by_date: dict[str, list[dict]] = {}
    for fl in fills:
        fills_by_date.setdefault(fl["date"], []).append(fl)

    cash = config.starting_cash
    shares = 0
    div_rec = ZERO
    pending: dict[tuple[str, str], Decimal] = {}
    daily_rf = config.cash_interest_annual / Decimal(ANNUAL_SESSIONS)

    for row in daily:
        d = row["date"]
        bar = bars_by_date[d]
        interest = cash * daily_rf if daily_rf > ZERO else ZERO
        cash += interest

        sp = split_by_date.get(d)
        if sp is not None:
            shares *= sp.split_ratio

        ent = ZERO
        for act in by_ex.get(d, ()):
            amt = Decimal(shares) * act.cash_per_share
            if amt > ZERO:
                ent += amt
                div_rec += amt
                pending[(act.ex_date, act.action_id)] = (
                    pending.get((act.ex_date, act.action_id), ZERO) + amt
                )

        open_div = ZERO
        for ex_d, act in by_pay.get((d, True), ()):
            amt = pending.pop((ex_d, act.action_id), ZERO)
            if amt > ZERO:
                open_div += amt
                div_rec -= amt
                cash += amt

        day_fills = fills_by_date.pop(d, [])
        if len(day_fills) > 1:
            raise ValueError(f"{d}: multiple fills on single open session")
        for fl in day_fills:
            if not bar.open_available:
                raise ValueError(f"{d}: fill on unavailable open")
            side = fl["side"]
            qty = fl["quantity"]
            if (
                type(qty) is not int
                or qty <= 0
                or qty % config.lot_size != 0
                or side not in ("buy", "sell")
            ):
                raise ValueError(f"{d}: invalid fill side or lot quantity: {fl}")
            if fl["signal_anchor_date"] is not None and fl["signal_anchor_date"] >= d:
                raise ValueError(
                    f"{d}: causal violation signal_anchor_date={fl['signal_anchor_date']} >= {d}"
                )
            direction = 1 if side == "buy" else -1
            exp_price = bar.open * (
                Decimal(1)
                + Decimal(direction) * config.slippage * Decimal(config.slip_mult)
            )
            exp_notional = Decimal(qty) * exp_price
            exp_fee = compute_fee(exp_notional, config.fee_mode, config.fee_mult)
            exp_slip = Decimal(qty) * abs(exp_price - bar.open)
            exp_tax = (
                compute_sell_tax(exp_notional, config.sell_tax_rate)
                if side == "sell"
                else ZERO
            )
            exp_cash_delta = (
                -exp_notional - exp_fee
                if side == "buy"
                else exp_notional - exp_fee - exp_tax
            )
            if (
                fl["raw_price"] != bar.open
                or fl["fill_price"] != exp_price
                or fl["notional"] != exp_notional
                or fl["commission"] != exp_fee
                or fl["slippage_cost"] != exp_slip
                or fl["sell_tax"] != exp_tax
                or fl["cash_change"] != exp_cash_delta
            ):
                raise ValueError(f"{d}: fill accounting mismatch: {fl}")
            cash += exp_cash_delta
            shares += direction * qty
            if cash < ZERO or shares < 0:
                raise ValueError(f"{d}: negative balance: cash={cash}, shares={shares}")

        close_div = ZERO
        for ex_d, act in by_pay.get((d, False), ()):
            amt = pending.pop((ex_d, act.action_id), ZERO)
            if amt > ZERO:
                close_div += amt
                div_rec -= amt
                cash += amt

        risk_mv = Decimal(shares) * bar.close
        exp_nav = cash + (div_rec if config.accrue_dividends else ZERO) + risk_mv

        checks = {
            "split_ratio": sp.split_ratio if sp is not None else 1,
            "shares": shares,
            "cash": cash,
            "cash_interest": interest,
            "dividend_entitlement": ent,
            "dividend_before_open": open_div,
            "dividend_at_close": close_div,
            "dividend_receivable": div_rec,
            "risk_market_value": risk_mv,
            "nav": exp_nav,
        }
        for k, exp_v in checks.items():
            if row[k] != exp_v:
                raise ValueError(
                    f"{d}: ledger reconciliation mismatch on {k}: got={row[k]} vs exp={exp_v}"
                )

    if fills_by_date:
        raise ValueError(
            f"unmatched fills outside daily ledger: {sorted(fills_by_date)}"
        )


def _run_window_profile(
    *,
    window_id: str,
    profile_id: str,
    starting_cash: Decimal,
    all_bars: list[BarRec],
    bars_by_date: dict[str, BarRec],
    sim_start_idx: int,
    sim_end_idx: int,
    signals_by_strat: dict[str, list[dict | None]],
    div_actions: list[DivAction],
    splits: list[SplitAction],
) -> tuple[dict, list[dict]]:
    kind_map = {
        "B1": "b1_reinv",
        "B1_NO_REINV": "b1_no_reinv",
        "MODEL_V0": "model_v0",
    }
    res: dict[tuple[str, str], dict] = {}
    scenarios = ("base", "double", "extra_delay", "tax_only")

    for sc_name in scenarios:
        sc = SCENARIOS[sc_name]
        for strat in OOS_STRATEGIES:
            eff_delay = 1 if strat in ("B1", "B1_NO_REINV") else sc["delay"]
            cfg = LedgerConfig(
                profile_id=profile_id,
                starting_cash=starting_cash,
                lot_size=1000,
                fee_mode="tw_statutory",
                fee_mult=sc["fee_mult"],
                slippage=BASE_SLIPPAGE,
                slip_mult=sc["slip_mult"],
                sell_tax_rate=SELL_TAX_RATE,
                delay=eff_delay,
                accrue_dividends=True,
                cash_interest_annual=ZERO,
            )
            daily, fills = simulate_r08_ledger(
                all_bars=all_bars,
                sim_start_idx=sim_start_idx,
                sim_end_idx=sim_end_idx,
                anchor_signals=signals_by_strat[strat],
                div_actions=div_actions,
                splits=splits,
                config=cfg,
                strategy_kind=kind_map.get(strat, "vol_target"),
            )
            reconcile_r08_ledger(
                daily=daily,
                fills=fills,
                bars_by_date=bars_by_date,
                div_actions=div_actions,
                splits=splits,
                config=cfg,
            )
            res[(sc_name, strat)] = {"config": cfg, "daily": daily, "fills": fills}

    summary_rows: list[dict] = []
    b1_base_rets = daily_returns_from_ledger(
        res[("base", "B1")]["daily"], starting_cash
    )
    b1_base_sharpe = compute_sharpe_ddof1(b1_base_rets)

    for sc_name in scenarios:
        ref_b1_key = ("base", "B1") if sc_name == "extra_delay" else (sc_name, "B1")
        r_b1 = daily_returns_from_ledger(res[ref_b1_key]["daily"], starting_cash)
        b1_ref_sum = compute_portfolio_summary(
            daily=res[ref_b1_key]["daily"],
            fills=res[ref_b1_key]["fills"],
            starting_cash=starting_cash,
            r_b1=r_b1,
        )
        for strat in OOS_STRATEGIES:
            rec = res[(sc_name, strat)]
            s = compute_portfolio_summary(
                daily=rec["daily"],
                fills=rec["fills"],
                starting_cash=starting_cash,
                r_b1=r_b1,
            )
            rec["summary"] = s
            d_sh_ref = s["sharpe"] - b1_ref_sum["sharpe"]
            d_sh_base = s["sharpe"] - b1_base_sharpe
            if strat == "B1" and sc_name != "extra_delay":
                cbb20 = cbb40 = cbb60 = {
                    "ci95_low": 0.0,
                    "ci95_high": 0.0,
                    "lw_p_value": 1.0,
                    "lw_t_stat": 0.0,
                }
            else:
                cbb20 = unstratified_cbb_and_ledoit_wolf(
                    s["returns"], r_b1, block_len=20, family_size=1
                )
                cbb40 = unstratified_cbb_and_ledoit_wolf(
                    s["returns"], r_b1, block_len=40, family_size=1
                )
                cbb60 = unstratified_cbb_and_ledoit_wolf(
                    s["returns"], r_b1, block_len=60, family_size=1
                )
            total_cost = (
                s["commission_total"] + s["slippage_total"] + s["sell_tax_total"]
            )
            summary_rows.append(
                {
                    "window_id": window_id,
                    "profile_id": profile_id,
                    "scenario": sc_name,
                    "strategy": strat,
                    "first_date": rec["daily"][0]["date"],
                    "last_date": rec["daily"][-1]["date"],
                    "sessions": s["sessions"],
                    "starting_cash": round(s["starting_cash"], 2),
                    "final_nav": round(s["final_nav"], 2),
                    "net_return": round(s["net_return"], 6),
                    "cagr": round(s["cagr"], 6),
                    "ann_vol": round(s["ann_vol"], 6),
                    "sharpe": round(s["sharpe"], 6),
                    "delta_sharpe_vs_b1_ref": round(d_sh_ref, 6),
                    "delta_sharpe_vs_b1_base": round(d_sh_base, 6),
                    "ci95_b40_low": round(cbb40["ci95_low"], 6),
                    "ci95_b40_high": round(cbb40["ci95_high"], 6),
                    "lw_p_b20": round(cbb20["lw_p_value"], 6),
                    "lw_p_b40": round(cbb40["lw_p_value"], 6),
                    "lw_p_b60": round(cbb60["lw_p_value"], 6),
                    "max_drawdown": round(s["max_drawdown"], 6),
                    "b1_ref_max_drawdown": round(b1_ref_sum["max_drawdown"], 6),
                    "maxdd_relief_vs_b1_ref": round(
                        b1_ref_sum["max_drawdown"] - s["max_drawdown"], 6
                    ),
                    "b4_static_cagr": round(s["b4_static_cagr"], 6),
                    "b4_static_sharpe": round(s["b4_static_sharpe"], 6),
                    "b4_static_max_drawdown": round(s["b4_static_max_drawdown"], 6),
                    "vol_matched_alpha": round(s["vol_matched_alpha"], 6),
                    "exp_matched_alpha": round(s["exp_matched_alpha"], 6),
                    "mean_exposure": round(s["mean_exposure"], 6),
                    "fills": s["fills"],
                    "ann_oneway_turnover": round(s["ann_oneway_turnover"], 6),
                    "commission_total": round(s["commission_total"], 2),
                    "slippage_total": round(s["slippage_total"], 2),
                    "sell_tax_total": round(s["sell_tax_total"], 2),
                    "total_cost": round(total_cost, 2),
                    "dividend_paid_total": round(s["dividend_paid_total"], 2),
                    "dividend_receivable_end": round(s["dividend_receivable_end"], 2),
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )
    return res, summary_rows


# ---------------------------------------------------------------------------
# End-to-End Orchestration
# ---------------------------------------------------------------------------


def run(output_dir: Path, *, archive_dir: Path = R08_OOS_ARCHIVE) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    panel = load_cre_plus_oos(archive_dir)

    raw_bars = panel["raw_bars"]
    raw_actions = panel["raw_actions"]
    adj_bars = panel["adj_bars"]
    adj_actions = panel["adj_actions"]
    vintage_by_id = panel["vintage_by_id"]
    splits = panel["splits"]

    bundle = fit_frozen_2024_models(
        adj_bars=adj_bars,
        adj_actions=adj_actions,
        vintage_by_id=vintage_by_id,
        cre_long_bars=panel["cre_long_bars"],
        cre_actions=panel["cre_actions"],
        cre_vintage=panel["cre_vintage"],
    )

    rv20_clean = compute_exdiv_clean_rv20(adj_bars, adj_actions)
    model_v0_sig = compute_model_v0_signals(adj_bars)
    signals_by_strat = build_daily_oos_weight_signals(
        adj_bars=adj_bars,
        features=bundle["features"],
        v_models=bundle["v_models"],
        sigma_target=bundle["sigma_target"],
        rv20_clean=rv20_clean,
        model_v0_sig=model_v0_sig,
    )

    dates = [r["date"] for r in raw_bars]
    all_bar_recs = [
        BarRec(
            date=r["date"],
            open=Decimal(str(r["open"])),
            high=Decimal(str(r["high"])),
            low=Decimal(str(r["low"])),
            close=Decimal(str(r["close"])),
            open_available=True,
        )
        for r in raw_bars
    ]
    bars_by_date = {b.date: b for b in all_bar_recs}
    div_actions = [
        DivAction(
            action_id=a["action_id"],
            ex_date=a["effective_ex_date"],
            payment_date=a["payment_date"],
            cash_per_share=Decimal(str(a["gross_cash"])),
            before_open=False,
        )
        for a in raw_actions
    ]

    # Window definitions (WIN-A)
    idx_2025_start = next(i for i, d in enumerate(dates) if d >= "2025-01-02")
    idx_2025_end = max(i for i, d in enumerate(dates) if d <= "2025-12-31") + 1
    idx_2026_start = next(i for i, d in enumerate(dates) if d >= "2026-01-02")
    idx_2026_end = len(dates)

    windows = (
        ("OOS_2026", "2026-01-02", dates[-1], idx_2026_start, idx_2026_end),
        ("OOS_2025", "2025-01-02", "2025-12-31", idx_2025_start, idx_2025_end),
        ("OOS_2025_2026", "2025-01-02", dates[-1], idx_2025_start, idx_2026_end),
    )

    # Track V & Track R evaluations across all 3 windows
    track_v_summary: list[dict] = []
    track_v_preds: list[dict] = []
    track_r_summary: list[dict] = []
    track_r_details: dict[str, dict] = {}
    for w_id, w_start, w_end, _, _ in windows:
        vs, vp = evaluate_track_v_window(
            window_id=w_id,
            win_start=w_start,
            win_end=w_end,
            bundle=bundle,
            adj_bars=adj_bars,
        )
        rs, rd = evaluate_track_r_window(
            window_id=w_id,
            win_start=w_start,
            win_end=w_end,
            bundle=bundle,
            adj_bars=adj_bars,
        )
        track_v_summary.extend(vs)
        track_v_preds.extend(vp)
        track_r_summary.extend(rs)
        track_r_details[w_id] = rd

    # Portfolio simulations across 3 windows x 2 capital profiles (CAP-A) x 4 scenarios x 7 strategies
    strategy_summary_rows: list[dict] = []
    daily_export: list[dict] = []
    fills_export: list[dict] = []

    profiles = (
        ("TW_BOARDLOT_5M", Decimal(5000000)),
        ("TW_BOARDLOT_1M", Decimal(1000000)),
    )

    for w_id, _, _, s_idx, e_idx in windows:
        for prof_id, start_cash in profiles:
            res, s_rows = _run_window_profile(
                window_id=w_id,
                profile_id=prof_id,
                starting_cash=start_cash,
                all_bars=all_bar_recs,
                bars_by_date=bars_by_date,
                sim_start_idx=s_idx,
                sim_end_idx=e_idx,
                signals_by_strat=signals_by_strat,
                div_actions=div_actions,
                splits=splits,
            )
            strategy_summary_rows.extend(s_rows)
            for sc_name in ("base", "double", "extra_delay", "tax_only"):
                for strat in OOS_STRATEGIES:
                    rec = res[(sc_name, strat)]
                    for row in rec["daily"]:
                        daily_export.append(
                            {
                                "window_id": w_id,
                                "profile_id": prof_id,
                                "scenario": sc_name,
                                "strategy": strat,
                                "date": row["date"],
                                "split_ratio": row["split_ratio"],
                                "open_price": str(row["open_price"]),
                                "close_price": str(row["close_price"]),
                                "shares": row["shares"],
                                "cash": f"{row['cash']:.2f}",
                                "dividend_entitlement": f"{row['dividend_entitlement']:.2f}",
                                "dividend_paid": f"{row['dividend_paid']:.2f}",
                                "dividend_receivable": f"{row['dividend_receivable']:.2f}",
                                "risk_market_value": f"{row['risk_market_value']:.2f}",
                                "nav": f"{row['nav']:.2f}",
                                "actual_weight": round(row["actual_weight"], 6),
                                "open_target_weight": (
                                    round(row["open_target_weight"], 6)
                                    if row["open_target_weight"] is not None
                                    else ""
                                ),
                                "trade_reason": row["trade_reason"] or "",
                                "signal_anchor_date": row["signal_anchor_date"] or "",
                                "evidence_tier": EVIDENCE_TIER,
                                "strict_pit_certified": False,
                            }
                        )
                    for fl in rec["fills"]:
                        fills_export.append(
                            {
                                "window_id": w_id,
                                "profile_id": prof_id,
                                "scenario": sc_name,
                                "strategy": strat,
                                "date": fl["date"],
                                "side": fl["side"],
                                "quantity": fl["quantity"],
                                "desired_units": fl["desired_units"],
                                "executed_units": fl["executed_units"],
                                "raw_price": str(fl["raw_price"]),
                                "fill_price": str(fl["fill_price"]),
                                "notional": f"{fl['notional']:.2f}",
                                "commission": f"{fl['commission']:.2f}",
                                "slippage_cost": f"{fl['slippage_cost']:.2f}",
                                "sell_tax": f"{fl['sell_tax']:.2f}",
                                "cash_change": f"{fl['cash_change']:.2f}",
                                "target_weight": round(fl["target_weight"], 6),
                                "reason": fl["reason"],
                                "signal_anchor_date": fl["signal_anchor_date"] or "",
                                "delay_opens": fl["delay_opens"],
                                "evidence_tier": EVIDENCE_TIER,
                                "strict_pit_certified": False,
                            }
                        )

    _write_csv(output_dir, "r08-oos-strategy-summary.csv", strategy_summary_rows)
    _write_csv(output_dir, "r08-oos-track-v.csv", track_v_summary)
    _write_csv(output_dir, "r08-oos-track-r.csv", track_r_summary)
    _write_csv_gz_deterministic(
        output_dir, "r08-oos-track-v-predictions.csv.gz", track_v_preds
    )
    _write_csv_gz_deterministic(output_dir, "r08-oos-daily-ledger.csv.gz", daily_export)
    _write_csv_gz_deterministic(output_dir, "r08-oos-fills.csv.gz", fills_export)

    oos_2026_base_5m = [
        r
        for r in strategy_summary_rows
        if r["window_id"] == "OOS_2026"
        and r["profile_id"] == "TW_BOARDLOT_5M"
        and r["scenario"] == "base"
    ]
    oos_2026_base_1m = [
        r
        for r in strategy_summary_rows
        if r["window_id"] == "OOS_2026"
        and r["profile_id"] == "TW_BOARDLOT_1M"
        and r["scenario"] == "base"
    ]

    summary_payload = {
        "r08_oos_id": "R08-OOS-Frozen2024-Diagnostic-v1",
        "adr_reference": "decisions/ADR-044.md",
        "owner_decisions": {
            "Q1": "OOS-A (one-shot 2024-12-31 frozen OOS diagnostic; E09 holdout untouched)",
            "Q2": "MOD-A (free endogenous suite: VMX, QLIKE_HAR_CC, RV20, MODEL_V0, Track R Softmax)",
            "Q3": "WIN-A (primary OOS_2026 + OOS_2025 split-spanning + OOS_2025_2026 combined)",
            "Q4": "CAP-A (TW_BOARDLOT_5M primary + TW_BOARDLOT_1M post-split retail control)",
        },
        "evidence_tier": EVIDENCE_TIER,
        "strict_pit_certified": False,
        "new_strict_pit_observations": 0,
        "e09_holdout_untouched": True,
        "model_v0_upgraded": False,
        "frozen_dataset_admission_matrix_sha256": panel["matrix_sha"],
        "frozen_dataset_admission_matrix_unchanged": True,
        "archive_references_relative": {
            "core": {
                "relative_id": RELATIVE_ARCHIVE_IDS["core"],
                "sha256sums_sha256": sha256_file(CORE_DIR / "SHA256SUMS"),
            },
            "r03a": {
                "relative_id": RELATIVE_ARCHIVE_IDS["r03a"],
                "sha256sums_sha256": sha256_file(PRIOR_R03A / "SHA256SUMS"),
            },
            "r04a": {
                "relative_id": RELATIVE_ARCHIVE_IDS["r04a"],
                "sha256sums_sha256": sha256_file(PRIOR_R04A / "SHA256SUMS"),
            },
            "r08_oos": {
                "relative_id": RELATIVE_ARCHIVE_IDS["r08_oos"],
                "sha256sums_sha256": sha256_file(archive_dir / "SHA256SUMS"),
            },
        },
        "data_coverage": {
            "cre_train_start": CRE_LONG_START,
            "model_freeze_cutoff": MODEL_FREEZE_CUTOFF,
            "oos_first_date": panel["oos_first_date"],
            "oos_last_date": panel["oos_last_date"],
            "n_train_track_v": len(bundle["v_train_idxs"]),
            "n_train_track_r": len(bundle["r_train_idxs"]),
            "splits": [
                {
                    "split_id": sp.split_id,
                    "effective_split_date": sp.effective_split_date,
                    "split_ratio": sp.split_ratio,
                }
                for sp in splits
            ],
        },
        "frozen_2024_parameters": {
            "vb0_mean": round(bundle["vb0_mean"], 10),
            "sigma_target_ann": round(bundle["sigma_target"], 6),
            "track_v": bundle["v_serialized"],
            "track_r": bundle["r_serialized"],
        },
        "oos_2026_headline_tw_boardlot_5m_base": oos_2026_base_5m,
        "oos_2026_headline_tw_boardlot_1m_base": oos_2026_base_1m,
        "track_v_summary": track_v_summary,
        "track_r_summary": track_r_summary,
        "track_r_details": track_r_details,
    }
    _write_json(output_dir, "r08-oos-summary.json", summary_payload)
    return summary_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run offline R08-OOS 2024-12-31 frozen model evaluation on 2025-2026."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(".output/r08-oos-replay-a"),
        help="Output directory inside .output/",
    )
    parser.add_argument(
        "--archive-dir",
        type=Path,
        default=R08_OOS_ARCHIVE,
        help="Sealed R08-OOS archive directory",
    )
    args = parser.parse_args(argv)
    summary = run(args.output, archive_dir=args.archive_dir)
    print(
        json.dumps(
            {
                "r08_oos_id": summary["r08_oos_id"],
                "oos_window": (
                    f"{summary['data_coverage']['oos_first_date']}.."
                    f"{summary['data_coverage']['oos_last_date']}"
                ),
                "sigma_target_ann": summary["frozen_2024_parameters"][
                    "sigma_target_ann"
                ],
                "oos_2026_5m_base": [
                    {
                        "strategy": r["strategy"],
                        "cagr": r["cagr"],
                        "sharpe": r["sharpe"],
                        "delta_sharpe": r["delta_sharpe_vs_b1_ref"],
                        "maxdd": r["max_drawdown"],
                        "fills": r["fills"],
                    }
                    for r in summary["oos_2026_headline_tw_boardlot_5m_base"]
                ],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
