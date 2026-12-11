"""R07B (ADR-043): Pragmatic volatility-managed exposure scaling economic verification.

100% offline (`UV_OFFLINE=1`), zero network imports, zero new external downloads.
Reuses sealed CRE 0050 data, frozen R04/R07A/R06-B risk engines, and verified R06-B
external archive (`../owner/research-archives/r06b-v1.0/`).
"""

import argparse
import csv
import gzip
import io
import json
import math
import random
import statistics
import sys
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal
from pathlib import Path

from scripts.r04_cre import (
    CORE_DIR,
    CORE_START,
    CRE_LONG_START,
    EVIDENCE_TIER,
    PRIOR_R03A,
    PRIOR_R04A,
    evaluate_subset,
    load_local_panels,
    sha256_file,
    verify_frozen_admission_matrix,
    verify_sha256sums,
)
from scripts.r04_pit import local_at
from scripts.r04_stage_b import (
    PLANS,
    _quantile,
    compute_targets,
    predict_linear,
)
from scripts.r05_downside import _write_csv
from scripts.r06_incremental import fit_nnls_scaled_r06, verify_taiex_panel
from scripts.r06b_external import (
    R06B_ARCHIVE,
    TRACK_V_MODELS,
    compute_r06b_features,
    verify_r06b_panels,
)
from scripts.r07_endogenous import (
    PRED_FLOOR,
    WARMUP_V,
    _build_fold_masks_with_cutoff,
    compute_sample_weights,
    fit_qlike_glm,
    predict_qlike_glm,
    select_alpha_track_v,
)

ZERO = Decimal(0)
SELL_TAX_RATE = Decimal("0.001")
TW_FEE_RATE = Decimal("0.001425")
TW_MIN_FEE = Decimal(20)
BASE_SLIPPAGE = Decimal("0.001")

ANNUAL_SESSIONS = 252
BOOTSTRAP_SEED = 20261209
BOOTSTRAP_DRAWS = 5000
FAMILY_SIZE = 4
BLOCK_MAIN = 60
BLOCK_SENSITIVITIES = (20, 40, 80)

PRIMARY_DELTA_W = 0.10
PRIMARY_SHARPE_THRESHOLD = 0.05
PRIMARY_MAXDD_RELIEF_THRESHOLD = 0.03
MIN_ACTIVE_YEARS = 3
ACTIVE_POSITIVE_FRACTION = 0.75
INACTIVE_SHARPE_TOL = 0.01
CATASTROPHIC_VOL_ALPHA_FLOOR = -0.03
PREDICTION_PARITY_TOL = 1e-12

PRIMARY_COMPARISONS = (
    ("R7B-V1", "VT_VMX", "VMX", "free_endogenous"),
    ("R7B-V2", "VT_QLIKE_CC", "QLIKE_HAR_CC", "free_endogenous"),
    ("R7B-V3", "VT_QLIKE_CC_IV", "QLIKE_HAR_CC+IV", "txo_sealed_reuse"),
    ("R7B-V4", "VT_VMX_IV", "VMX+IV_SQ", "txo_sealed_reuse"),
)

ALL_STRATEGIES = (
    "B1",
    "B1_NO_REINV",
    "VT_VMX",
    "VT_QLIKE_CC",
    "VT_QLIKE_CC_IV",
    "VT_VMX_IV",
    "VT_RV20",
    "VT_RV20_CLEAN",
    "MODEL_V0",
)

SCENARIOS = {
    "tax_only": {"fee_mult": 0, "slip_mult": 0, "delay": 1},
    "base": {"fee_mult": 1, "slip_mult": 1, "delay": 1},
    "double": {"fee_mult": 2, "slip_mult": 2, "delay": 1},
    "extra_delay": {"fee_mult": 1, "slip_mult": 1, "delay": 2},
}

DEFAULT_R06B_FREEZE_PREDS = Path(
    ".output/r06b-freeze/r06b-artifacts/r06b-track-v-predictions.csv.gz"
)
RELATIVE_ARCHIVE_IDS = {
    "core": "../owner/data/0050-m3b-v1",
    "r03a": "../owner/benchmark/r03a-v1.0",
    "r04a": "../owner/benchmark/r04-stage-a-v1.0",
    "r06b": "../owner/research-archives/r06b-v1.0",
}


@dataclass(frozen=True)
class LedgerConfig:
    profile_id: str
    starting_cash: Decimal
    lot_size: int
    fee_mode: str  # "tw_statutory" | "m4b_flat20"
    fee_mult: int  # 0 | 1 | 2
    slippage: Decimal
    slip_mult: int  # 0 | 1 | 2
    sell_tax_rate: Decimal
    delay: int  # 1 | 2
    accrue_dividends: bool = True
    cash_interest_annual: Decimal = ZERO


@dataclass(frozen=True)
class BarRec:
    date: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    open_available: bool = True


@dataclass(frozen=True)
class DivAction:
    action_id: str
    ex_date: str
    payment_date: str
    cash_per_share: Decimal
    before_open: bool = False


# ---------------------------------------------------------------------------
# Deterministic Gzip Writer (mtime=0, compresslevel=2)
# ---------------------------------------------------------------------------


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


def _write_json(output: Path, filename: str, payload: dict) -> None:
    (output / filename).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Exact Taiwan Retail Fee, Tax & Binary-Search Whole-Unit Sizing (Decimal)
# ---------------------------------------------------------------------------


def compute_fee(notional: Decimal, fee_mode: str, fee_mult: int) -> Decimal:
    """Exact Decimal brokerage commission (M1).

    fee_mult == 0 (`tax_only`) explicitly bypasses the 20 TWD floor -> 0.
    """
    if fee_mult == 0 or notional <= ZERO:
        return ZERO
    if fee_mode == "m4b_flat20":
        return TW_MIN_FEE * Decimal(fee_mult)
    if fee_mode == "tw_statutory":
        pct_fee = (notional * TW_FEE_RATE).to_integral_value(rounding=ROUND_FLOOR)
        base = max(TW_MIN_FEE, pct_fee)
        return base * Decimal(fee_mult)
    raise ValueError(f"unsupported fee_mode: {fee_mode}")


def compute_sell_tax(notional: Decimal, sell_tax_rate: Decimal) -> Decimal:
    """Exact Decimal Taiwan ETF sell transaction tax (0.1%, matches m4b_ledger.py)."""
    if notional <= ZERO:
        return ZERO
    return notional * sell_tax_rate


def buy_total_cost(
    units: int,
    lot_size: int,
    fill_price: Decimal,
    fee_mode: str,
    fee_mult: int,
) -> Decimal:
    if units <= 0:
        return ZERO
    notional = Decimal(units * lot_size) * fill_price
    return notional + compute_fee(notional, fee_mode, fee_mult)


def max_affordable_buy_units(
    cash: Decimal,
    desired_units: int,
    lot_size: int,
    fill_price: Decimal,
    fee_mode: str,
    fee_mult: int,
) -> int:
    """Exact binary search for largest u <= desired_units with cost(u) <= cash."""
    if desired_units <= 0 or cash <= ZERO or fill_price <= ZERO:
        return 0
    if buy_total_cost(1, lot_size, fill_price, fee_mode, fee_mult) > cash:
        return 0
    if buy_total_cost(desired_units, lot_size, fill_price, fee_mode, fee_mult) <= cash:
        return desired_units
    lo, hi = 1, desired_units
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if buy_total_cost(mid, lot_size, fill_price, fee_mode, fee_mult) <= cash:
            lo = mid
        else:
            hi = mid - 1
    return lo


def min_one_unit_buy_cash(close_price: Decimal, config: LedgerConfig) -> Decimal:
    est_fill = close_price * (Decimal(1) + config.slippage * Decimal(config.slip_mult))
    return buy_total_cost(
        1, config.lot_size, est_fill, config.fee_mode, config.fee_mult
    )


# ---------------------------------------------------------------------------
# Anchor-Indexed Causal Fold Assignment (C2) & Daily Model Predictions
# ---------------------------------------------------------------------------


def resolve_causal_fold(anchor_date: str, fold_models: list[dict]) -> dict | None:
    """Anchor-indexed fold causality invariant (C2): max k with train_cutoff(k) <= DC1(t)."""
    anchor_dc1 = local_at(anchor_date, "18:00")
    chosen = None
    for fm in fold_models:
        if fm["train_cutoff_ts"] <= anchor_dc1:
            chosen = fm
    if chosen is not None and chosen["train_cutoff_ts"] > anchor_dc1:
        raise ValueError(
            f"causal fold violation on {anchor_date}: {chosen['train_cutoff_ts']} > {anchor_dc1}"
        )
    return chosen


def fit_fold_risk_models(
    bars: list[dict],
    actions: list[dict],
    vintage_by_id: dict,
    features: list[dict | None],
    plan_id: str,
) -> tuple[list[dict], list[dict | None]]:
    """Fit exact frozen Track V models per fold (identical to scripts/r06b_external.py)."""
    cfg = PLANS[plan_id]
    dates = [r["date"] for r in bars]
    base_targets = compute_targets(bars, actions, vintage_by_id, 20)
    targets_v = [t if idx >= WARMUP_V else None for idx, t in enumerate(base_targets)]
    v_fold_masks = _build_fold_masks_with_cutoff(
        bars, targets_v, cfg["train_start"], cfg["folds"], "economic"
    )

    fold_models = []
    for (
        fold_idx,
        val_begin,
        val_end,
        cutoff_idx,
        train_idxs,
        val_idxs,
    ) in v_fold_masks:
        cutoff_date = dates[cutoff_idx]
        train_cutoff_ts = local_at(cutoff_date, "18:00")
        tr_y = [targets_v[i]["economic_risk"] for i in train_idxs]
        vb0_mean = max(sum(tr_y) / len(tr_y), PRED_FLOOR)
        sigma_target = math.sqrt(ANNUAL_SESSIONS * vb0_mean)
        med_train_vol = statistics.median(
            math.sqrt(ANNUAL_SESSIONS * max(y, PRED_FLOOR)) for y in tr_y
        )

        fitted = {"VB0": {"kind": "mean", "value": vb0_mean}}
        for m, spec in TRACK_V_MODELS.items():
            if m == "VB0":
                continue
            kind = spec["kind"]
            keys = spec["keys"]
            if kind == "nnls":
                tr_x = [[1.0, *(features[i][k] for k in keys)] for i in train_idxs]
                coef = fit_nnls_scaled_r06(tr_x, tr_y)
                fitted[m] = {"kind": "nnls", "keys": keys, "coef": coef}
            else:
                tr_w, _ = compute_sample_weights(train_idxs, cutoff_idx, None)
                alpha, used_fb, fb_reason = select_alpha_track_v(
                    train_idxs,
                    features,
                    targets_v,
                    keys,
                    dates,
                    cfg["train_start"],
                    "economic",
                    "economic_risk",
                    None,
                )
                tr_x = [[features[i][k] for k in keys] for i in train_idxs]
                model = fit_qlike_glm(tr_x, tr_y, tr_w, alpha)
                fitted[m] = {
                    "kind": "qlike_glm",
                    "keys": keys,
                    "model": model,
                    "alpha": alpha,
                    "used_fallback": used_fb,
                    "fallback_reason": fb_reason,
                }

        fold_models.append(
            {
                "fold": fold_idx,
                "val_begin": val_begin,
                "val_end": val_end,
                "cutoff_idx": cutoff_idx,
                "cutoff_date": cutoff_date,
                "train_cutoff_ts": train_cutoff_ts,
                "n_train": len(train_idxs),
                "val_idxs_h20": val_idxs,
                "vb0_mean": vb0_mean,
                "sigma_target": sigma_target,
                "median_train_vol": med_train_vol,
                "models": fitted,
            }
        )
    return fold_models, targets_v


def predict_single_day_risk(
    model_id: str, feat: dict, fold_model: dict, rv20_clean_val: float | None = None
) -> float:
    """Predict daily variance at anchor day `t` using strictly causal `fold_model`."""
    if model_id == "RV20":
        return max(float(feat["RV20"]), PRED_FLOOR)
    if model_id == "RV20_CLEAN":
        if rv20_clean_val is None:
            raise ValueError("missing rv20_clean_val")
        return max(float(rv20_clean_val), PRED_FLOOR)
    mrec = fold_model["models"][model_id]
    kind = mrec["kind"]
    if kind == "mean":
        return mrec["value"]
    keys = mrec["keys"]
    if kind == "nnls":
        x_row = [[1.0, *(feat[k] for k in keys)]]
        return predict_linear(x_row, mrec["coef"], floor=PRED_FLOOR)[0]
    x_row = [[feat[k] for k in keys]]
    return predict_qlike_glm(mrec["model"], x_row)[0]


def verify_prediction_parity_vs_r06b_freeze(
    bars: list[dict],
    features: list[dict | None],
    fold_models: list[dict],
    r06b_preds_path: Path,
) -> dict:
    """Fail-closed parity verification of all 1,332 x 5 overlapping predictions (<= 1e-12)."""
    if not r06b_preds_path.is_file():
        raise FileNotFoundError(f"missing frozen R06-B predictions: {r06b_preds_path}")
    dates = [r["date"] for r in bars]
    date_to_idx = {d: i for i, d in enumerate(dates)}
    fm_by_fold = {fm["fold"]: fm for fm in fold_models}

    checked = 0
    max_diff = 0.0
    with gzip.open(r06b_preds_path, "rt", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["plan_id"] != "CRE_LONG_6F" or row["domain"] != "economic":
                continue
            m_id = row["model_id"]
            if m_id not in TRACK_V_MODELS:
                continue
            fold_k = int(row["fold"])
            anchor_d = row["anchor_date"]
            idx = date_to_idx[anchor_d]
            fm = fm_by_fold[fold_k]
            pred = predict_single_day_risk(m_id, features[idx], fm)
            ref = float(row["prediction"])
            diff = abs(pred - ref)
            max_diff = max(max_diff, diff)
            if diff > PREDICTION_PARITY_TOL:
                raise ValueError(
                    f"prediction parity failure {m_id} fold={fold_k} {anchor_d}: "
                    f"pred={pred} vs ref={ref} (diff={diff})"
                )
            checked += 1

    expected_rows = 1332 * len(TRACK_V_MODELS)
    if checked != expected_rows:
        raise ValueError(
            f"unexpected parity row count: checked={checked} != expected={expected_rows}"
        )
    return {"rows_checked": checked, "max_abs_diff": max_diff, "passed": True}


def compute_exdiv_clean_rv20(
    bars: list[dict], actions: list[dict]
) -> list[float | None]:
    """Diagnostic-only 20d realized variance with ex-dividend cash added back to daily returns."""
    cash_by_date: dict[str, float] = {}
    for act in actions:
        ex_d = act["effective_ex_date"]
        cash_by_date[ex_d] = cash_by_date.get(ex_d, 0.0) + float(act["gross_cash"])
    closes = [float(r["close"]) for r in bars]
    dates = [r["date"] for r in bars]
    n = len(bars)
    sq = [0.0]
    for i in range(1, n):
        c_div = cash_by_date.get(dates[i], 0.0)
        r_e = (closes[i] + c_div) / closes[i - 1] - 1.0
        sq.append(r_e * r_e)
    out: list[float | None] = [None] * n
    for i in range(WARMUP_V, n):
        out[i] = sum(sq[i - 19 : i + 1]) / 20.0
    return out


def compute_model_v0_signals(bars: list[dict]) -> list[float | None]:
    """Exact M4B `Model-v0` 5-day +/-2% fixed rule: BULL (>= +2%) -> 1.0, else 0.0."""
    closes = [Decimal(str(r["close"])) for r in bars]
    thresh = Decimal("0.02")
    out: list[float | None] = [None] * len(bars)
    for i in range(5, len(bars)):
        disp = closes[i] / closes[i - 5] - Decimal(1)
        out[i] = 1.0 if disp >= thresh else 0.0
    return out


def build_daily_weight_signals(
    *,
    bars: list[dict],
    features: list[dict | None],
    fold_models: list[dict],
    rv20_clean: list[float | None],
    model_v0_sig: list[float | None],
    target_mult: float = 1.0,
    use_median_target: bool = False,
    scaling_power: float = 1.0,
) -> dict[str, list[dict | None]]:
    """Build strictly causal anchor-day target weight signals for every bar index."""
    n = len(bars)
    dates = [r["date"] for r in bars]
    out: dict[str, list[dict | None]] = {s: [None] * n for s in ALL_STRATEGIES}

    model_map = {
        "VT_VMX": "VMX",
        "VT_QLIKE_CC": "QLIKE_HAR_CC",
        "VT_QLIKE_CC_IV": "QLIKE_HAR_CC+IV",
        "VT_VMX_IV": "VMX+IV_SQ",
        "VT_RV20": "RV20",
        "VT_RV20_CLEAN": "RV20_CLEAN",
    }

    for i in range(n):
        d = dates[i]
        fm = resolve_causal_fold(d, fold_models)
        # B1 / B1_NO_REINV always desire 1.0 once simulation starts (handled by ledger)
        out["B1"][i] = {
            "anchor_date": d,
            "fold": fm["fold"] if fm else None,
            "w_raw": 1.0,
        }
        out["B1_NO_REINV"][i] = {
            "anchor_date": d,
            "fold": fm["fold"] if fm else None,
            "w_raw": 1.0,
        }
        if model_v0_sig[i] is not None:
            out["MODEL_V0"][i] = {
                "anchor_date": d,
                "fold": fm["fold"] if fm else None,
                "w_raw": model_v0_sig[i],
            }
        if fm is None or features[i] is None:
            continue
        base_sigma = fm["median_train_vol"] if use_median_target else fm["sigma_target"]
        sigma_tgt = base_sigma * target_mult
        for strat, m_id in model_map.items():
            v_hat = predict_single_day_risk(m_id, features[i], fm, rv20_clean[i])
            sigma_hat = math.sqrt(ANNUAL_SESSIONS * max(v_hat, PRED_FLOOR))
            ratio = (sigma_tgt / sigma_hat) ** scaling_power
            w_raw = min(1.0, max(0.0, ratio))
            out[strat][i] = {
                "anchor_date": d,
                "fold": fm["fold"],
                "train_cutoff_date": fm["cutoff_date"],
                "sigma_target": sigma_tgt,
                "sigma_hat": sigma_hat,
                "w_raw": w_raw,
            }
    return out


# ---------------------------------------------------------------------------
# Whole-Unit Decimal Ledger (C1, C2, C3, M1, M2) & Independent Reconciler
# ---------------------------------------------------------------------------


def _map_dividends_to_sessions(
    sim_sessions: list[str], div_actions: list[DivAction]
) -> tuple[
    dict[str, list[DivAction]], dict[tuple[str, bool], list[tuple[str, DivAction]]]
]:
    """Map ex_date and effective_pay_session (>= payment_date) strictly within sim_sessions."""
    sim_set = set(sim_sessions)
    by_ex: dict[str, list[DivAction]] = {}
    by_pay: dict[tuple[str, bool], list[tuple[str, DivAction]]] = {}
    for act in div_actions:
        if act.ex_date not in sim_set:
            continue
        by_ex.setdefault(act.ex_date, []).append(act)
        eff_pay = None
        for s in sim_sessions:
            if s >= act.payment_date:
                eff_pay = s
                break
        if eff_pay is not None:
            by_pay.setdefault((eff_pay, act.before_open), []).append((act.ex_date, act))
    return by_ex, by_pay


def simulate_r07b_ledger(
    *,
    all_bars: list[BarRec],
    sim_start_idx: int,
    sim_end_idx: int,
    anchor_signals: list[dict | None],
    div_actions: list[DivAction],
    config: LedgerConfig,
    strategy_kind: str,  # "b1_reinv" | "b1_no_reinv" | "vol_target" | "model_v0" | "passive_budget"
    delta_w: float = PRIMARY_DELTA_W,
    buy_budget: Decimal | None = None,
) -> tuple[list[dict], list[dict]]:
    """Execute whole-unit target-weight open ledger with exact Decimal accounting."""
    if sim_start_idx < 1 or sim_end_idx <= sim_start_idx:
        raise ValueError("invalid simulation index bounds")

    sim_sessions = [all_bars[i].date for i in range(sim_start_idx, sim_end_idx)]
    by_ex, by_pay = _map_dividends_to_sessions(sim_sessions, div_actions)

    # Precompute eligible-open indices across all_bars for exact delay-open FIFO lookup
    eligible_prefix_idxs: list[int] = []
    idx_to_elig_pos: dict[int, int] = {}
    for idx, b in enumerate(all_bars):
        if b.open_available:
            idx_to_elig_pos[idx] = len(eligible_prefix_idxs)
            eligible_prefix_idxs.append(idx)

    cash = config.starting_cash
    shares = 0
    mark: Decimal | None = None
    div_receivable = ZERO
    # Track pending entitlement per (ex_date, action_id) so exact amount pays on effective_pay_session
    pending_payouts: dict[tuple[str, str], Decimal] = {}
    div_cash_since_buy = ZERO
    initial_entry_done = False
    budget_attempted = False

    # Daily cash interest factor (r_f = 0 in primary; r_f / 252 in sensitivity)
    daily_rf = config.cash_interest_annual / Decimal(ANNUAL_SESSIONS)

    daily_rows: list[dict] = []
    fills: list[dict] = []

    for bar_idx in range(sim_start_idx, sim_end_idx):
        bar = all_bars[bar_idx]
        s_date = bar.date

        # 0. Cash interest earned overnight on prior closing cash (0 in primary)
        cash_interest = cash * daily_rf if daily_rf > ZERO else ZERO
        cash += cash_interest

        # 1. Pre-open dividend entitlement accrual (entitled based on shares held entering open)
        entitlement = ZERO
        for act in by_ex.get(s_date, ()):
            amt = Decimal(shares) * act.cash_per_share
            if amt > ZERO:
                entitlement += amt
                div_receivable += amt
                pending_payouts[(act.ex_date, act.action_id)] = (
                    pending_payouts.get((act.ex_date, act.action_id), ZERO) + amt
                )

        # 2. Pre-open dividend payout (accrual strictly happens BEFORE payout if ex_date == pay_date)
        div_before_open = ZERO
        for ex_d, act in by_pay.get((s_date, True), ()):
            amt = pending_payouts.pop((ex_d, act.action_id), ZERO)
            if amt > ZERO:
                div_before_open += amt
                div_receivable -= amt
                cash += amt
                div_cash_since_buy += amt

        # 3. Determine strictly causal delayed signal via delay-open FIFO pipeline (C2, C3)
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

            # Prior-close portfolio state (strictly known at DC1(s-1) < open(s)).
            # Subtract today's ex-date entitlement because prior_close is cum-dividend!
            prior_close = all_bars[bar_idx - 1].close
            prior_div_rec_cum = div_receivable - entitlement
            prior_nav_econ = (
                cash
                + (prior_div_rec_cum if config.accrue_dividends else ZERO)
                + Decimal(shares) * prior_close
            )
            prior_w_actual = (
                float(Decimal(shares) * prior_close / prior_nav_econ)
                if prior_nav_econ > ZERO
                else 0.0
            )
            prior_w_max_ach = (
                float((Decimal(shares) * prior_close + cash) / prior_nav_econ)
                if prior_nav_econ > ZERO
                else 0.0
            )
            min_buy = min_one_unit_buy_cash(prior_close, config)

            if strategy_kind == "passive_budget":
                if not budget_attempted:
                    open_target_w = 1.0
                    trade_reason = "passive_budget_entry"
                    budget_attempted = True
            elif strategy_kind == "b1_no_reinv":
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
                    else:
                        if shares > 0:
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
                        # Symmetric dividend reinvestment in calm full-investment state (M2)
                        if (
                            w_raw >= 1.0 - 1e-12
                            and div_cash_since_buy > ZERO
                            and cash >= min_buy
                            and prior_w_actual >= 1.0 - delta_w
                        ):
                            open_target_w = 1.0
                            trade_reason = "dividend_reinvest"
                        elif w_raw < prior_w_actual:
                            # Sell check against full NAV (C3)
                            if (
                                prior_w_actual - w_raw
                            ) >= delta_w and shares >= config.lot_size:
                                open_target_w = w_raw
                                trade_reason = "vol_scale"
                        elif w_raw > prior_w_actual:
                            # Spendable-cash-aware buy check (C3: prevents 0-share spin-loop)
                            w_eff = min(w_raw, prior_w_max_ach)
                            if (w_eff - prior_w_actual) >= delta_w and cash >= min_buy:
                                open_target_w = w_raw
                                trade_reason = "vol_scale"
            else:
                raise ValueError(f"unsupported strategy_kind: {strategy_kind}")

        # 4. Execute whole-unit fill at open(s)
        fill_rec = None
        if open_target_w is not None and bar.open_available:
            open_nav = (
                cash
                + (div_receivable if config.accrue_dividends else ZERO)
                + Decimal(shares) * bar.open
            )
            w_dec = Decimal(str(open_target_w))
            if buy_budget is not None and trade_reason == "passive_budget_entry":
                spendable_cash = min(cash, buy_budget)
                desired_units = int(
                    spendable_cash // (Decimal(config.lot_size) * bar.open)
                )
                target_shares = desired_units * config.lot_size
            else:
                spendable_cash = cash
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
                    spendable_cash,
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


def reconcile_r07b_ledger(
    *,
    daily: list[dict],
    fills: list[dict],
    bars_by_date: dict[str, BarRec],
    div_actions: list[DivAction],
    config: LedgerConfig,
    buy_budget: Decimal | None = None,
) -> None:
    """Independent zero-tolerance Decimal reconciler for R07B ledgers (M1, m4)."""
    sim_sessions = [r["date"] for r in daily]
    by_ex, by_pay = _map_dividends_to_sessions(sim_sessions, div_actions)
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
            exp_tax = (
                compute_sell_tax(exp_notional, config.sell_tax_rate)
                if side == "sell"
                else ZERO
            )
            exp_slip = Decimal(qty) * abs(exp_price - bar.open)
            exp_delta = -Decimal(direction) * exp_notional - exp_fee - exp_tax

            if (
                fl["raw_price"],
                fl["fill_price"],
                fl["notional"],
                fl["commission"],
                fl["slippage_cost"],
                fl["sell_tax"],
                fl["cash_change"],
            ) != (
                bar.open,
                exp_price,
                exp_notional,
                exp_fee,
                exp_slip,
                exp_tax,
                exp_delta,
            ):
                raise ValueError(f"{d}: fill cost breakdown reconciliation mismatch")

            if side == "buy":
                spendable = (
                    min(cash, buy_budget)
                    if (
                        buy_budget is not None
                        and fl["reason"] == "passive_budget_entry"
                    )
                    else cash
                )
                u_exec = qty // config.lot_size
                u_des = fl["desired_units"]
                if (
                    buy_total_cost(
                        u_exec,
                        config.lot_size,
                        exp_price,
                        config.fee_mode,
                        config.fee_mult,
                    )
                    > spendable
                ):
                    raise ValueError(f"{d}: buy exceeds spendable cash")
                if u_exec < u_des and (
                    buy_total_cost(
                        u_exec + 1,
                        config.lot_size,
                        exp_price,
                        config.fee_mode,
                        config.fee_mult,
                    )
                    <= spendable
                ):
                    raise ValueError(
                        f"{d}: buy did not maximize affordable whole units"
                    )

            cash += exp_delta
            shares += direction * qty
            if cash < ZERO or shares < 0:
                raise ValueError(f"{d}: negative cash or shares after fill")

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
            "shares": shares,
            "cash": cash,
            "cash_interest": interest,
            "dividend_entitlement": ent,
            "dividend_before_open": open_div,
            "dividend_at_close": close_div,
            "dividend_paid": open_div + close_div,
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


# ---------------------------------------------------------------------------
# Portfolio Metrics (§5.1) & Unstratified CBB + Exact Ledoit-Wolf (2008) (C5)
# ---------------------------------------------------------------------------


def daily_returns_from_ledger(daily: list[dict], starting_cash: Decimal) -> list[float]:
    prev = float(starting_cash)
    rets = []
    for row in daily:
        cur = float(row["nav"])
        if prev <= 0.0 or cur < 0.0:
            raise ValueError("invalid NAV in return series")
        rets.append(cur / prev - 1.0)
        prev = cur
    return rets


def compute_sharpe_ddof1(rets: list[float]) -> float:
    n = len(rets)
    if n < 2:
        return 0.0
    mu = sum(rets) / n
    var = sum((r - mu) ** 2 for r in rets) / (n - 1)
    sd = math.sqrt(max(var, 0.0))
    if sd <= 1e-15:
        return 0.0
    return math.sqrt(ANNUAL_SESSIONS) * mu / sd


def compute_vol_matched_alpha(r_cand: list[float], r_b1: list[float]) -> float:
    """252 * (mean(r_cand) - (sd_cand / sd_b1) * mean(r_b1)) using ddof=1."""
    n = len(r_cand)
    if n < 2:
        return 0.0
    mu_c = sum(r_cand) / n
    mu_b = sum(r_b1) / n
    sd_c = math.sqrt(max(sum((r - mu_c) ** 2 for r in r_cand) / (n - 1), 0.0))
    sd_b = math.sqrt(max(sum((r - mu_b) ** 2 for r in r_b1) / (n - 1), 0.0))
    if sd_b <= 1e-15:
        return 0.0
    return ANNUAL_SESSIONS * (mu_c - (sd_c / sd_b) * mu_b)


def compute_drawdown_stats(
    navs: list[float], starting_cash: float
) -> tuple[float, float]:
    """Exact MaxDD and Ulcer Index with initial peak = starting_cash (§5.1)."""
    peak = starting_cash
    max_dd = 0.0
    dd_sq_sum = 0.0
    for val in navs:
        peak = max(peak, val)
        dd = 1.0 - (val / peak) if peak > 0.0 else 0.0
        max_dd = max(max_dd, dd)
        dd_sq_sum += dd * dd
    ulcer = math.sqrt(dd_sq_sum / len(navs)) if navs else 0.0
    return max_dd, ulcer


def compute_b4_static_matched(
    r_b1: list[float], w_bar: float, starting_cash: float
) -> dict:
    """Zero-cost daily-rebalanced static passive portfolio at exact mean exposure w_bar."""
    nav = starting_cash
    navs = []
    rets = []
    for rb in r_b1:
        rs = w_bar * rb
        nav = nav * (1.0 + rs)
        navs.append(nav)
        rets.append(rs)
    n = len(rets)
    cagr = (nav / starting_cash) ** (ANNUAL_SESSIONS / n) - 1.0 if n > 0 else 0.0
    max_dd, ulcer = compute_drawdown_stats(navs, starting_cash)
    sharpe = compute_sharpe_ddof1(rets)
    calmar = cagr / max_dd if max_dd > 1e-12 else None
    return {
        "w_bar": w_bar,
        "final_nav": nav,
        "cagr": cagr,
        "max_drawdown": max_dd,
        "ulcer_index": ulcer,
        "sharpe": sharpe,
        "calmar": calmar,
        "returns": rets,
    }


def compute_portfolio_summary(
    *,
    daily: list[dict],
    fills: list[dict],
    starting_cash: Decimal,
    r_b1: list[float],
) -> dict:
    n = len(daily)
    start_f = float(starting_cash)
    navs = [float(r["nav"]) for r in daily]
    rets = daily_returns_from_ledger(daily, starting_cash)
    mu = sum(rets) / n
    sd = math.sqrt(max(sum((r - mu) ** 2 for r in rets) / (n - 1), 0.0))
    ann_vol = math.sqrt(ANNUAL_SESSIONS) * sd
    sharpe = compute_sharpe_ddof1(rets)
    cagr = (navs[-1] / start_f) ** (ANNUAL_SESSIONS / n) - 1.0
    net_ret = navs[-1] / start_f - 1.0
    max_dd, ulcer = compute_drawdown_stats(navs, start_f)
    calmar = cagr / max_dd if max_dd > 1e-12 else None
    mean_exp = sum(r["actual_weight"] for r in daily) / n
    avg_nav = sum(navs) / n
    gross_traded = sum(float(fl["notional"]) for fl in fills)
    raw_twoway_turn = gross_traded / avg_nav if avg_nav > 0 else 0.0
    ann_oneway_turn = 0.5 * raw_twoway_turn * (ANNUAL_SESSIONS / n)
    vol_scale_fills = sum(
        1
        for fl in fills
        if fl["reason"] == "vol_scale" and fl["target_weight"] < 1.0 - 1e-12
    )

    b4_static = compute_b4_static_matched(r_b1, mean_exp, start_f)
    vol_matched_alpha = compute_vol_matched_alpha(rets, r_b1)
    exp_matched_alpha = cagr - b4_static["cagr"]

    return {
        "sessions": n,
        "starting_cash": start_f,
        "final_nav": navs[-1],
        "net_return": net_ret,
        "cagr": cagr,
        "ann_vol": ann_vol,
        "sharpe": sharpe,
        "max_drawdown": max_dd,
        "ulcer_index": ulcer,
        "calmar": calmar,
        "mean_exposure": mean_exp,
        "fills": len(fills),
        "vol_scale_down_fills": vol_scale_fills,
        "ann_oneway_turnover": ann_oneway_turn,
        "raw_twoway_turnover": raw_twoway_turn,
        "commission_total": float(sum((fl["commission"] for fl in fills), ZERO)),
        "slippage_total": float(sum((fl["slippage_cost"] for fl in fills), ZERO)),
        "sell_tax_total": float(sum((fl["sell_tax"] for fl in fills), ZERO)),
        "dividend_paid_total": float(sum((r["dividend_paid"] for r in daily), ZERO)),
        "dividend_receivable_end": float(daily[-1]["dividend_receivable"]),
        "b4_static_cagr": b4_static["cagr"],
        "b4_static_max_drawdown": b4_static["max_drawdown"],
        "b4_static_calmar": b4_static["calmar"],
        "b4_static_sharpe": b4_static["sharpe"],
        "vol_matched_alpha": vol_matched_alpha,
        "exp_matched_alpha": exp_matched_alpha,
        "returns": rets,
    }


def _lw_gradient_and_delta(
    mu_c: float, mu_b: float, gam_c: float, gam_b: float
) -> tuple[float, tuple[float, float, float, float]] | None:
    """Exact Ledoit-Wolf (2008) 4-moment Sharpe difference and delta-method gradient."""
    var_c = gam_c - mu_c * mu_c
    var_b = gam_b - mu_b * mu_b
    if var_c <= 1e-18 or var_b <= 1e-18:
        return None
    scale = math.sqrt(ANNUAL_SESSIONS)
    sd_c = math.sqrt(var_c)
    sd_b = math.sqrt(var_b)
    delta = scale * (mu_c / sd_c - mu_b / sd_b)
    inv_c3 = 1.0 / (var_c * sd_c)
    inv_b3 = 1.0 / (var_b * sd_b)
    grad = (
        scale * gam_c * inv_c3,
        -scale * gam_b * inv_b3,
        -0.5 * scale * mu_c * inv_c3,
        0.5 * scale * mu_b * inv_b3,
    )
    return delta, grad


def ledoit_wolf_hac_se(
    r_c: list[float], r_b: list[float], bandwidth: int
) -> tuple[float, float]:
    """Original-sample Delta Sharpe (population moment scale) & Bartlett HAC SE (Ledoit-Wolf 2008)."""
    n = len(r_c)
    mu_c = sum(r_c) / n
    mu_b = sum(r_b) / n
    gam_c = sum(x * x for x in r_c) / n
    gam_b = sum(x * x for x in r_b) / n
    res = _lw_gradient_and_delta(mu_c, mu_b, gam_c, gam_b)
    if res is None:
        return 0.0, 0.0
    delta, grad = res
    y0 = [x - mu_c for x in r_c]
    y1 = [x - mu_b for x in r_b]
    y2 = [x * x - gam_c for x in r_c]
    y3 = [x * x - gam_b for x in r_b]

    # Scalar projection z_t = grad^T y_t (exact equivalence to grad^T Psi grad)
    z = [
        grad[0] * y0[t] + grad[1] * y1[t] + grad[2] * y2[t] + grad[3] * y3[t]
        for t in range(n)
    ]
    # Bartlett HAC variance of z_t (guaranteed >= 0)
    g0 = sum(v * v for v in z) / n
    hac = g0
    bw = min(bandwidth, n - 1)
    for lag in range(1, bw + 1):
        w_lag = 1.0 - lag / (bw + 1.0)
        cov_lag = sum(z[t] * z[t - lag] for t in range(lag, n)) / n
        hac += 2.0 * w_lag * cov_lag
    se = math.sqrt(max(hac, 0.0) / n)
    return delta, se


def unstratified_cbb_and_ledoit_wolf(
    r_cand: list[float],
    r_b1: list[float],
    *,
    block_len: int = BLOCK_MAIN,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
    family_size: int = FAMILY_SIZE,
) -> dict:
    """Unstratified circular block bootstrap + exact Ledoit-Wolf (2008) studentized test (C5)."""
    n = len(r_cand)
    if n != len(r_b1) or n < 10:
        raise ValueError("invalid return pair lengths for bootstrap")

    pt_ddof1 = compute_sharpe_ddof1(r_cand) - compute_sharpe_ddof1(r_b1)
    pt_lw, se_hat = ledoit_wolf_hac_se(r_cand, r_b1, block_len)

    # Identical or zero-variance series guard
    if se_hat <= 1e-15:
        return {
            "point_delta_sharpe": pt_ddof1,
            "ci95_low": 0.0,
            "ci95_high": 0.0,
            "bonf_low": 0.0,
            "bonf_high": 0.0,
            "lw_se": 0.0,
            "lw_t_stat": 0.0,
            "lw_p_value": 1.0,
            "lw_studentized_bonf_low": 0.0,
            "lw_studentized_bonf_high": 0.0,
            "valid_draws": draws,
            "valid_lw_draws": draws,
        }

    # Prefix sums on doubled circular series for O(K) per bootstrap replicate
    rc2 = r_cand + r_cand
    rb2 = r_b1 + r_b1
    p_c = [0.0] * (2 * n + 1)
    p_b = [0.0] * (2 * n + 1)
    p_c2 = [0.0] * (2 * n + 1)
    p_b2 = [0.0] * (2 * n + 1)
    for i in range(2 * n):
        vc, vb = rc2[i], rb2[i]
        p_c[i + 1] = p_c[i] + vc
        p_b[i + 1] = p_b[i] + vb
        p_c2[i + 1] = p_c2[i] + vc * vc
        p_b2[i + 1] = p_b2[i] + vb * vb

    widths = [min(block_len, n - off) for off in range(0, n, block_len)]
    k_blocks = len(widths)
    ddof_factor = math.sqrt((n - 1.0) / n)  # converts pop-std Sharpe to ddof=1 Sharpe
    obs_t_abs = abs(pt_lw) / se_hat

    rng = random.Random(seed)
    boot_deltas: list[float] = []
    lw_t_abs_list: list[float] = []
    lw_t_signed_list: list[float] = []
    lw_exceed = 0

    for _ in range(draws):
        starts = [rng.randrange(n) for _ in range(k_blocks)]
        sum_c = 0.0
        sum_b = 0.0
        sum_c2 = 0.0
        sum_b2 = 0.0
        blk_stats = []
        for st, w in zip(starts, widths, strict=True):
            en = st + w
            bc = p_c[en] - p_c[st]
            bb = p_b[en] - p_b[st]
            bc2 = p_c2[en] - p_c2[st]
            bb2 = p_b2[en] - p_b2[st]
            sum_c += bc
            sum_b += bb
            sum_c2 += bc2
            sum_b2 += bb2
            blk_stats.append((w, bc, bb, bc2, bb2))

        mu_c = sum_c / n
        mu_b = sum_b / n
        gam_c = sum_c2 / n
        gam_b = sum_b2 / n
        res = _lw_gradient_and_delta(mu_c, mu_b, gam_c, gam_b)
        if res is None:
            continue
        delta_pop, grad = res
        delta_ddof1 = delta_pop * ddof_factor
        boot_deltas.append(delta_ddof1)

        # Exact Ledoit-Wolf (2008) Eq. 14 block-level SE* via scalar block projections:
        # S_j = grad^T * sum_{i in B_j}(v_i* - v_bar*)
        g0, g1, g2, g3 = grad
        ss_block = 0.0
        for w, bc, bb, bc2, bb2 in blk_stats:
            sj = (
                g0 * (bc - w * mu_c)
                + g1 * (bb - w * mu_b)
                + g2 * (bc2 - w * gam_c)
                + g3 * (bb2 - w * gam_b)
            )
            ss_block += sj * sj
        se_star = math.sqrt(max(ss_block, 0.0)) / n
        if se_star > 1e-15:
            t_signed = (delta_pop - pt_lw) / se_star
            t_abs = abs(t_signed)
            lw_t_signed_list.append(t_signed)
            lw_t_abs_list.append(t_abs)
            if t_abs >= obs_t_abs:
                lw_exceed += 1

    if len(boot_deltas) < draws:
        raise ValueError(
            f"invalid bootstrap draws encountered: {len(boot_deltas)}/{draws}"
        )

    boot_deltas.sort()
    alpha_bonf = 0.05 / family_size
    q_bonf_lo = alpha_bonf / 2.0
    q_bonf_hi = 1.0 - q_bonf_lo

    lw_t_signed_list.sort()
    t_lo = _quantile(lw_t_signed_list, q_bonf_lo)
    t_hi = _quantile(lw_t_signed_list, q_bonf_hi)
    # Studentized symmetric/percentile-t interval (converted to ddof=1 scale)
    se_ddof1 = se_hat * ddof_factor
    stud_bonf_lo = pt_ddof1 - t_hi * se_ddof1
    stud_bonf_hi = pt_ddof1 - t_lo * se_ddof1
    p_lw = (1.0 + lw_exceed) / (len(lw_t_abs_list) + 1.0)

    return {
        "point_delta_sharpe": pt_ddof1,
        "ci95_low": _quantile(boot_deltas, 0.025),
        "ci95_high": _quantile(boot_deltas, 0.975),
        "bonf_low": _quantile(boot_deltas, q_bonf_lo),
        "bonf_high": _quantile(boot_deltas, q_bonf_hi),
        "lw_se": se_ddof1,
        "lw_t_stat": pt_lw / se_hat,
        "lw_p_value": p_lw,
        "lw_studentized_bonf_low": stud_bonf_lo,
        "lw_studentized_bonf_high": stud_bonf_hi,
        "valid_draws": len(boot_deltas),
        "valid_lw_draws": len(lw_t_abs_list),
    }


def fold_stratified_cbb_sharpe(
    year_pairs: list[tuple[list[float], list[float]]],
    *,
    block_len: int = BLOCK_MAIN,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
    family_size: int = FAMILY_SIZE,
) -> dict:
    """Supplementary-only fold-stratified circular block bootstrap diagnostic."""
    rng = random.Random(seed)
    prepped = []
    total_n = 0
    for rc, rb in year_pairs:
        m = len(rc)
        total_n += m
        rc2, rb2 = rc + rc, rb + rb
        pc, pb, pc2, pb2 = (
            [0.0] * (2 * m + 1),
            [0.0] * (2 * m + 1),
            [0.0] * (2 * m + 1),
            [0.0] * (2 * m + 1),
        )
        for i in range(2 * m):
            pc[i + 1] = pc[i] + rc2[i]
            pb[i + 1] = pb[i] + rb2[i]
            pc2[i + 1] = pc2[i] + rc2[i] * rc2[i]
            pb2[i + 1] = pb2[i] + rb2[i] * rb2[i]
        widths = [min(block_len, m - off) for off in range(0, m, block_len)]
        prepped.append((m, pc, pb, pc2, pb2, widths))

    ddof_factor = math.sqrt((total_n - 1.0) / total_n)
    scale = math.sqrt(ANNUAL_SESSIONS)
    samples = []
    for _ in range(draws):
        sc = sb = sc2 = sb2 = 0.0
        for m, pc, pb, pc2, pb2, widths in prepped:
            for w in widths:
                st = rng.randrange(m)
                en = st + w
                sc += pc[en] - pc[st]
                sb += pb[en] - pb[st]
                sc2 += pc2[en] - pc2[st]
                sb2 += pb2[en] - pb2[st]
        mc, mb = sc / total_n, sb / total_n
        vc, vb = sc2 / total_n - mc * mc, sb2 / total_n - mb * mb
        if vc > 1e-18 and vb > 1e-18:
            samples.append(
                scale * (mc / math.sqrt(vc) - mb / math.sqrt(vb)) * ddof_factor
            )
    samples.sort()
    q_lo = (0.05 / family_size) / 2.0
    return {
        "ci95_low": _quantile(samples, 0.025),
        "ci95_high": _quantile(samples, 0.975),
        "bonf_low": _quantile(samples, q_lo),
        "bonf_high": _quantile(samples, 1.0 - q_lo),
    }


def compute_annual_breakdown(
    *,
    cand_id: str,
    cand_daily: list[dict],
    cand_fills: list[dict],
    b1_daily: list[dict],
    starting_cash: Decimal,
    years: list[int],
) -> tuple[list[dict], dict]:
    """Per-year active-year stability, LOFO ΔSharpe, and bear-year disambiguation (C4)."""
    r_c_all = daily_returns_from_ledger(cand_daily, starting_cash)
    r_b_all = daily_returns_from_ledger(b1_daily, starting_cash)
    dates_all = [r["date"] for r in cand_daily]

    vol_down_fills_by_yr: dict[int, int] = {y: 0 for y in years}
    total_fills_by_yr: dict[int, int] = {y: 0 for y in years}
    for fl in cand_fills:
        yr = int(fl["date"][:4])
        if yr in total_fills_by_yr:
            total_fills_by_yr[yr] += 1
            if fl["reason"] == "vol_scale" and fl["target_weight"] < 1.0 - 1e-12:
                vol_down_fills_by_yr[yr] += 1

    annual_rows = []
    lofo_deltas = []
    active_deltas = []
    inactive_abs_deltas = []
    vol_alphas = []
    year_pairs = []

    for yr in years:
        idxs = [i for i, d in enumerate(dates_all) if int(d[:4]) == yr]
        rc_y = [r_c_all[i] for i in idxs]
        rb_y = [r_b_all[i] for i in idxs]
        year_pairs.append((rc_y, rb_y))
        sh_c = compute_sharpe_ddof1(rc_y)
        sh_b = compute_sharpe_ddof1(rb_y)
        d_sh = sh_c - sh_b
        v_alpha = compute_vol_matched_alpha(rc_y, rb_y)
        vol_alphas.append(v_alpha)

        # Compound within year from 1.0
        nav_c_y, nav_b_y = [], []
        vc, vb = 1.0, 1.0
        for rc, rb in zip(rc_y, rb_y, strict=True):
            vc *= 1.0 + rc
            vb *= 1.0 + rb
            nav_c_y.append(vc)
            nav_b_y.append(vb)
        n_y = len(rc_y)
        cagr_c = vc ** (ANNUAL_SESSIONS / n_y) - 1.0
        cagr_b = vb ** (ANNUAL_SESSIONS / n_y) - 1.0
        mdd_c, _ = compute_drawdown_stats(nav_c_y, 1.0)
        mdd_b, _ = compute_drawdown_stats(nav_b_y, 1.0)
        mean_exp_y = sum(cand_daily[i]["actual_weight"] for i in idxs) / n_y
        b4_y = compute_b4_static_matched(rb_y, mean_exp_y, 1.0)
        exp_alpha = cagr_c - b4_y["cagr"]

        is_active = vol_down_fills_by_yr[yr] >= 1
        if is_active:
            active_deltas.append(d_sh)
        else:
            inactive_abs_deltas.append(abs(d_sh))

        # Leave-one-year-out ΔSharpe
        lofo_c = [r_c_all[i] for i, d in enumerate(dates_all) if int(d[:4]) != yr]
        lofo_b = [r_b_all[i] for i, d in enumerate(dates_all) if int(d[:4]) != yr]
        lofo_d = compute_sharpe_ddof1(lofo_c) - compute_sharpe_ddof1(lofo_b)
        lofo_deltas.append(lofo_d)

        annual_rows.append(
            {
                "candidate_id": cand_id,
                "year": yr,
                "sessions": n_y,
                "is_active_year": is_active,
                "vol_scale_down_fills": vol_down_fills_by_yr[yr],
                "total_fills": total_fills_by_yr[yr],
                "mean_exposure": round(mean_exp_y, 6),
                "cand_sharpe": round(sh_c, 6),
                "b1_sharpe": round(sh_b, 6),
                "delta_sharpe": round(d_sh, 6),
                "vol_matched_alpha": round(v_alpha, 6),
                "exp_matched_alpha": round(exp_alpha, 6),
                "cand_cagr": round(cagr_c, 6),
                "b1_cagr": round(cagr_b, 6),
                "delta_cagr": round(cagr_c - cagr_b, 6),
                "cand_max_drawdown": round(mdd_c, 6),
                "b1_max_drawdown": round(mdd_b, 6),
                "b4_static_max_drawdown": round(b4_y["max_drawdown"], 6),
                "delta_max_drawdown": round(mdd_b - mdd_c, 6),
                "lofo_delta_sharpe": round(lofo_d, 6),
                "bear_year_sharpe_note": (
                    "negative_b1_return_israelsen_caution" if vb < 1.0 else ""
                ),
                "evidence_tier": EVIDENCE_TIER,
                "strict_pit_certified": False,
            }
        )

    n_active = len(active_deltas)
    active_pos = sum(v > 0.0 for v in active_deltas)
    req_active_pos = math.ceil(ACTIVE_POSITIVE_FRACTION * n_active) if n_active else 999
    max_inactive_abs = max(inactive_abs_deltas) if inactive_abs_deltas else 0.0
    summary = {
        "n_active_years": n_active,
        "active_positive_years": active_pos,
        "required_active_positive": req_active_pos,
        "min_lofo_delta_sharpe": min(lofo_deltas),
        "max_abs_inactive_delta_sharpe": max_inactive_abs,
        "min_vol_matched_alpha": min(vol_alphas),
        "year_pairs": year_pairs,
    }
    return annual_rows, summary


# ---------------------------------------------------------------------------
# Profile & Per-Fold Reset Runners
# ---------------------------------------------------------------------------


def _run_continuous_profile(
    *,
    profile_id: str,
    starting_cash: Decimal,
    lot_size: int,
    fee_mode: str,
    accrue_dividends: bool,
    cash_interest_annual: Decimal,
    all_bars: list[BarRec],
    bars_by_date: dict[str, BarRec],
    sim_start_idx: int,
    sim_end_idx: int,
    signals_by_strat: dict[str, list[dict | None]],
    div_actions: list[DivAction],
    delta_w: float = PRIMARY_DELTA_W,
    scenarios: tuple[str, ...] = ("tax_only", "base", "double", "extra_delay"),
    strategies: tuple[str, ...] = ALL_STRATEGIES,
) -> dict:
    """Run all strategies x scenarios for one continuous-ledger profile & reconcile every run."""
    results: dict[tuple[str, str], dict] = {}
    kind_map = {
        "B1": "b1_reinv",
        "B1_NO_REINV": "b1_no_reinv",
        "MODEL_V0": "model_v0",
    }

    for sc_name in scenarios:
        sc = SCENARIOS[sc_name]
        # First run B1 for this scenario (note: for extra_delay, B1 reference is B1(base) per M2!)
        for strat in strategies:
            eff_delay = 1 if strat in ("B1", "B1_NO_REINV") else sc["delay"]
            cfg = LedgerConfig(
                profile_id=profile_id,
                starting_cash=starting_cash,
                lot_size=lot_size,
                fee_mode=fee_mode,
                fee_mult=sc["fee_mult"],
                slippage=BASE_SLIPPAGE,
                slip_mult=sc["slip_mult"],
                sell_tax_rate=SELL_TAX_RATE,
                delay=eff_delay,
                accrue_dividends=accrue_dividends,
                cash_interest_annual=cash_interest_annual,
            )
            daily, fills = simulate_r07b_ledger(
                all_bars=all_bars,
                sim_start_idx=sim_start_idx,
                sim_end_idx=sim_end_idx,
                anchor_signals=signals_by_strat[strat],
                div_actions=div_actions,
                config=cfg,
                strategy_kind=kind_map.get(strat, "vol_target"),
                delta_w=delta_w,
            )
            reconcile_r07b_ledger(
                daily=daily,
                fills=fills,
                bars_by_date=bars_by_date,
                div_actions=div_actions,
                config=cfg,
            )
            results[(sc_name, strat)] = {
                "config": cfg,
                "daily": daily,
                "fills": fills,
            }

    # Compute summaries referencing symmetric B1 (and B1(base) for extra_delay per M2)
    b1_base_rets = daily_returns_from_ledger(
        results[("base", "B1")]["daily"], starting_cash
    )
    for sc_name in scenarios:
        ref_b1_key = ("base", "B1") if sc_name == "extra_delay" else (sc_name, "B1")
        r_b1 = daily_returns_from_ledger(results[ref_b1_key]["daily"], starting_cash)
        for strat in strategies:
            rec = results[(sc_name, strat)]
            rec["summary"] = compute_portfolio_summary(
                daily=rec["daily"],
                fills=rec["fills"],
                starting_cash=starting_cash,
                r_b1=r_b1,
            )
            rec["summary"]["delta_sharpe_vs_b1_ref"] = rec["summary"][
                "sharpe"
            ] - compute_sharpe_ddof1(r_b1)
            rec["summary"]["delta_sharpe_vs_b1_base"] = rec["summary"][
                "sharpe"
            ] - compute_sharpe_ddof1(b1_base_rets)
    return results


def _run_m4b_fold_reset_control(
    *,
    plan_id: str,
    years: list[int],
    all_bars: list[BarRec],
    bars_by_date: dict[str, BarRec],
    signals_by_strat: dict[str, list[dict | None]],
    div_actions: list[DivAction],
    accrue_dividends: bool,
) -> list[dict]:
    """M4B continuity control: 100,000 TWD, flat 20 TWD fee, 1-share, full-calendar 1-yr resets."""
    starting_cash = Decimal(100000)
    dates = [b.date for b in all_bars]
    strats = (
        "B1",
        "VT_VMX",
        "VT_QLIKE_CC",
        "VT_QLIKE_CC_IV",
        "VT_VMX_IV",
        "VT_RV20",
        "MODEL_V0",
    )
    kind_map = {"B1": "b1_reinv", "MODEL_V0": "model_v0"}
    rows = []

    for sc_name in ("base", "double", "extra_delay"):
        sc = SCENARIOS[sc_name]
        # Track prior OOS exposures & vol ratios for causal B4_EXP / B4_RISK on Folds >= 2
        oos_exps: dict[str, list[float]] = {s: [] for s in strats}
        oos_vols: dict[str, list[float]] = {s: [] for s in strats}
        fold_stats: dict[str, list[dict]] = {s: [] for s in strats}
        b4_exp_stats: dict[str, list[dict]] = {s: [] for s in strats if s != "B1"}
        b4_risk_stats: dict[str, list[dict]] = {s: [] for s in strats if s != "B1"}

        for yr_idx, yr in enumerate(years):
            idxs = [i for i, d in enumerate(dates) if int(d[:4]) == yr]
            s_start, s_end = idxs[0], idxs[-1] + 1
            # Run B1 first
            b1_cfg = LedgerConfig(
                profile_id=f"M4B_RESET_{plan_id}",
                starting_cash=starting_cash,
                lot_size=1,
                fee_mode="m4b_flat20",
                fee_mult=sc["fee_mult"] if sc_name != "extra_delay" else 1,
                slippage=BASE_SLIPPAGE,
                slip_mult=sc["slip_mult"] if sc_name != "extra_delay" else 1,
                sell_tax_rate=SELL_TAX_RATE,
                delay=1,
                accrue_dividends=accrue_dividends,
            )
            b1_daily, b1_fills = simulate_r07b_ledger(
                all_bars=all_bars,
                sim_start_idx=s_start,
                sim_end_idx=s_end,
                anchor_signals=signals_by_strat["B1"],
                div_actions=div_actions,
                config=b1_cfg,
                strategy_kind="b1_reinv",
            )
            reconcile_r07b_ledger(
                daily=b1_daily,
                fills=b1_fills,
                bars_by_date=bars_by_date,
                div_actions=div_actions,
                config=b1_cfg,
            )
            r_b1 = daily_returns_from_ledger(b1_daily, starting_cash)
            b1_sum = compute_portfolio_summary(
                daily=b1_daily, fills=b1_fills, starting_cash=starting_cash, r_b1=r_b1
            )
            fold_stats["B1"].append(b1_sum)
            oos_vols["B1"].append(b1_sum["ann_vol"])

            for strat in strats:
                if strat == "B1":
                    continue
                cfg = LedgerConfig(
                    profile_id=f"M4B_RESET_{plan_id}",
                    starting_cash=starting_cash,
                    lot_size=1,
                    fee_mode="m4b_flat20",
                    fee_mult=sc["fee_mult"],
                    slippage=BASE_SLIPPAGE,
                    slip_mult=sc["slip_mult"],
                    sell_tax_rate=SELL_TAX_RATE,
                    delay=sc["delay"],
                    accrue_dividends=accrue_dividends,
                )
                daily, fills = simulate_r07b_ledger(
                    all_bars=all_bars,
                    sim_start_idx=s_start,
                    sim_end_idx=s_end,
                    anchor_signals=signals_by_strat[strat],
                    div_actions=div_actions,
                    config=cfg,
                    strategy_kind=kind_map.get(strat, "vol_target"),
                    delta_w=PRIMARY_DELTA_W,
                )
                reconcile_r07b_ledger(
                    daily=daily,
                    fills=fills,
                    bars_by_date=bars_by_date,
                    div_actions=div_actions,
                    config=cfg,
                )
                st_sum = compute_portfolio_summary(
                    daily=daily, fills=fills, starting_cash=starting_cash, r_b1=r_b1
                )
                fold_stats[strat].append(st_sum)

                # Causal B4_EXP / B4_RISK budget:
                # Fold 1: fallback neutral 1.0 (or prior-year OOS for Fold >= 2)
                if yr_idx == 0:
                    w_exp_b = 1.0
                    w_risk_b = 1.0
                else:
                    w_exp_b = sum(oos_exps[strat]) / len(oos_exps[strat])
                    b1_v_avg = sum(oos_vols["B1"]) / len(oos_vols["B1"])
                    st_v_avg = sum(oos_vols[strat]) / len(oos_vols[strat])
                    w_risk_b = (
                        min(1.0, max(0.0, st_v_avg / b1_v_avg)) if b1_v_avg > 0 else 1.0
                    )

                for w_b, target_bucket in (
                    (w_exp_b, b4_exp_stats[strat]),
                    (w_risk_b, b4_risk_stats[strat]),
                ):
                    budget = starting_cash * Decimal(str(round(w_b, 8)))
                    p_daily, p_fills = simulate_r07b_ledger(
                        all_bars=all_bars,
                        sim_start_idx=s_start,
                        sim_end_idx=s_end,
                        anchor_signals=signals_by_strat["B1"],
                        div_actions=div_actions,
                        config=b1_cfg,
                        strategy_kind="passive_budget",
                        buy_budget=budget,
                    )
                    reconcile_r07b_ledger(
                        daily=p_daily,
                        fills=p_fills,
                        bars_by_date=bars_by_date,
                        div_actions=div_actions,
                        config=b1_cfg,
                        buy_budget=budget,
                    )
                    target_bucket.append(
                        compute_portfolio_summary(
                            daily=p_daily,
                            fills=p_fills,
                            starting_cash=starting_cash,
                            r_b1=r_b1,
                        )
                    )

                oos_exps[strat].append(st_sum["mean_exposure"])
                oos_vols[strat].append(st_sum["ann_vol"])

        # Aggregate across folds
        b1_mean_ret = sum(x["net_return"] for x in fold_stats["B1"]) / len(years)
        b1_mean_mdd = sum(x["max_drawdown"] for x in fold_stats["B1"]) / len(years)
        b1_mean_sh = sum(x["sharpe"] for x in fold_stats["B1"]) / len(years)
        for strat in strats:
            fls = fold_stats[strat]
            m_ret = sum(x["net_return"] for x in fls) / len(years)
            m_mdd = sum(x["max_drawdown"] for x in fls) / len(years)
            m_sh = sum(x["sharpe"] for x in fls) / len(years)
            m_exp = sum(x["mean_exposure"] for x in fls) / len(years)
            b4e_ret = (
                sum(x["net_return"] for x in b4_exp_stats[strat]) / len(years)
                if strat != "B1"
                else b1_mean_ret
            )
            b4r_ret = (
                sum(x["net_return"] for x in b4_risk_stats[strat]) / len(years)
                if strat != "B1"
                else b1_mean_ret
            )
            rows.append(
                {
                    "profile_id": (
                        f"M4B_RESET_{plan_id}"
                        if accrue_dividends
                        else f"M4B_RESET_{plan_id}_CASHBASIS"
                    ),
                    "scenario": sc_name,
                    "strategy": strat,
                    "sessions": sum(x["sessions"] for x in fls),
                    "mean_fold_net_return": round(m_ret, 6),
                    "mean_fold_delta_ret_vs_b1": round(m_ret - b1_mean_ret, 6),
                    "mean_fold_delta_ret_vs_b4_exp": round(m_ret - b4e_ret, 6),
                    "mean_fold_delta_ret_vs_b4_risk": round(m_ret - b4r_ret, 6),
                    "mean_fold_sharpe": round(m_sh, 6),
                    "mean_fold_delta_sharpe_vs_b1": round(m_sh - b1_mean_sh, 6),
                    "mean_fold_max_drawdown": round(m_mdd, 6),
                    "mean_fold_delta_mdd_vs_b1": round(b1_mean_mdd - m_mdd, 6),
                    "mean_exposure": round(m_exp, 6),
                    "total_fills": sum(x["fills"] for x in fls),
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )
    return rows


# ---------------------------------------------------------------------------
# Main Offline Pipeline
# ---------------------------------------------------------------------------


def run(output_dir: Path, archive_dir: Path = R06B_ARCHIVE) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Fail-closed governance & archive integrity gates
    matrix_sha = verify_frozen_admission_matrix()
    verify_sha256sums(CORE_DIR)
    verify_sha256sums(PRIOR_R03A)
    verify_sha256sums(PRIOR_R04A)
    verify_sha256sums(archive_dir)

    reconciled, _, core_bars, cre_long_bars, all_actions, vintage_by_id = (
        load_local_panels()
    )
    cre_long_actions = [
        a for a in all_actions if a["effective_ex_date"] >= CRE_LONG_START
    ]
    core_actions = [a for a in all_actions if a["effective_ex_date"] >= CORE_START]
    eval_long = evaluate_subset(
        "0050-cre-long-2015-2024",
        cre_long_bars,
        cre_long_actions,
        reconciled,
        vintage_by_id,
        min_allowed_date=CRE_LONG_START,
        expect_stitch=True,
    )
    eval_core = evaluate_subset(
        "0050-m3b-v1",
        core_bars,
        core_actions,
        reconciled,
        vintage_by_id,
        min_allowed_date=CORE_START,
        expect_stitch=False,
    )
    if not (
        eval_long["price_ok"]
        and eval_long["econ_ok"]
        and eval_core["price_ok"]
        and eval_core["econ_ok"]
    ):
        raise ValueError("CRE verification failed")

    taiex_by_date, _ = verify_taiex_panel(cre_long_bars, core_bars)
    ext_panel = verify_r06b_panels(
        cre_long_bars, taiex_by_date, archive_dir=archive_dir
    )
    features = compute_r06b_features(
        cre_long_bars,
        ext_panel["bfi_by_date"],
        ext_panel["deriv_by_date"],
        taiex_by_date,
    )

    # 2. Fit exact frozen Track V fold models & verify <= 1e-12 parity against R06-B freeze
    fold_models, _ = fit_fold_risk_models(
        cre_long_bars, cre_long_actions, vintage_by_id, features, "CRE_LONG_6F"
    )
    parity = verify_prediction_parity_vs_r06b_freeze(
        cre_long_bars, features, fold_models, DEFAULT_R06B_FREEZE_PREDS
    )

    # 3. Build causal BarRec, DivAction, and daily signals
    all_bars = [
        BarRec(
            date=r["date"],
            open=Decimal(str(r["open"])),
            high=Decimal(str(r["high"])),
            low=Decimal(str(r["low"])),
            close=Decimal(str(r["close"])),
            open_available=True,
        )
        for r in cre_long_bars
    ]
    bars_by_date = {b.date: b for b in all_bars}
    div_actions = [
        DivAction(
            action_id=a["action_id"],
            ex_date=a["effective_ex_date"],
            payment_date=a["payment_date"],
            cash_per_share=Decimal(str(a["gross_cash"])),
            before_open=False,
        )
        for a in cre_long_actions
    ]
    rv20_clean = compute_exdiv_clean_rv20(cre_long_bars, cre_long_actions)
    model_v0_sig = compute_model_v0_signals(cre_long_bars)
    primary_signals = build_daily_weight_signals(
        bars=cre_long_bars,
        features=features,
        fold_models=fold_models,
        rv20_clean=rv20_clean,
        model_v0_sig=model_v0_sig,
    )

    # Continuous 6-year span: 2019-01-02 .. 2024-12-31 (exact 1,458 sessions)
    sim_idxs = [
        i for i, b in enumerate(all_bars) if "2019-01-01" <= b.date <= "2024-12-31"
    ]
    sim_start_idx, sim_end_idx = sim_idxs[0], sim_idxs[-1] + 1
    if (sim_end_idx - sim_start_idx) != 1458:
        raise ValueError(
            f"expected 1458 sessions in 2019-2024, got {sim_end_idx - sim_start_idx}"
        )
    years_6 = [2019, 2020, 2021, 2022, 2023, 2024]

    # 4. Run PRIMARY profile: TW_BOARDLOT_5M (5,000,000 TWD x 1,000-share board lot, R7B-Q3A)
    primary_res = _run_continuous_profile(
        profile_id="TW_BOARDLOT_5M",
        starting_cash=Decimal(5000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        accrue_dividends=True,
        cash_interest_annual=ZERO,
        all_bars=all_bars,
        bars_by_date=bars_by_date,
        sim_start_idx=sim_start_idx,
        sim_end_idx=sim_end_idx,
        signals_by_strat=primary_signals,
        div_actions=div_actions,
    )

    # 5. Run Mandatory Continuity Controls:
    # (a) STYLIZED_1SHARE_1M (1,000,000 TWD x 1-share stylized open proxy)
    stylized_res = _run_continuous_profile(
        profile_id="STYLIZED_1SHARE_1M",
        starting_cash=Decimal(1000000),
        lot_size=1,
        fee_mode="tw_statutory",
        accrue_dividends=True,
        cash_interest_annual=ZERO,
        all_bars=all_bars,
        bars_by_date=bars_by_date,
        sim_start_idx=sim_start_idx,
        sim_end_idx=sim_end_idx,
        signals_by_strat=primary_signals,
        div_actions=div_actions,
    )
    # (b) TW_BOARDLOT_5M_CASHBASIS (dividend cash-basis sensitivity)
    cashbasis_res = _run_continuous_profile(
        profile_id="TW_BOARDLOT_5M_CASHBASIS",
        starting_cash=Decimal(5000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        accrue_dividends=False,
        cash_interest_annual=ZERO,
        all_bars=all_bars,
        bars_by_date=bars_by_date,
        sim_start_idx=sim_start_idx,
        sim_end_idx=sim_end_idx,
        signals_by_strat=primary_signals,
        div_actions=div_actions,
        scenarios=("base", "double"),
        strategies=("B1", "VT_VMX", "VT_QLIKE_CC", "VT_QLIKE_CC_IV", "VT_VMX_IV"),
    )
    # (c) TW_BOARDLOT_5M_RF1PCT (1% annual idle cash interest sensitivity)
    rf1pct_res = _run_continuous_profile(
        profile_id="TW_BOARDLOT_5M_RF1PCT",
        starting_cash=Decimal(5000000),
        lot_size=1000,
        fee_mode="tw_statutory",
        accrue_dividends=True,
        cash_interest_annual=Decimal("0.01"),
        all_bars=all_bars,
        bars_by_date=bars_by_date,
        sim_start_idx=sim_start_idx,
        sim_end_idx=sim_end_idx,
        signals_by_strat=primary_signals,
        div_actions=div_actions,
        scenarios=("base",),
        strategies=("B1", "VT_VMX", "VT_QLIKE_CC", "VT_QLIKE_CC_IV", "VT_VMX_IV"),
    )
    # (d) M4B 100k flat-20 fold-reset continuity controls (CRE_LONG_6F & LEGACY_CORE_4F)
    m4b_reset_6f = _run_m4b_fold_reset_control(
        plan_id="CRE_LONG_6F",
        years=years_6,
        all_bars=all_bars,
        bars_by_date=bars_by_date,
        signals_by_strat=primary_signals,
        div_actions=div_actions,
        accrue_dividends=True,
    )
    m4b_reset_4f = _run_m4b_fold_reset_control(
        plan_id="LEGACY_CORE_4F",
        years=[2021, 2022, 2023, 2024],
        all_bars=all_bars,
        bars_by_date=bars_by_date,
        signals_by_strat=primary_signals,
        div_actions=div_actions,
        accrue_dividends=True,
    )
    m4b_reset_4f_cb = _run_m4b_fold_reset_control(
        plan_id="LEGACY_CORE_4F",
        years=[2021, 2022, 2023, 2024],
        all_bars=all_bars,
        bars_by_date=bars_by_date,
        signals_by_strat=primary_signals,
        div_actions=div_actions,
        accrue_dividends=False,
    )

    # 6. Evaluate PRIMARY_CONFIRMATORY 4 comparisons (6-condition gate + unstratified CBB + LW)
    primary_comp_rows: list[dict] = []
    annual_rows_all: list[dict] = []
    b1_base_daily = primary_res[("base", "B1")]["daily"]
    b1_base_sum = primary_res[("base", "B1")]["summary"]
    b1_double_sum = primary_res[("double", "B1")]["summary"]
    r_b1_base = b1_base_sum["returns"]

    for cid, strat, engine_id, tier_group in PRIMARY_COMPARISONS:
        cand_base = primary_res[("base", strat)]
        cand_double = primary_res[("double", strat)]
        cand_delay = primary_res[("extra_delay", strat)]
        s_base = cand_base["summary"]
        s_double = cand_double["summary"]
        s_delay = cand_delay["summary"]

        # Primary unstratified CBB + Ledoit-Wolf (block=60 + sensitivities 20, 40, 80)
        boot60 = unstratified_cbb_and_ledoit_wolf(
            s_base["returns"], r_b1_base, block_len=60
        )
        boot20 = unstratified_cbb_and_ledoit_wolf(
            s_base["returns"], r_b1_base, block_len=20
        )
        boot40 = unstratified_cbb_and_ledoit_wolf(
            s_base["returns"], r_b1_base, block_len=40
        )
        boot80 = unstratified_cbb_and_ledoit_wolf(
            s_base["returns"], r_b1_base, block_len=80
        )

        # Annual breakdown & LOFO (C4)
        ann_rows, ann_sum = compute_annual_breakdown(
            cand_id=strat,
            cand_daily=cand_base["daily"],
            cand_fills=cand_base["fills"],
            b1_daily=b1_base_daily,
            starting_cash=Decimal(5000000),
            years=years_6,
        )
        annual_rows_all.extend(ann_rows)

        # Supplementary fold-stratified bootstrap diagnostic only
        strat_diag = fold_stratified_cbb_sharpe(ann_sum["year_pairs"], block_len=60)

        # Evaluate 6 joint conditions (R7B-Q4A)
        d_sh_base = s_base["delta_sharpe_vs_b1_ref"]
        d_sh_double = s_double["delta_sharpe_vs_b1_ref"]
        d_sh_double_vs_b1_base = s_double["delta_sharpe_vs_b1_base"]
        d_sh_delay = s_delay["delta_sharpe_vs_b1_ref"]  # vs B1(base)
        mdd_relief = b1_base_sum["max_drawdown"] - s_base["max_drawdown"]

        c1_point = d_sh_base >= PRIMARY_SHARPE_THRESHOLD
        c2_stat = (
            boot60["bonf_low"] > 0.0
            and boot40["bonf_low"] > 0.0
            and boot80["bonf_low"] > 0.0
            and boot60["lw_p_value"] < (0.05 / FAMILY_SIZE)
        )
        c3_stab = (
            ann_sum["n_active_years"] >= MIN_ACTIVE_YEARS
            and ann_sum["active_positive_years"] >= ann_sum["required_active_positive"]
            and ann_sum["min_lofo_delta_sharpe"] > 0.0
            and ann_sum["max_abs_inactive_delta_sharpe"] <= INACTIVE_SHARPE_TOL
            and ann_sum["min_vol_matched_alpha"] >= CATASTROPHIC_VOL_ALPHA_FLOOR
        )
        c4_mdd = (
            mdd_relief >= PRIMARY_MAXDD_RELIEF_THRESHOLD
            and s_base["max_drawdown"] <= s_base["b4_static_max_drawdown"]
        )
        c5_double = (
            d_sh_double > 0.0
            and s_double["max_drawdown"] < b1_double_sum["max_drawdown"]
        )
        c6_delay = d_sh_delay > 0.0
        formal_pass = (
            c1_point and c2_stat and c3_stab and c4_mdd and c5_double and c6_delay
        )

        # Stylized 1M cross-check diagnostic
        styl_base = stylized_res[("base", strat)]["summary"]
        primary_comp_rows.append(
            {
                "comparison_id": cid,
                "candidate_strategy": strat,
                "risk_engine": engine_id,
                "engine_group": tier_group,
                "profile_id": "TW_BOARDLOT_5M",
                "sessions": s_base["sessions"],
                "cand_sharpe_base": round(s_base["sharpe"], 6),
                "b1_sharpe_base": round(b1_base_sum["sharpe"], 6),
                "delta_sharpe_base": round(d_sh_base, 6),
                "ci95_low_b60": round(boot60["ci95_low"], 6),
                "ci95_high_b60": round(boot60["ci95_high"], 6),
                "bonf9875_low_b60": round(boot60["bonf_low"], 6),
                "bonf9875_high_b60": round(boot60["bonf_high"], 6),
                "bonf9875_low_b20": round(boot20["bonf_low"], 6),
                "bonf9875_low_b40": round(boot40["bonf_low"], 6),
                "bonf9875_low_b80": round(boot80["bonf_low"], 6),
                "lw_se_b60": round(boot60["lw_se"], 6),
                "lw_t_stat_b60": round(boot60["lw_t_stat"], 6),
                "lw_p_value_b60": round(boot60["lw_p_value"], 6),
                "lw_stud_bonf_low_b60": round(boot60["lw_studentized_bonf_low"], 6),
                "lw_stud_bonf_high_b60": round(boot60["lw_studentized_bonf_high"], 6),
                "supp_stratified_bonf_low_b60": round(strat_diag["bonf_low"], 6),
                "n_active_years": ann_sum["n_active_years"],
                "active_positive_years": ann_sum["active_positive_years"],
                "required_active_positive": ann_sum["required_active_positive"],
                "min_lofo_delta_sharpe": round(ann_sum["min_lofo_delta_sharpe"], 6),
                "max_abs_inactive_delta_sharpe": round(
                    ann_sum["max_abs_inactive_delta_sharpe"], 6
                ),
                "min_vol_matched_alpha": round(ann_sum["min_vol_matched_alpha"], 6),
                "cand_maxdd_base": round(s_base["max_drawdown"], 6),
                "b1_maxdd_base": round(b1_base_sum["max_drawdown"], 6),
                "b4_static_maxdd_base": round(s_base["b4_static_max_drawdown"], 6),
                "maxdd_relief_vs_b1": round(mdd_relief, 6),
                "cand_cagr_base": round(s_base["cagr"], 6),
                "b1_cagr_base": round(b1_base_sum["cagr"], 6),
                "b4_static_cagr_base": round(s_base["b4_static_cagr"], 6),
                "vol_matched_alpha_base": round(s_base["vol_matched_alpha"], 6),
                "exp_matched_alpha_base": round(s_base["exp_matched_alpha"], 6),
                "mean_exposure_base": round(s_base["mean_exposure"], 6),
                "fills_base": s_base["fills"],
                "ann_oneway_turnover_base": round(s_base["ann_oneway_turnover"], 6),
                "delta_sharpe_double": round(d_sh_double, 6),
                "delta_sharpe_double_vs_b1_base": round(d_sh_double_vs_b1_base, 6),
                "cand_maxdd_double": round(s_double["max_drawdown"], 6),
                "delta_sharpe_extra_delay": round(d_sh_delay, 6),
                "stylized_1m_delta_sharpe_base": round(
                    styl_base["delta_sharpe_vs_b1_ref"], 6
                ),
                "cond1_point": c1_point,
                "cond2_stat": c2_stat,
                "cond3_stability": c3_stab,
                "cond4_drawdown": c4_mdd,
                "cond5_double": c5_double,
                "cond6_delay": c6_delay,
                "formal_pass": formal_pass,
                "evidence_tier": EVIDENCE_TIER,
                "strict_pit_certified": False,
            }
        )

    # Also compute annual breakdown for reference baselines VT_RV20, VT_RV20_CLEAN, MODEL_V0
    for ref_strat in ("VT_RV20", "VT_RV20_CLEAN", "MODEL_V0"):
        ref_ann, _ = compute_annual_breakdown(
            cand_id=ref_strat,
            cand_daily=primary_res[("base", ref_strat)]["daily"],
            cand_fills=primary_res[("base", ref_strat)]["fills"],
            b1_daily=b1_base_daily,
            starting_cash=Decimal(5000000),
            years=years_6,
        )
        annual_rows_all.extend(ref_ann)

    # 7. Paired diagnostic comparisons: DIAG-IV-VS-FREE, DIAG-VS-RV20, DIAG-VS-MODEL-V0 (M5)
    paired_diagnostics = []
    diag_pairs = [
        ("DIAG-IV-VS-FREE-QLIKE", "VT_QLIKE_CC_IV", "VT_QLIKE_CC"),
        ("DIAG-IV-VS-FREE-VMX", "VT_VMX_IV", "VT_VMX"),
        ("DIAG-VMX-VS-RV20", "VT_VMX", "VT_RV20"),
        ("DIAG-QLIKE-VS-RV20", "VT_QLIKE_CC", "VT_RV20"),
        ("DIAG-QLIKE-IV-VS-RV20", "VT_QLIKE_CC_IV", "VT_RV20"),
        ("DIAG-VMX-IV-VS-RV20", "VT_VMX_IV", "VT_RV20"),
        ("DIAG-VMX-VS-RV20-CLEAN", "VT_VMX", "VT_RV20_CLEAN"),
        ("DIAG-VMX-IV-VS-RV20-CLEAN", "VT_VMX_IV", "VT_RV20_CLEAN"),
        ("DIAG-RV20-VS-B1", "VT_RV20", "B1"),
        ("DIAG-RV20-CLEAN-VS-B1", "VT_RV20_CLEAN", "B1"),
        ("DIAG-MODEL-V0-VS-B1", "MODEL_V0", "B1"),
        ("DIAG-VMX-VS-MODEL-V0", "VT_VMX", "MODEL_V0"),
        ("DIAG-VMX-IV-VS-MODEL-V0", "VT_VMX_IV", "MODEL_V0"),
    ]
    for d_id, left_s, right_s in diag_pairs:
        l_sum = primary_res[("base", left_s)]["summary"]
        r_sum = primary_res[("base", right_s)]["summary"]
        bt = unstratified_cbb_and_ledoit_wolf(
            l_sum["returns"], r_sum["returns"], block_len=BLOCK_MAIN
        )
        paired_diagnostics.append(
            {
                "diagnostic_id": d_id,
                "left_strategy": left_s,
                "right_strategy": right_s,
                "left_sharpe": round(l_sum["sharpe"], 6),
                "right_sharpe": round(r_sum["sharpe"], 6),
                "delta_sharpe": round(bt["point_delta_sharpe"], 6),
                "ci95_low": round(bt["ci95_low"], 6),
                "ci95_high": round(bt["ci95_high"], 6),
                "bonf9875_low": round(bt["bonf_low"], 6),
                "bonf9875_high": round(bt["bonf_high"], 6),
                "lw_p_value": round(bt["lw_p_value"], 6),
                "left_maxdd": round(l_sum["max_drawdown"], 6),
                "right_maxdd": round(r_sum["max_drawdown"], 6),
                "left_cagr": round(l_sum["cagr"], 6),
                "right_cagr": round(r_sum["cagr"], 6),
            }
        )

    # 8. Build Strategy Summary Table across all continuous profiles + scenarios
    strategy_summary_rows = []
    for res_bundle in (primary_res, stylized_res, cashbasis_res, rf1pct_res):
        for (sc_name, strat), rec in res_bundle.items():
            s = rec["summary"]
            cfg = rec["config"]
            strategy_summary_rows.append(
                {
                    "profile_id": cfg.profile_id,
                    "scenario": sc_name,
                    "strategy": strat,
                    "starting_cash": float(cfg.starting_cash),
                    "lot_size": cfg.lot_size,
                    "fee_mode": cfg.fee_mode,
                    "accrue_dividends": cfg.accrue_dividends,
                    "cash_interest_annual": float(cfg.cash_interest_annual),
                    "sessions": s["sessions"],
                    "final_nav": round(s["final_nav"], 2),
                    "net_return": round(s["net_return"], 6),
                    "cagr": round(s["cagr"], 6),
                    "ann_vol": round(s["ann_vol"], 6),
                    "sharpe": round(s["sharpe"], 6),
                    "delta_sharpe_vs_b1_ref": round(s["delta_sharpe_vs_b1_ref"], 6),
                    "delta_sharpe_vs_b1_base": round(s["delta_sharpe_vs_b1_base"], 6),
                    "max_drawdown": round(s["max_drawdown"], 6),
                    "ulcer_index": round(s["ulcer_index"], 6),
                    "calmar": round(s["calmar"], 6) if s["calmar"] is not None else "",
                    "mean_exposure": round(s["mean_exposure"], 6),
                    "b4_static_cagr": round(s["b4_static_cagr"], 6),
                    "b4_static_max_drawdown": round(s["b4_static_max_drawdown"], 6),
                    "vol_matched_alpha": round(s["vol_matched_alpha"], 6),
                    "exp_matched_alpha": round(s["exp_matched_alpha"], 6),
                    "fills": s["fills"],
                    "vol_scale_down_fills": s["vol_scale_down_fills"],
                    "ann_oneway_turnover": round(s["ann_oneway_turnover"], 6),
                    "raw_twoway_turnover": round(s["raw_twoway_turnover"], 6),
                    "commission_total": round(s["commission_total"], 2),
                    "slippage_total": round(s["slippage_total"], 2),
                    "sell_tax_total": round(s["sell_tax_total"], 2),
                    "dividend_paid_total": round(s["dividend_paid_total"], 2),
                    "dividend_receivable_end": round(s["dividend_receivable_end"], 2),
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )

    # 9. Pre-registered Non-Confirmatory Sensitivity Plateau (§5.4)
    plateau_rows: list[dict] = []
    plateau_specs = [
        ("deadband_0.05", 0.05, 1.0, False, 1.0),
        ("deadband_0.10_primary", 0.10, 1.0, False, 1.0),
        ("deadband_0.15", 0.15, 1.0, False, 1.0),
        ("deadband_0.20", 0.20, 1.0, False, 1.0),
        ("target_mult_0.80", 0.10, 0.80, False, 1.0),
        ("target_mult_0.90", 0.10, 0.90, False, 1.0),
        ("target_mult_1.10", 0.10, 1.10, False, 1.0),
        ("median_train_target", 0.10, 1.0, True, 1.0),
        ("inverse_variance_mm2017", 0.10, 1.0, False, 2.0),
    ]
    plateau_strats = (
        "B1",
        "VT_VMX",
        "VT_QLIKE_CC",
        "VT_QLIKE_CC_IV",
        "VT_VMX_IV",
        "VT_RV20",
    )
    for p_label, dw, t_mult, use_med, s_pow in plateau_specs:
        sigs = (
            primary_signals
            if (t_mult == 1.0 and not use_med and s_pow == 1.0)
            else build_daily_weight_signals(
                bars=cre_long_bars,
                features=features,
                fold_models=fold_models,
                rv20_clean=rv20_clean,
                model_v0_sig=model_v0_sig,
                target_mult=t_mult,
                use_median_target=use_med,
                scaling_power=s_pow,
            )
        )
        p_res = _run_continuous_profile(
            profile_id=f"PLATEAU_{p_label}",
            starting_cash=Decimal(5000000),
            lot_size=1000,
            fee_mode="tw_statutory",
            accrue_dividends=True,
            cash_interest_annual=ZERO,
            all_bars=all_bars,
            bars_by_date=bars_by_date,
            sim_start_idx=sim_start_idx,
            sim_end_idx=sim_end_idx,
            signals_by_strat=sigs,
            div_actions=div_actions,
            delta_w=dw,
            scenarios=("base", "double"),
            strategies=plateau_strats,
        )
        for strat in plateau_strats:
            if strat == "B1":
                continue
            sb = p_res[("base", strat)]["summary"]
            sd = p_res[("double", strat)]["summary"]
            plateau_rows.append(
                {
                    "plateau_case": p_label,
                    "delta_w": dw,
                    "target_mult": t_mult,
                    "use_median_target": use_med,
                    "scaling_power": s_pow,
                    "strategy": strat,
                    "base_sharpe": round(sb["sharpe"], 6),
                    "base_delta_sharpe": round(sb["delta_sharpe_vs_b1_ref"], 6),
                    "double_delta_sharpe": round(sd["delta_sharpe_vs_b1_ref"], 6),
                    "base_cagr": round(sb["cagr"], 6),
                    "base_maxdd": round(sb["max_drawdown"], 6),
                    "b4_static_maxdd": round(sb["b4_static_max_drawdown"], 6),
                    "maxdd_relief_vs_b1": round(
                        b1_base_sum["max_drawdown"] - sb["max_drawdown"], 6
                    ),
                    "mean_exposure": round(sb["mean_exposure"], 6),
                    "fills_base": sb["fills"],
                    "ann_oneway_turnover": round(sb["ann_oneway_turnover"], 6),
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )

    # 10. Export Daily Ledger & Fills for Primary Profile TW_BOARDLOT_5M (all 4 scenarios)
    daily_export = []
    fills_export = []
    for sc_name in ("tax_only", "base", "double", "extra_delay"):
        for strat in ALL_STRATEGIES:
            rec = primary_res[(sc_name, strat)]
            for row in rec["daily"]:
                daily_export.append(
                    {
                        "profile_id": "TW_BOARDLOT_5M",
                        "scenario": sc_name,
                        "strategy": strat,
                        "date": row["date"],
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
                        "signal_fold": (
                            row["signal_fold"] if row["signal_fold"] is not None else ""
                        ),
                        "evidence_tier": EVIDENCE_TIER,
                        "strict_pit_certified": False,
                    }
                )
            for fl in rec["fills"]:
                fills_export.append(
                    {
                        "profile_id": "TW_BOARDLOT_5M",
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
                        "signal_fold": (
                            fl["signal_fold"] if fl["signal_fold"] is not None else ""
                        ),
                        "delay_opens": fl["delay_opens"],
                        "evidence_tier": EVIDENCE_TIER,
                        "strict_pit_certified": False,
                    }
                )

    # 11. Governance & Kill-Switch Flags (ADR-043)
    free_pass = any(
        r["formal_pass"]
        for r in primary_comp_rows
        if r["engine_group"] == "free_endogenous"
    )
    txo_pass = any(
        r["formal_pass"]
        for r in primary_comp_rows
        if r["engine_group"] == "txo_sealed_reuse"
    )
    any_primary_pass = free_pass or txo_pass
    txo_only_pass = (not free_pass) and txo_pass
    kill_switch_triggered = not any_primary_pass

    # Write all 7 artifacts deterministically
    _write_csv(output_dir, "r07b-primary-comparisons.csv", primary_comp_rows)
    _write_csv(output_dir, "r07b-annual-breakdown.csv", annual_rows_all)
    _write_csv(output_dir, "r07b-strategy-summary.csv", strategy_summary_rows)
    _write_csv(output_dir, "r07b-sensitivity-plateau.csv", plateau_rows)
    _write_csv_gz_deterministic(output_dir, "r07b-daily-ledger.csv.gz", daily_export)
    _write_csv_gz_deterministic(output_dir, "r07b-fills.csv.gz", fills_export)

    summary_payload = {
        "r07b_id": "R07B-VolTarget-Economic-v1.1",
        "adr_reference": "decisions/ADR-043.md",
        "design_reference": "research/r07b-design-proposal.md",
        "owner_decisions": {
            "R7B-Q1": "A (FAMILY_SIZE=4: free VMX/QLIKE_CC + sealed reuse TXO QLIKE_CC+IV/VMX+IV_SQ)",
            "R7B-Q2": "A (zero-magic VB0 target + inverse-vol + spendable-cash 10% deadband + FIFO delay)",
            "R7B-Q3": "A (5,000,000 TWD x 1,000-share TW board lot + statutory 0.1425% fee + 0.1% sell tax + 6yr continuous)",
            "R7B-Q4": "A (6-condition joint gate + unstratified CBB + Ledoit-Wolf 2008 + hard kill-switch)",
        },
        "evidence_tier": EVIDENCE_TIER,
        "strict_pit_certified": False,
        "frozen_dataset_admission_matrix_sha256": matrix_sha,
        "frozen_dataset_admission_matrix_unchanged": True,
        "new_strict_pit_observations": 0,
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
            "r06b": {
                "relative_id": RELATIVE_ARCHIVE_IDS["r06b"],
                "sha256sums_sha256": sha256_file(archive_dir / "SHA256SUMS"),
            },
        },
        "prediction_parity_vs_r06b_freeze": parity,
        "fold_sigma_targets": [
            {
                "fold": fm["fold"],
                "val_begin": fm["val_begin"],
                "cutoff_date": fm["cutoff_date"],
                "n_train": fm["n_train"],
                "vb0_mean": round(fm["vb0_mean"], 10),
                "sigma_target_ann": round(fm["sigma_target"], 6),
                "median_train_vol_ann": round(fm["median_train_vol"], 6),
            }
            for fm in fold_models
        ],
        "bootstrap": {
            "method": "unstratified_circular_block_bootstrap_plus_ledoit_wolf_2008_studentized",
            "seed": BOOTSTRAP_SEED,
            "draws": BOOTSTRAP_DRAWS,
            "family_size": FAMILY_SIZE,
            "bonferroni_ci_level": "98.75%",
            "lw_alpha_bonf": 0.05 / FAMILY_SIZE,
            "block_main": BLOCK_MAIN,
            "block_sensitivities": list(BLOCK_SENSITIVITIES),
        },
        "primary_confirmatory_results": primary_comp_rows,
        "paired_diagnostics_tw_boardlot_5m_base": paired_diagnostics,
        "m4b_fold_reset_controls": {
            "cre_long_6f_accrued": m4b_reset_6f,
            "legacy_core_4f_accrued": m4b_reset_4f,
            "legacy_core_4f_cashbasis": m4b_reset_4f_cb,
        },
        "primary_formal_passes": sum(r["formal_pass"] for r in primary_comp_rows),
        "any_primary_formal_pass": any_primary_pass,
        "free_endogenous_pass": free_pass,
        "txo_only_pass": txo_only_pass,
        "r07b_economic_kill_switch_triggered": kill_switch_triggered,
        "r07b_authorized": True,
        "e09_holdout_untouched": True,
    }
    _write_json(output_dir, "r07b-summary.json", summary_payload)
    return summary_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run offline R07B economic verification."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(".output/r07b-replay-a"),
        help="Output directory inside .output/",
    )
    parser.add_argument(
        "--archive-dir",
        type=Path,
        default=R06B_ARCHIVE,
        help="Sealed R06-B archive directory",
    )
    args = parser.parse_args(argv)
    summary = run(args.output, archive_dir=args.archive_dir)
    print(
        json.dumps(
            {
                "r07b_id": summary["r07b_id"],
                "primary_formal_passes": summary["primary_formal_passes"],
                "free_endogenous_pass": summary["free_endogenous_pass"],
                "txo_only_pass": summary["txo_only_pass"],
                "r07b_economic_kill_switch_triggered": summary[
                    "r07b_economic_kill_switch_triggered"
                ],
                "parity_max_abs_diff": summary["prediction_parity_vs_r06b_freeze"][
                    "max_abs_diff"
                ],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
