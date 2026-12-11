"""R06-B Stage 2 (ADR-041): 100% offline orthogonal Taiwan external-factor evaluation.

Zero network imports; reads strictly from locally sealed SHA-256-verified archives
under `../owner/research-archives/r06b-v1.0/` plus frozen R03A/R04A/core panels.
"""

import csv
import io
import json
import math
import re
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path

from scripts.m3b_model import CLASSES, classify
from scripts.r04_cre import (
    CORE_DIR,
    CORE_START,
    CRE_LONG_START,
    EVIDENCE_TIER,
    PRIOR_R03A,
    PRIOR_R04A,
    ROOT,
    evaluate_subset,
    load_local_panels,
    verify_frozen_admission_matrix,
    verify_sha256sums,
)
from scripts.r04_stage_b import (
    PLANS,
    compute_targets,
    predict_linear,
    risk_diagnostics,
    spearman_ic,
)
from scripts.r05_downside import (
    _write_csv,
    _write_csv_gz,
    brier_skill,
    mean_paired_gain,
    qlike_loss_monotonic,
)
from scripts.r06_incremental import fit_nnls_scaled_r06, verify_taiex_panel
from scripts.r07_endogenous import (
    BOOTSTRAP_DRAWS,
    BOOTSTRAP_SEED,
    FAMILY_SIZE,
    LOG_FLOOR,
    MBSS_THRESHOLD,
    PRED_FLOOR,
    PROB_CLIP,
    QLIKE_ALPHAS,
    QLIKE_FALLBACK_ALPHA,
    QLIKE_THRESHOLD,
    REGIME_FIXED_BAND,
    SOFTMAX_ALPHAS,
    SOFTMAX_FALLBACK_ALPHA,
    TARGET_FLOOR,
    WARMUP_R,
    WARMUP_V,
    _build_fold_masks_with_cutoff,
    _ex_div_window_sensitivity,
    _summarize_comparison,
    circular_block_bootstrap_r07,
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
    regime_label_from_return,
    select_alpha_track_r,
    select_alpha_track_v,
)

R06B_ARCHIVE = ROOT / "owner/research-archives/r06b-v1.0"
YEARS = tuple(range(2015, 2025))
YM_RE = re.compile(r"^\d{6}$")
WK_RE = re.compile(r"^(\d{4})(\d{2})W([1245])$")

# Pre-announced Taiwan exchange holiday shifts for monthly 3rd-Wednesday expiries (2015-2024).
# Published by TWSE/TAIFEX months before each calendar year begins (zero look-ahead).
PREANNOUNCED_MONTHLY_EXPIRY_OVERRIDES = {
    "202301": "2023-01-30",
}

B76_SIGMA_LOW = 1e-4
B76_SIGMA_HIGH = 5.0
B76_BISECT_STEPS = 60
MAX_STRIKE_REL_DIST = 0.03
IV_SANITY_LOW = 0.04
IV_SANITY_HIGH = 2.50
MAX_SETTLE_FALLBACKS = 5
MIN_FOREIGN_TURNOVER_TWD = 1_000_000_000
MIN_TWSE_AUDIT_DATES = 24
MIN_NONZERO_FDS_AUDIT_DATES = 6
MIN_PCRATIO_2024_DATES = 12
ANNUAL_TRADING_DAYS = 252.0

TWSE_NAME_MAP = {
    "外資及陸資": "Foreign_Investor",
    "外資及陸資(不含外資自營商)": "Foreign_Investor",
    "外資自營商": "Foreign_Dealer_Self",
    "投信": "Investment_Trust",
    "自營商(自行買賣)": "Dealer_self",
    "自營商(避險)": "Dealer_Hedging",
    "合計": "total",
}

TRACK_V_MODELS = {
    "VB0": {"kind": "mean", "keys": ()},
    "VMX": {"kind": "nnls", "keys": ("RV5", "RV20", "RV60")},
    "VMX+IV_SQ": {
        "kind": "nnls",
        "keys": ("RV5", "RV20", "RV60", "TXO_ATM_IV_DAILY_VAR"),
    },
    "QLIKE_HAR_CC": {
        "kind": "qlike_glm",
        "keys": ("LOG_RV5", "LOG_RV20", "LOG_RV60"),
    },
    "QLIKE_HAR_CC+IV": {
        "kind": "qlike_glm",
        "keys": ("LOG_RV5", "LOG_RV20", "LOG_RV60", "LOG_TXO_ATM_IV"),
    },
}

TRACK_R_MODELS = {
    "RB_FREQ": {"kind": "freq", "keys": ()},
    "REGIME_SOFTMAX_EXP": {
        "kind": "softmax",
        "keys": (
            "TREND_120",
            "DD_60",
            "LOG_RS20_HALF",
            "VOL_RATIO_5_60",
            "INTRADAY_20",
        ),
    },
    "REGIME_FLOW": {
        "kind": "softmax",
        "keys": ("FOREIGN_OFI_5", "FOREIGN_OFI_20", "TRUST_OFI_20"),
    },
    "REGIME_DERIV": {
        "kind": "softmax",
        "keys": ("LOG_TXO_PC_OI_5", "IV_RV_LOG_SPREAD"),
    },
    "REGIME_ORTHO_ALL": {
        "kind": "softmax",
        "keys": (
            "FOREIGN_OFI_5",
            "FOREIGN_OFI_20",
            "TRUST_OFI_20",
            "LOG_TXO_PC_OI_5",
            "IV_RV_LOG_SPREAD",
        ),
    },
}


# ---------------------------------------------------------------------------
# Date, expiry, parsing, and Black-76 deterministic utilities
# ---------------------------------------------------------------------------


def normalize_slash_date(raw: str) -> str:
    parts = raw.strip().split("/")
    if len(parts) != 3:
        raise ValueError(f"invalid slash date: {raw!r}")
    return f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"


def parse_opt_float(raw: str) -> float | None:
    s = raw.strip()
    if not s or s == "-":
        return None
    val = float(s)
    if not math.isfinite(val):
        raise ValueError(f"non-finite numeric token: {raw!r}")
    return val


def parse_opt_int(raw: str) -> int | None:
    s = raw.strip()
    if not s or s == "-":
        return None
    val = float(s)
    if not math.isfinite(val):
        raise ValueError(f"non-finite int token: {raw!r}")
    return int(val)


def nth_wednesday_iso(year: int, month: int, n: int) -> str:
    first = date(year, month, 1)
    offset = (2 - first.weekday()) % 7
    return (first + timedelta(days=offset + 7 * (n - 1))).isoformat()


def preannounced_monthly_expiry(ym: str) -> str:
    if not YM_RE.match(ym):
        raise ValueError(f"expected YYYYMM monthly code, got {ym!r}")
    if ym in PREANNOUNCED_MONTHLY_EXPIRY_OVERRIDES:
        return PREANNOUNCED_MONTHLY_EXPIRY_OVERRIDES[ym]
    return nth_wednesday_iso(int(ym[:4]), int(ym[4:6]), 3)


def raw_contract_wednesday(ym: str) -> str:
    if YM_RE.match(ym):
        return nth_wednesday_iso(int(ym[:4]), int(ym[4:6]), 3)
    m = WK_RE.match(ym)
    if m:
        return nth_wednesday_iso(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    raise ValueError(f"unsupported TAIFEX contract code: {ym!r}")


def contract_expires_today_causal(
    ym: str, current_date: str, prev_trading_date: str | None
) -> bool:
    """Strictly causal check using ONLY current_date and prev_trading_date (< current_date).

    A TAIFEX monthly or weekly contract expires on `current_date` iff its scheduled
    Wednesday `raw_wed` satisfies `prev_trading_date < raw_wed <= current_date`
    (handles both pre-announced holidays like CNY and unplanned typhoons without
    ever inspecting future dates).
    """
    raw_wed = raw_contract_wednesday(ym)
    if raw_wed > current_date:
        return False
    if prev_trading_date is None:
        return raw_wed == current_date
    return prev_trading_date < raw_wed <= current_date


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def black76_price(
    forward: float, strike: float, t_years: float, sigma: float, *, is_call: bool
) -> float:
    if forward <= 0.0 or strike <= 0.0 or t_years <= 0.0 or sigma <= 0.0:
        raise ValueError("black76_price requires strictly positive inputs")
    vol_sqrt_t = sigma * math.sqrt(t_years)
    d1 = (math.log(forward / strike) + 0.5 * sigma * sigma * t_years) / vol_sqrt_t
    d2 = d1 - vol_sqrt_t
    if is_call:
        return forward * _norm_cdf(d1) - strike * _norm_cdf(d2)
    return strike * _norm_cdf(-d2) - forward * _norm_cdf(-d1)


def invert_black76_iv(
    forward: float, strike: float, t_years: float, price: float, *, is_call: bool
) -> float:
    lo = B76_SIGMA_LOW
    hi = B76_SIGMA_HIGH
    p_lo = black76_price(forward, strike, t_years, lo, is_call=is_call)
    p_hi = black76_price(forward, strike, t_years, hi, is_call=is_call)
    if not (p_lo <= price <= p_hi):
        raise ValueError(
            f"Black-76 bracket violation: price={price:.6f} outside "
            f"[{p_lo:.6f}, {p_hi:.6f}] (F={forward}, K={strike}, T={t_years:.5f}, call={is_call})"
        )
    for _ in range(B76_BISECT_STEPS):
        mid = 0.5 * (lo + hi)
        if black76_price(forward, strike, t_years, mid, is_call=is_call) < price:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def compute_synthetic_forward_and_iv(
    strikes_map: dict[
        float, tuple[float | None, float | None, float | None, float | None]
    ],
    t_years: float,
) -> dict:
    """Compute CBOE/TAIFEX-style put-call-parity synthetic forward and ATM Black-76 IV.

    Each value in `strikes_map` is `(call_settle, put_settle, call_close, put_close)`.
    """
    both = []
    used_fallback = False
    for strike, (cs, ps, cc, pc) in strikes_map.items():
        c_val = cs if (cs is not None and cs > 0.0) else None
        p_val = ps if (ps is not None and ps > 0.0) else None
        if c_val is None and cc is not None and cc > 0.0:
            c_val = cc
            used_fallback = True
        if p_val is None and pc is not None and pc > 0.0:
            p_val = pc
            used_fallback = True
        if c_val is not None and p_val is not None:
            both.append((abs(c_val - p_val), strike, c_val, p_val))
    if not both:
        raise ValueError(
            "no strike has positive Call and Put prices for synthetic forward"
        )
    both.sort(key=lambda item: (item[0], item[1]))
    _, k_star, c_star, p_star = both[0]
    f_syn = k_star + c_star - p_star
    if not (math.isfinite(f_syn) and f_syn > 0.0):
        raise ValueError(f"invalid synthetic forward F_syn={f_syn}")

    puts = []
    calls = []
    for strike, (cs, ps, cc, pc) in strikes_map.items():
        if strike <= f_syn:
            if ps is not None and ps > 0.0:
                puts.append((strike, ps, False))
            elif pc is not None and pc > 0.0:
                puts.append((strike, pc, True))
        if strike >= f_syn:
            if cs is not None and cs > 0.0:
                calls.append((strike, cs, False))
            elif cc is not None and cc > 0.0:
                calls.append((strike, cc, True))
    if not puts or not calls:
        raise ValueError("missing OTM/ATM Put or Call around F_syn")

    k_put, p_px, p_fb = max(puts, key=lambda x: x[0])
    k_call, c_px, c_fb = min(calls, key=lambda x: x[0])
    opt_fb = used_fallback or p_fb or c_fb
    rel_dist = max(abs(k_put - f_syn), abs(k_call - f_syn)) / f_syn
    if rel_dist > MAX_STRIKE_REL_DIST:
        raise ValueError(
            f"ATM strike too far from F_syn: rel_dist={rel_dist:.5f} > {MAX_STRIKE_REL_DIST}"
        )

    iv_put = invert_black76_iv(f_syn, k_put, t_years, p_px, is_call=False)
    iv_call = invert_black76_iv(f_syn, k_call, t_years, c_px, is_call=True)
    iv_avg = 0.5 * (iv_put + iv_call)
    if not (IV_SANITY_LOW <= iv_avg <= IV_SANITY_HIGH):
        raise ValueError(
            f"IV out of sanity bounds [{IV_SANITY_LOW}, {IV_SANITY_HIGH}]: {iv_avg:.6f}"
        )
    return {
        "f_syn": f_syn,
        "k_star": k_star,
        "k_put": k_put,
        "k_call": k_call,
        "rel_dist": rel_dist,
        "iv_put": iv_put,
        "iv_call": iv_call,
        "iv_avg": iv_avg,
        "iv_pc_diff": abs(iv_put - iv_call),
        "used_fallback": opt_fb,
    }


def _select_near_month(
    d_iso: str, monthly_candidates: list[tuple[str, str]]
) -> tuple[str, str, int]:
    d_obj = date.fromisoformat(d_iso)
    for ym, exp_d in monthly_candidates:
        dte = (date.fromisoformat(exp_d) - d_obj).days
        if dte >= 7:
            return ym, exp_d, dte
    raise ValueError(f"no monthly contract with DTE >= 7 for {d_iso}")


# ---------------------------------------------------------------------------
# Parsers & Fail-Closed Pre-Execution Gate: verify_r06b_panels()
# ---------------------------------------------------------------------------


def parse_bfi82u_finmind_payload(
    rows: list[dict], *, min_date: str = CRE_LONG_START
) -> dict[tuple[str, str], tuple[int, int]]:
    out: dict[tuple[str, str], tuple[int, int]] = {}
    for row in rows:
        d = str(row["date"]).strip()
        if d < min_date:
            continue
        name = str(row["name"]).strip()
        buy = int(row["buy"])
        sell = int(row["sell"])
        if buy < 0 or sell < 0:
            raise ValueError(
                f"negative BFI82U amount on {d} {name}: buy={buy}, sell={sell}"
            )
        key = (d, name)
        if key in out:
            raise ValueError(f"duplicate BFI82U row: {key}")
        out[key] = (buy, sell)
    return out


def parse_twse_bfi82u_payload(obj: dict) -> dict[str, tuple[int, int, int]]:
    if obj.get("stat") != "OK" or len(obj.get("data", [])) < 5:
        raise ValueError(f"invalid TWSE BFI82U payload: stat={obj.get('stat')}")
    out: dict[str, tuple[int, int, int]] = {}
    for row in obj["data"]:
        canonical = TWSE_NAME_MAP.get(str(row[0]).strip())
        if canonical is None:
            continue
        buy = int(str(row[1]).replace(",", "").strip())
        sell = int(str(row[2]).replace(",", "").strip())
        net = int(str(row[3]).replace(",", "").strip())
        if buy < 0 or sell < 0 or (buy - sell) != net:
            raise ValueError(f"TWSE BFI82U arithmetic/sign error: {row}")
        if canonical in out:
            raise ValueError(f"duplicate canonical TWSE row: {canonical}")
        out[canonical] = (buy, sell, net)
    # Verify official TWSE sum excludes Foreign_Dealer_Self (no double counting)
    req_parts = (
        "Foreign_Investor",
        "Investment_Trust",
        "Dealer_self",
        "Dealer_Hedging",
    )
    if any(k not in out for k in (*req_parts, "total")):
        raise ValueError(f"missing required TWSE BFI82U categories: {sorted(out)}")
    sum_b = sum(out[k][0] for k in req_parts)
    sum_s = sum(out[k][1] for k in req_parts)
    sum_n = sum(out[k][2] for k in req_parts)
    tb, ts, tn = out["total"]
    if abs(sum_b - tb) > 1 or abs(sum_s - ts) > 1 or abs(sum_n - tn) > 1:
        raise ValueError(
            f"TWSE total mismatch (double-count check): sum=({sum_b},{sum_s},{sum_n}) "
            f"vs total=({tb},{ts},{tn})"
        )
    return out


def parse_taifex_fut_csv_text(
    text: str,
    *,
    min_date: str = "2015-01-01",
    out_tx: dict[tuple[str, str], tuple[float | None, float | None]],
    out_last_date: dict[str, str],
) -> tuple[int, int]:
    """Parse TAIFEX futures CSV text strictly keeping regular-session monthly TX."""
    lines = text.splitlines()
    if not lines:
        return 0, 0
    hdr = [h.strip() for h in lines[0].split(",")]
    i_d = hdr.index("交易日期")
    i_sym = hdr.index("契約")
    i_ym = hdr.index("到期月份(週別)")
    i_cls = hdr.index("收盤價")
    i_set = hdr.index("結算價")
    i_ses = hdr.index("交易時段") if "交易時段" in hdr else None

    kept = 0
    dropped_ah = 0
    for ln in lines[1:]:
        if ",TX," not in ln and ",TX " not in ln:
            continue
        row = ln.split(",")
        if len(row) <= max(i_cls, i_set) or row[i_sym].strip() != "TX":
            continue
        d = normalize_slash_date(row[i_d])
        if d < min_date:
            continue
        if d >= "2017-05-15":
            if i_ses is None:
                raise ValueError(f"missing 交易時段 column on {d} (>= 2017-05-15)")
            ses = row[i_ses].strip()
            if ses == "盤後":
                dropped_ah += 1
                continue
            if ses != "一般":
                raise ValueError(f"unexpected TX 交易時段={ses!r} on {d}")
        elif i_ses is not None and row[i_ses].strip() == "盤後":
            dropped_ah += 1
            continue

        ym = row[i_ym].strip()
        if not YM_RE.match(ym):
            continue
        key = (d, ym)
        if key in out_tx:
            raise ValueError(f"duplicate TX row: {key}")
        out_tx[key] = (parse_opt_float(row[i_set]), parse_opt_float(row[i_cls]))
        if ym not in out_last_date or d > out_last_date[ym]:
            out_last_date[ym] = d
        kept += 1
    return kept, dropped_ah


def parse_taifex_opt_csv_text(
    text: str,
    *,
    min_date: str = CRE_LONG_START,
    prev_trading_by_date: dict[str, str | None],
    out_oi: dict[str, list[int]],
    out_monthly: dict[tuple[str, str], dict[float, list[float | None]]],
    out_ym_last: dict[str, str],
) -> tuple[int, int]:
    """Parse TAIFEX options CSV text strictly keeping regular-session TXO.

    `out_oi[d]` stores `[all_put_oi, all_call_oi, monthly_put_oi, monthly_call_oi]`
    excluding contracts expiring on `d` (strictly causal rule).
    """
    lines = text.splitlines()
    if not lines:
        return 0, 0
    hdr = [h.strip() for h in lines[0].split(",")]
    i_d = hdr.index("交易日期")
    i_sym = hdr.index("契約")
    i_ym = hdr.index("到期月份(週別)")
    i_k = hdr.index("履約價")
    i_cp = hdr.index("買賣權")
    i_cls = hdr.index("收盤價")
    i_set = hdr.index("結算價")
    i_oi = hdr.index("未沖銷契約數")
    i_ses = hdr.index("交易時段") if "交易時段" in hdr else None

    kept = 0
    dropped_ah = 0
    seen_keys: set[tuple[str, str, float, str]] = set()
    for ln in lines[1:]:
        if ",TXO," not in ln and ",TXO " not in ln:
            continue
        row = ln.split(",")
        if len(row) <= i_oi or row[i_sym].strip() != "TXO":
            continue
        d = normalize_slash_date(row[i_d])
        if d < min_date:
            continue
        if d >= "2017-05-15":
            if i_ses is None:
                raise ValueError(f"missing 交易時段 column on {d} (>= 2017-05-15)")
            ses = row[i_ses].strip()
            if ses == "盤後":
                dropped_ah += 1
                continue
            if ses != "一般":
                raise ValueError(f"unexpected TXO 交易時段={ses!r} on {d}")
        elif i_ses is not None and row[i_ses].strip() == "盤後":
            dropped_ah += 1
            continue

        ym = row[i_ym].strip()
        if "/" in ym:
            continue
        is_monthly = bool(YM_RE.match(ym))
        if not is_monthly and not WK_RE.match(ym):
            raise ValueError(f"unexpected TXO contract code {ym!r} on {d}")

        cp_raw = row[i_cp].strip()
        if cp_raw in ("買權", "Call", "call"):
            is_put = False
            cp_key = "C"
        elif cp_raw in ("賣權", "Put", "put"):
            is_put = True
            cp_key = "P"
        else:
            raise ValueError(f"unexpected TXO call/put token {cp_raw!r} on {d}")

        strike = float(row[i_k].strip())
        dup_k = (d, ym, strike, cp_key)
        if dup_k in seen_keys:
            raise ValueError(f"duplicate TXO row: {dup_k}")
        seen_keys.add(dup_k)

        oi_val = parse_opt_int(row[i_oi])
        oi = 0 if oi_val is None else oi_val
        if oi < 0:
            raise ValueError(f"negative TXO OI on {dup_k}: {oi}")

        if ym not in out_ym_last or d > out_ym_last[ym]:
            out_ym_last[ym] = d

        prev_d = prev_trading_by_date.get(d)
        expires_today = contract_expires_today_causal(ym, d, prev_d)
        acc = out_oi.setdefault(d, [0, 0, 0, 0])
        if not expires_today:
            if is_put:
                acc[0] += oi
                if is_monthly:
                    acc[2] += oi
            else:
                acc[1] += oi
                if is_monthly:
                    acc[3] += oi

        if is_monthly:
            st_p = parse_opt_float(row[i_set])
            cl_p = parse_opt_float(row[i_cls])
            slot = out_monthly.setdefault((d, ym), {}).setdefault(
                strike, [None, None, None, None]
            )
            if is_put:
                slot[1] = st_p
                slot[3] = cl_p
            else:
                slot[0] = st_p
                slot[2] = cl_p
        kept += 1
    return kept, dropped_ah


def verify_r06b_panels(
    cre_long_bars: list[dict],
    taiex_by_date: dict[str, float],
    archive_dir: Path = R06B_ARCHIVE,
) -> dict:
    """Fail-closed verification & loading of all R06-B external panels."""
    verify_sha256sums(archive_dir)
    cre_dates = [r["date"] for r in cre_long_bars]
    cre_set = set(cre_dates)

    # 1. Load & verify FinMind BFI82U (2015-2024)
    bfi_raw: dict[tuple[str, str], tuple[int, int]] = {}
    for yr in YEARS:
        obj = json.loads(
            (archive_dir / f"raw/finmind/bfi82u-{yr}.json").read_bytes().decode("utf-8")
        )
        if obj.get("msg") != "success" or not obj.get("data"):
            raise ValueError(f"invalid FinMind BFI82U JSON for {yr}")
        parsed = parse_bfi82u_finmind_payload(obj["data"], min_date=CRE_LONG_START)
        for k, v in parsed.items():
            if k in bfi_raw:
                raise ValueError(f"cross-year duplicate BFI82U row: {k}")
            bfi_raw[k] = v

    bfi_dates = {d for d, _ in bfi_raw}
    if bfi_dates != cre_set:
        raise ValueError(
            f"BFI82U calendar mismatch: missing={sorted(cre_set - bfi_dates)[:5]}, "
            f"extra={sorted(bfi_dates - cre_set)[:5]}"
        )

    bfi_by_date: dict[str, dict[str, tuple[int, int]]] = {}
    fds_turnover_18_24 = 0
    for_turnover_18_24 = 0
    for d in cre_dates:
        rec = {}
        for cat in (
            "Foreign_Investor",
            "Investment_Trust",
            "Dealer_self",
            "Dealer_Hedging",
        ):
            if (d, cat) not in bfi_raw:
                raise ValueError(f"missing BFI82U category {cat} on {d}")
            rec[cat] = bfi_raw[(d, cat)]
        if sum(rec["Foreign_Investor"]) < MIN_FOREIGN_TURNOVER_TWD:
            raise ValueError(
                f"Foreign_Investor turnover below TWD scale floor on {d}: {rec['Foreign_Investor']}"
            )
        if sum(rec["Investment_Trust"]) <= 0:
            raise ValueError(f"Investment_Trust B+S <= 0 on {d}")
        if (d, "Foreign_Dealer_Self") in bfi_raw:
            rec["Foreign_Dealer_Self"] = bfi_raw[(d, "Foreign_Dealer_Self")]
            if d >= CORE_START:
                fds_turnover_18_24 += sum(rec["Foreign_Dealer_Self"])
        if d >= CORE_START:
            for_turnover_18_24 += sum(rec["Foreign_Investor"])
        bfi_by_date[d] = rec

    # Reconcile against >= 24 direct TWSE BFI82U files (incl. >= 6 non-zero Foreign_Dealer_Self)
    twse_files = sorted((archive_dir / "raw/twse-audit").glob("bfi82u-*.json"))
    if len(twse_files) < MIN_TWSE_AUDIT_DATES:
        raise ValueError(
            f"expected >= {MIN_TWSE_AUDIT_DATES} TWSE audit files, got {len(twse_files)}"
        )
    twse_max_diff = 0
    nonzero_fds_audit_count = 0
    for path in twse_files:
        ymd = path.stem.split("-")[1]
        d = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
        tw = parse_twse_bfi82u_payload(json.loads(path.read_bytes().decode("utf-8")))
        for cat, (b, s, _) in tw.items():
            if (d, cat) not in bfi_raw:
                raise ValueError(f"TWSE audit category {cat} missing in FinMind on {d}")
            fb, fs = bfi_raw[(d, cat)]
            diff = max(abs(b - fb), abs(s - fs))
            twse_max_diff = max(twse_max_diff, diff)
            if diff > 1:
                raise ValueError(
                    f"TWSE vs FinMind BFI82U mismatch > 1 TWD on {d} {cat}: "
                    f"TWSE=({b},{s}) FinMind=({fb},{fs})"
                )
        if (
            "Foreign_Dealer_Self" in tw
            and (tw["Foreign_Dealer_Self"][0] + tw["Foreign_Dealer_Self"][1]) > 0
        ):
            nonzero_fds_audit_count += 1
    if nonzero_fds_audit_count < MIN_NONZERO_FDS_AUDIT_DATES:
        raise ValueError(
            f"expected >= {MIN_NONZERO_FDS_AUDIT_DATES} non-zero Foreign_Dealer_Self "
            f"TWSE audit dates, got {nonzero_fds_audit_count}"
        )

    # 2. Load & verify TAIFEX annual futures ZIPs (regular-session TX)
    tx_data: dict[tuple[str, str], tuple[float | None, float | None]] = {}
    tx_last_date: dict[str, str] = {}
    tx_kept_total = 0
    tx_ah_dropped = 0
    for yr in YEARS:
        with zipfile.ZipFile(archive_dir / f"raw/taifex-fut/{yr}_fut.zip") as zf:
            for member in sorted(
                n for n in zf.namelist() if n.lower().endswith(".csv")
            ):
                text = zf.read(member).decode("cp950", errors="strict")
                k_cnt, ah_cnt = parse_taifex_fut_csv_text(
                    text,
                    min_date="2015-01-01",
                    out_tx=tx_data,
                    out_last_date=tx_last_date,
                )
                tx_kept_total += k_cnt
                tx_ah_dropped += ah_cnt

    all_tx_dates = sorted({d for d, _ in tx_data})
    tx_cre_dates = {d for d in all_tx_dates if d >= CRE_LONG_START}
    if tx_cre_dates != cre_set:
        raise ValueError(
            f"TX calendar mismatch: missing={sorted(cre_set - tx_cre_dates)[:5]}, "
            f"extra={sorted(tx_cre_dates - cre_set)[:5]}"
        )

    # Verify ALL 116 monthly expiries (201505..202412) match pre-announced calendar
    monthly_checked = 0
    for yr in YEARS:
        for mo in range(1, 13):
            ym = f"{yr:04d}{mo:02d}"
            if ym < "201505":
                continue
            expected_exp = preannounced_monthly_expiry(ym)
            actual_last = tx_last_date.get(ym)
            if actual_last != expected_exp:
                raise ValueError(
                    f"monthly expiry mismatch for {ym}: "
                    f"preannounced={expected_exp} vs TAIFEX actual={actual_last}"
                )
            monthly_checked += 1

    # Strictly causal prev_trading_by_date lookup (uses only all_tx_dates <= d)
    prev_trading_by_date: dict[str, str | None] = {}
    for pos, d in enumerate(all_tx_dates):
        prev_trading_by_date[d] = all_tx_dates[pos - 1] if pos > 0 else None

    # 3. Load & verify TAIFEX annual options ZIPs (regular-session TXO)
    txo_oi: dict[str, list[int]] = {}
    txo_monthly: dict[tuple[str, str], dict[float, list[float | None]]] = {}
    txo_ym_last: dict[str, str] = {}
    txo_kept_total = 0
    txo_ah_dropped = 0
    for yr in YEARS:
        with zipfile.ZipFile(archive_dir / f"raw/taifex-opt/{yr}_opt.zip") as zf:
            for member in sorted(
                n for n in zf.namelist() if n.lower().endswith(".csv")
            ):
                text = zf.read(member).decode("cp950", errors="strict")
                k_cnt, ah_cnt = parse_taifex_opt_csv_text(
                    text,
                    min_date=CRE_LONG_START,
                    prev_trading_by_date=prev_trading_by_date,
                    out_oi=txo_oi,
                    out_monthly=txo_monthly,
                    out_ym_last=txo_ym_last,
                )
                txo_kept_total += k_cnt
                txo_ah_dropped += ah_cnt

    if set(txo_oi.keys()) != cre_set:
        raise ValueError(
            f"TXO calendar mismatch: missing={sorted(cre_set - set(txo_oi))[:5]}"
        )
    for d in cre_dates:
        p_all, c_all, p_mo, c_mo = txo_oi[d]
        if p_all <= 0 or c_all <= 0 or p_mo <= 0 or c_mo <= 0:
            raise ValueError(f"non-positive TXO OI on {d}: {txo_oi[d]}")

    # 4. Cross-reconcile ALL 2024 days against TAIFEX official pcRatio CSVs (0 contract error!)
    pc_days_checked = 0
    pc_max_diff = 0
    for mo in range(1, 13):
        text = (
            (archive_dir / f"raw/taifex-pcratio/pcratio-2024-{mo:02d}.csv")
            .read_bytes()
            .decode("cp950", errors="strict")
        )
        reader = csv.reader(io.StringIO(text))
        next(reader)
        for row in reader:
            if not row or not row[0].strip():
                continue
            d = normalize_slash_date(row[0])
            if d not in txo_oi:
                raise ValueError(f"2024 pcRatio date missing in TXO: {d}")
            p_off = int(row[4].strip())
            c_off = int(row[5].strip())
            p_rec, c_rec = txo_oi[d][0], txo_oi[d][1]
            diff = max(abs(p_off - p_rec), abs(c_off - c_rec))
            pc_max_diff = max(pc_max_diff, diff)
            if diff != 0:
                raise ValueError(
                    f"2024 pcRatio mismatch on {d}: official=({p_off},{c_off}) vs "
                    f"reconstructed=({p_rec},{c_rec})"
                )
            pc_days_checked += 1
    if pc_days_checked < MIN_PCRATIO_2024_DATES:
        raise ValueError(f"insufficient 2024 pcRatio dates checked: {pc_days_checked}")

    # 5. Compute deterministic daily TXO synthetic forward + ATM Black-76 IV & TX near-month prices
    monthly_candidates = [
        (f"{y:04d}{m:02d}", preannounced_monthly_expiry(f"{y:04d}{m:02d}"))
        for y in range(2015, 2026)
        for m in range(1, 13)
        if f"{y:04d}{m:02d}" >= "201505"
    ]

    deriv_by_date: dict[str, dict] = {}
    tx_fallback_cnt = 0
    opt_fallback_cnt = 0
    max_rel_dist = 0.0
    max_pc_iv_diff = 0.0
    extreme_dates_log = {}
    annual_oi_buckets: dict[int, list[tuple[int, int, int, int]]] = {}

    for idx, d in enumerate(cre_dates):
        ym, exp_d, dte = _select_near_month(d, monthly_candidates)
        t_yr = dte / 365.0
        tx_pair = tx_data.get((d, ym))
        if tx_pair is None:
            raise ValueError(f"missing near-month TX ({d}, {ym})")
        f_tx, f_tx_cls = tx_pair
        if f_tx is None or f_tx <= 0.0:
            if f_tx_cls is None or f_tx_cls <= 0.0:
                raise ValueError(f"missing TX settle and close for ({d}, {ym})")
            f_tx = f_tx_cls
            tx_fallback_cnt += 1

        # Same-contract TX daily return (zero roll jump!)
        if idx == 0:
            tx_ret = 0.0
        else:
            prev_d = cre_dates[idx - 1]
            prev_pair = tx_data.get((prev_d, ym))
            if prev_pair is None:
                raise ValueError(
                    f"missing prior-day same-contract TX ({prev_d}, {ym}) for {d}"
                )
            prev_f = (
                prev_pair[0]
                if (prev_pair[0] is not None and prev_pair[0] > 0.0)
                else prev_pair[1]
            )
            if prev_f is None or prev_f <= 0.0:
                raise ValueError(f"invalid prior-day TX price ({prev_d}, {ym})")
            tx_ret = (f_tx / prev_f) - 1.0

        strikes_raw = txo_monthly.get((d, ym))
        if not strikes_raw:
            raise ValueError(f"missing TXO monthly chain ({d}, {ym})")
        strikes_tuple = {k: tuple(v) for k, v in strikes_raw.items()}
        iv_info = compute_synthetic_forward_and_iv(strikes_tuple, t_yr)
        if iv_info["used_fallback"]:
            opt_fallback_cnt += 1
        max_rel_dist = max(max_rel_dist, iv_info["rel_dist"])
        max_pc_iv_diff = max(max_pc_iv_diff, iv_info["iv_pc_diff"])

        taiex_c = taiex_by_date[d]
        fsyn_vs_ftx = (iv_info["f_syn"] / f_tx) - 1.0
        ftx_vs_taiex = (f_tx / taiex_c) - 1.0
        if d in ("2018-02-06", "2020-03-19", "2023-01-11", "2023-01-12", "2024-08-05"):
            extreme_dates_log[d] = {
                "contract_ym": ym,
                "expiry_date": exp_d,
                "dte_calendar": dte,
                "f_tx": round(f_tx, 2),
                "f_syn": round(iv_info["f_syn"], 2),
                "taiex_close": round(taiex_c, 2),
                "fsyn_vs_ftx": round(fsyn_vs_ftx, 6),
                "ftx_vs_taiex": round(ftx_vs_taiex, 6),
                "iv_put": round(iv_info["iv_put"], 6),
                "iv_call": round(iv_info["iv_call"], 6),
                "iv_avg": round(iv_info["iv_avg"], 6),
            }

        p_all, c_all, p_mo, c_mo = txo_oi[d]
        yr = int(d[:4])
        annual_oi_buckets.setdefault(yr, []).append((p_all, c_all, p_mo, c_mo))
        deriv_by_date[d] = {
            "contract_ym": ym,
            "dte": dte,
            "f_tx": f_tx,
            "f_syn": iv_info["f_syn"],
            "tx_ret": tx_ret,
            "txo_atm_iv": iv_info["iv_avg"],
            "put_oi_all": p_all,
            "call_oi_all": c_all,
            "put_oi_monthly": p_mo,
            "call_oi_monthly": c_mo,
        }

    if (
        tx_fallback_cnt > MAX_SETTLE_FALLBACKS
        or opt_fallback_cnt > MAX_SETTLE_FALLBACKS
    ):
        raise ValueError(
            f"settlement_price fallback limit exceeded: tx={tx_fallback_cnt}, opt={opt_fallback_cnt}"
        )

    # Annual TXO OI & weekly-option OI share diagnostics (M3)
    annual_txo_oi_diagnostics = {}
    for yr in sorted(annual_oi_buckets):
        rows_yr = annual_oi_buckets[yr]
        n_yr = len(rows_yr)
        log_ratios = [math.log(p / c) for p, c, _, _ in rows_yr]
        mu_lr = sum(log_ratios) / n_yr
        sd_lr = math.sqrt(sum((x - mu_lr) ** 2 for x in log_ratios) / n_yr)
        wk_shares = [1.0 - ((pm + cm) / (pa + ca)) for pa, ca, pm, cm in rows_yr]
        annual_txo_oi_diagnostics[str(yr)] = {
            "days": n_yr,
            "mean_put_oi": round(sum(x[0] for x in rows_yr) / n_yr, 1),
            "mean_call_oi": round(sum(x[1] for x in rows_yr) / n_yr, 1),
            "mean_log_pc_oi": round(mu_lr, 6),
            "std_log_pc_oi": round(sd_lr, 6),
            "mean_weekly_oi_share": round(sum(wk_shares) / n_yr, 4),
        }

    verification_summary = {
        "archive_dir": str(archive_dir),
        "sha256sums_ok": True,
        "aligned_dates": len(cre_dates),
        "twse_bfi82u_audit_files_checked": len(twse_files),
        "twse_bfi82u_nonzero_fds_audit_dates": nonzero_fds_audit_count,
        "twse_bfi82u_max_abs_diff_twd": twse_max_diff,
        "foreign_dealer_self_turnover_share_2018_2024": round(
            fds_turnover_18_24 / for_turnover_18_24, 6
        ),
        "taifex_tx_rows_kept_regular": tx_kept_total,
        "taifex_tx_rows_dropped_after_hours": tx_ah_dropped,
        "taifex_txo_rows_kept_regular": txo_kept_total,
        "taifex_txo_rows_dropped_after_hours": txo_ah_dropped,
        "monthly_expiries_verified_201505_202412": monthly_checked,
        "taifex_2024_pcratio_days_reconciled": pc_days_checked,
        "taifex_2024_pcratio_max_oi_diff_contracts": pc_max_diff,
        "tx_settle_fallback_days": tx_fallback_cnt,
        "opt_settle_fallback_days": opt_fallback_cnt,
        "txo_atm_iv_min": round(
            min(v["txo_atm_iv"] for v in deriv_by_date.values()), 6
        ),
        "txo_atm_iv_max": round(
            max(v["txo_atm_iv"] for v in deriv_by_date.values()), 6
        ),
        "txo_atm_max_strike_rel_dist": round(max_rel_dist, 6),
        "txo_atm_max_put_call_iv_diff": round(max_pc_iv_diff, 6),
        "extreme_dates_log": extreme_dates_log,
        "annual_txo_oi_diagnostics": annual_txo_oi_diagnostics,
    }
    return {
        "bfi_by_date": bfi_by_date,
        "deriv_by_date": deriv_by_date,
        "verification": verification_summary,
    }


# ---------------------------------------------------------------------------
# Feature Computation (Strict Causal DC1 + t-1 on BFI82U, Same-Day t on TX/TXO)
# ---------------------------------------------------------------------------


def _window_ofi(
    dates: list[str],
    bfi_by_date: dict[str, dict[str, tuple[int, int]]],
    end_idx: int,
    win: int,
    categories: tuple[str, ...],
) -> float:
    tot_b = 0
    tot_s = 0
    for k in range(win):
        rec = bfi_by_date[dates[end_idx - k]]
        for cat in categories:
            b, s = rec[cat]
            tot_b += b
            tot_s += s
    denom = tot_b + tot_s
    if denom <= 0:
        raise ValueError(
            f"non-positive OFI denominator at idx={end_idx}, cats={categories}"
        )
    return (tot_b - tot_s) / denom


def compute_r06b_features(
    bars: list[dict],
    bfi_by_date: dict[str, dict[str, tuple[int, int]]],
    deriv_by_date: dict[str, dict],
    taiex_by_date: dict[str, float],
) -> list[dict]:
    """Combine R07A base OHLC features with strictly causal R06-B external features."""
    base_feats = compute_r07_features(bars)
    dates = [r["date"] for r in bars]
    n = len(bars)

    tx_sq = [0.0] * n
    taiex_sq = [0.0] * n
    log_pc_all = [0.0] * n
    log_pc_mo = [0.0] * n
    for i, d in enumerate(dates):
        dv = deriv_by_date[d]
        tx_sq[i] = dv["tx_ret"] ** 2
        if i >= 1:
            r_taiex = (taiex_by_date[d] / taiex_by_date[dates[i - 1]]) - 1.0
            taiex_sq[i] = r_taiex * r_taiex
        log_pc_all[i] = math.log(dv["put_oi_all"] / dv["call_oi_all"])
        log_pc_mo[i] = math.log(dv["put_oi_monthly"] / dv["call_oi_monthly"])

    out: list[dict | None] = []
    for i, d in enumerate(dates):
        if base_feats[i] is None:
            out.append(None)
            continue
        f = dict(base_feats[i])
        dv = deriv_by_date[d]
        iv = dv["txo_atm_iv"]
        log_iv = math.log(iv)
        f["TXO_ATM_IV"] = iv
        f["LOG_TXO_ATM_IV"] = log_iv
        f["TXO_ATM_IV_DAILY_VAR"] = (iv * iv) / ANNUAL_TRADING_DAYS

        tx_rv20 = sum(tx_sq[i - 19 : i + 1]) / 20.0
        mkt_rv20 = sum(taiex_sq[i - 19 : i + 1]) / 20.0
        f["TX_RV20"] = tx_rv20
        f["IV_RV_LOG_SPREAD"] = log_iv - 0.5 * math.log(
            ANNUAL_TRADING_DAYS * tx_rv20 + LOG_FLOOR
        )
        f["IV_RV_LOG_SPREAD_TAIEX"] = log_iv - 0.5 * math.log(
            ANNUAL_TRADING_DAYS * mkt_rv20 + LOG_FLOOR
        )
        f["LOG_TXO_PC_OI_5"] = sum(log_pc_all[i - 4 : i + 1]) / 5.0
        f["LOG_TXO_PC_OI_5_MONTHLY"] = sum(log_pc_mo[i - 4 : i + 1]) / 5.0

        # Primary DC1 + t-1 lag on BFI82U (j = i - 1 >= 59 >= 20)
        j_lag = i - 1
        f["FOREIGN_OFI_5"] = _window_ofi(
            dates, bfi_by_date, j_lag, 5, ("Foreign_Investor",)
        )
        f["FOREIGN_OFI_20"] = _window_ofi(
            dates, bfi_by_date, j_lag, 20, ("Foreign_Investor",)
        )
        f["TRUST_OFI_20"] = _window_ofi(
            dates, bfi_by_date, j_lag, 20, ("Investment_Trust",)
        )
        f["DEALER_SELF_OFI_20"] = _window_ofi(
            dates, bfi_by_date, j_lag, 20, ("Dealer_self",)
        )
        f["DEALER_HEDGE_OFI_20"] = _window_ofi(
            dates, bfi_by_date, j_lag, 20, ("Dealer_Hedging",)
        )
        f["DOMESTIC_OFI_20"] = _window_ofi(
            dates,
            bfi_by_date,
            j_lag,
            20,
            ("Investment_Trust", "Dealer_self", "Dealer_Hedging"),
        )

        # Sensitivity-only DC2 (22:00) same-day BFI82U (j = i)
        f["FOREIGN_OFI_5_T0"] = _window_ofi(
            dates, bfi_by_date, i, 5, ("Foreign_Investor",)
        )
        f["FOREIGN_OFI_20_T0"] = _window_ofi(
            dates, bfi_by_date, i, 20, ("Foreign_Investor",)
        )
        f["TRUST_OFI_20_T0"] = _window_ofi(
            dates, bfi_by_date, i, 20, ("Investment_Trust",)
        )
        out.append(f)
    return out


# ---------------------------------------------------------------------------
# Generic Track R runner (reused for primary + supplementary ablations)
# ---------------------------------------------------------------------------


def _compute_regime_targets_w60(base_targets, features):
    """Regime targets starting at WARMUP_V=60 for WARMUP_R=60 sensitivity diagnostic."""
    out = [None] * len(base_targets)
    for idx, tgt in enumerate(base_targets):
        if tgt is None or idx < WARMUP_V or features[idx] is None:
            continue
        out[idx] = tgt | {
            "band": REGIME_FIXED_BAND,
            "economic_class": regime_label_from_return(
                tgt["economic_return"], REGIME_FIXED_BAND
            ),
            "price_class": regime_label_from_return(
                tgt["price_return"], REGIME_FIXED_BAND
            ),
        }
    return out


def _eval_softmax_model_folds(
    *,
    bars: list[dict],
    targets: list[dict | None],
    features: list[dict | None],
    fold_masks: list[tuple],
    train_start: str,
    domain: str,
    keys: tuple[str, ...],
) -> dict:
    dates = [r["date"] for r in bars]
    cls_key = "economic_class" if domain == "economic" else "price_class"
    probs_fold = []
    mbs_fold = []
    nll_fold = []
    weights_log = []
    solver_meta = []

    for fold_idx, _, _, cutoff_idx, train_idxs, val_idxs in fold_masks:
        tr_y = [targets[i][cls_key] for i in train_idxs]
        va_y = [targets[i][cls_key] for i in val_idxs]
        tr_w, n_eff = compute_sample_weights(train_idxs, cutoff_idx, None)
        alpha, used_fb, fb_reason = select_alpha_track_r(
            train_idxs,
            features,
            targets,
            keys,
            dates,
            train_start,
            domain,
            cls_key,
            None,
        )
        tr_x = [[features[i][k] for k in keys] for i in train_idxs]
        va_x = [[features[i][k] for k in keys] for i in val_idxs]
        model = fit_softmax_l2(tr_x, tr_y, tr_w, alpha)
        probs = predict_softmax_l2(model, va_x)
        mbs = [multiclass_brier_loss(p, y) for p, y in zip(probs, va_y, strict=True)]
        nll = [multiclass_nll_loss(p, y) for p, y in zip(probs, va_y, strict=True)]
        probs_fold.append(probs)
        mbs_fold.append(mbs)
        nll_fold.append(nll)
        solver_meta.append(
            {
                "n_eff": n_eff,
                "alpha": alpha,
                "used_fallback": used_fb,
                "fallback_reason": fb_reason,
                "iterations": model["iterations"],
                "max_grad": model["max_grad"],
            }
        )
        d = model["d"]
        params = model["params"]
        weights_log.append(
            {
                "fold": fold_idx,
                "alpha": alpha,
                "used_fallback": used_fb,
                "fallback_reason": fb_reason,
                "n_eff": round(n_eff, 2),
                "b_flat": 0.0,
                "b_bear": round(params[3 * d], 6),
                "b_bull": round(params[3 * d + 1], 6),
                "w_flat": {k: round(params[j], 6) for j, k in enumerate(keys)},
                "w_bear": {k: round(params[d + j], 6) for j, k in enumerate(keys)},
                "w_bull": {k: round(params[2 * d + j], 6) for j, k in enumerate(keys)},
            }
        )
    return {
        "probs_fold": probs_fold,
        "mbs_fold": mbs_fold,
        "nll_fold": nll_fold,
        "weights_log": weights_log,
        "solver_meta": solver_meta,
    }


def _eval_freq_baseline_folds(
    targets: list[dict | None], fold_masks: list[tuple], domain: str
) -> dict:
    cls_key = "economic_class" if domain == "economic" else "price_class"
    probs_fold = []
    mbs_fold = []
    nll_fold = []
    for _, _, _, cutoff_idx, train_idxs, val_idxs in fold_masks:
        tr_y = [targets[i][cls_key] for i in train_idxs]
        va_y = [targets[i][cls_key] for i in val_idxs]
        tr_w, _ = compute_sample_weights(train_idxs, cutoff_idx, None)
        cw = [0.0, 0.0, 0.0]
        for yi, wi in zip(tr_y, tr_w, strict=True):
            cw[CLASSES.index(yi)] += wi
        p_vec = clip_and_renormalize(cw)
        probs = [p_vec] * len(va_y)
        mbs = [multiclass_brier_loss(p, y) for p, y in zip(probs, va_y, strict=True)]
        nll = [multiclass_nll_loss(p, y) for p, y in zip(probs, va_y, strict=True)]
        probs_fold.append(probs)
        mbs_fold.append(mbs)
        nll_fold.append(nll)
    return {"probs_fold": probs_fold, "mbs_fold": mbs_fold, "nll_fold": nll_fold}


def _quick_supp_summary(
    cid: str,
    track: str,
    cand_name: str,
    ctrl_name: str,
    metric_kind: str,
    cand_folds: list[list[float]],
    ctrl_folds: list[list[float]],
    block_main: int = 60,
) -> dict:
    flat_c = [x for fl in cand_folds for x in fl]
    flat_r = [x for fl in ctrl_folds for x in fl]
    fn = mean_paired_gain if metric_kind == "qlike_gain" else brier_skill
    pt = fn(flat_c, flat_r)
    f_est = [fn(cf, rf) for cf, rf in zip(cand_folds, ctrl_folds, strict=True)]
    lofo = [
        fn(
            [x for j, fl in enumerate(cand_folds) if j != omit for x in fl],
            [x for j, fl in enumerate(ctrl_folds) if j != omit for x in fl],
        )
        for omit in range(len(cand_folds))
    ]
    ci = circular_block_bootstrap_r07(
        list(zip(cand_folds, ctrl_folds, strict=True)),
        metric_kind=metric_kind,
        block_len=block_main,
    )
    return {
        "comparison_id": cid,
        "track": track,
        "candidate_model": cand_name,
        "control_model": ctrl_name,
        "metric_name": metric_kind,
        "point_estimate": round(pt, 8),
        "ci95_low": round(ci["ci95_low"], 8),
        "ci95_high": round(ci["ci95_high"], 8),
        "bonf9875_low": round(ci["bonf_low"], 8),
        "bonf9875_high": round(ci["bonf_high"], 8),
        "positive_folds": f"{sum(v > 0.0 for v in f_est)}/{len(f_est)}",
        "fold_estimates": [round(v, 8) for v in f_est],
        "min_lofo_estimate": round(min(lofo), 8),
    }


# ---------------------------------------------------------------------------
# Full Plan Runner
# ---------------------------------------------------------------------------


def _run_plan(
    plan_id: str,
    bars: list[dict],
    actions: list[dict],
    vintage_by_id: dict,
    bfi_by_date: dict,
    deriv_by_date: dict,
    taiex_by_date: dict,
) -> dict:
    cfg = PLANS[plan_id]
    dates = [r["date"] for r in bars]
    features = compute_r06b_features(bars, bfi_by_date, deriv_by_date, taiex_by_date)
    base_targets = compute_targets(bars, actions, vintage_by_id, 20)
    targets_v = [t if idx >= WARMUP_V else None for idx, t in enumerate(base_targets)]
    targets_r = compute_regime_targets(base_targets, features, vol_scaled=False)

    comp_rows = []
    fold_rows = []
    diag_rows = []
    v_pred_rows = []
    r_pred_rows = []

    primary_bundle: dict = {}

    for domain in ("economic", "price"):
        if plan_id == "CRE_LONG_6F":
            role = "PRIMARY_CONFIRMATORY" if domain == "economic" else "PRICE_CONTROL"
        else:
            role = (
                "CONTINUITY_CONTROL"
                if domain == "economic"
                else "CONTINUITY_PRICE_CONTROL"
            )

        # ---- Track V (WARMUP_V = 60, DC1 18:00) ----
        risk_key = "economic_risk" if domain == "economic" else "price_risk"
        v_target_id = "economic_open_risk" if domain == "economic" else "open_risk"
        v_fold_masks = _build_fold_masks_with_cutoff(
            bars, targets_v, cfg["train_start"], cfg["folds"], domain
        )
        v_preds_fold = {m: [] for m in TRACK_V_MODELS}
        v_loss_fold = {m: [] for m in TRACK_V_MODELS}
        v_actuals_fold = []
        v_val_idxs_fold = []
        v_fold_meta = []
        v_solver_meta = {m: [] for m in TRACK_V_MODELS}
        v_weights_log = {m: [] for m in TRACK_V_MODELS if m != "VB0"}

        for (
            fold_idx,
            val_begin,
            val_end,
            cutoff_idx,
            train_idxs,
            val_idxs,
        ) in v_fold_masks:
            tr_y = [targets_v[i][risk_key] for i in train_idxs]
            va_y = [targets_v[i][risk_key] for i in val_idxs]
            v_actuals_fold.append(va_y)
            v_val_idxs_fold.append(val_idxs)
            v_fold_meta.append(
                (fold_idx, val_begin, val_end, len(train_idxs), len(val_idxs))
            )
            for m, spec in TRACK_V_MODELS.items():
                kind = spec["kind"]
                keys = spec["keys"]
                if kind == "mean":
                    mean_v = max(sum(tr_y) / len(tr_y), PRED_FLOOR)
                    preds = [mean_v] * len(va_y)
                    v_solver_meta[m].append({"n_eff": float(len(train_idxs))})
                elif kind == "nnls":
                    tr_x = [[1.0, *(features[i][k] for k in keys)] for i in train_idxs]
                    va_x = [[1.0, *(features[i][k] for k in keys)] for i in val_idxs]
                    coef = fit_nnls_scaled_r06(tr_x, tr_y)
                    preds = predict_linear(va_x, coef, floor=PRED_FLOOR)
                    v_weights_log[m].append(
                        {
                            "fold": fold_idx,
                            "intercept": coef[0],
                            **{k: coef[j + 1] for j, k in enumerate(keys)},
                        }
                    )
                    v_solver_meta[m].append({"n_eff": float(len(train_idxs))})
                else:
                    tr_w, n_eff = compute_sample_weights(train_idxs, cutoff_idx, None)
                    alpha, used_fb, fb_reason = select_alpha_track_v(
                        train_idxs,
                        features,
                        targets_v,
                        keys,
                        dates,
                        cfg["train_start"],
                        domain,
                        risk_key,
                        None,
                    )
                    tr_x = [[features[i][k] for k in keys] for i in train_idxs]
                    va_x = [[features[i][k] for k in keys] for i in val_idxs]
                    model = fit_qlike_glm(tr_x, tr_y, tr_w, alpha)
                    preds = predict_qlike_glm(model, va_x)
                    v_weights_log[m].append(
                        {
                            "fold": fold_idx,
                            "alpha": alpha,
                            "used_fallback": used_fb,
                            "fallback_reason": fb_reason,
                            "n_eff": round(n_eff, 2),
                            "intercept_b": round(model["b"], 8),
                            **{k: round(model["w"][j], 8) for j, k in enumerate(keys)},
                        }
                    )
                    v_solver_meta[m].append(
                        {
                            "n_eff": n_eff,
                            "alpha": alpha,
                            "used_fallback": used_fb,
                            "fallback_reason": fb_reason,
                            "iterations": model["iterations"],
                            "max_grad": model["max_grad"],
                        }
                    )

                losses = [
                    qlike_loss_monotonic(p, y) for p, y in zip(preds, va_y, strict=True)
                ]
                v_preds_fold[m].append(preds)
                v_loss_fold[m].append(losses)
                for idx, p, y, lv in zip(val_idxs, preds, va_y, losses, strict=True):
                    tgt = targets_v[idx]
                    v_pred_rows.append(
                        {
                            "plan_id": plan_id,
                            "comparison_role": role,
                            "track": "V",
                            "domain": domain,
                            "horizon": 20,
                            "target_id": v_target_id,
                            "fold": fold_idx,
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

        # ---- Track R (WARMUP_R = 120, expanding no-decay, DC1 18:00) ----
        r_target_id = "T_REGIME_H20" if domain == "economic" else "T_REGIME_H20_PRICE"
        r_cls_key = "economic_class" if domain == "economic" else "price_class"
        r_fold_masks = _build_fold_masks_with_cutoff(
            bars, targets_r, cfg["train_start"], cfg["folds"], domain
        )
        r_actuals_fold = [
            [targets_r[i][r_cls_key] for i in val_idxs]
            for _, _, _, _, _, val_idxs in r_fold_masks
        ]
        r_val_idxs_fold = [val_idxs for _, _, _, _, _, val_idxs in r_fold_masks]
        r_fold_meta = [
            (fold_idx, val_begin, val_end, len(train_idxs), len(val_idxs))
            for fold_idx, val_begin, val_end, _, train_idxs, val_idxs in r_fold_masks
        ]

        r_res: dict[str, dict] = {}
        r_res["RB_FREQ"] = _eval_freq_baseline_folds(targets_r, r_fold_masks, domain)
        for m, spec in TRACK_R_MODELS.items():
            if spec["kind"] == "softmax":
                r_res[m] = _eval_softmax_model_folds(
                    bars=bars,
                    targets=targets_r,
                    features=features,
                    fold_masks=r_fold_masks,
                    train_start=cfg["train_start"],
                    domain=domain,
                    keys=spec["keys"],
                )

        for m in TRACK_R_MODELS:
            for fold_idx, (_, _, _, _, _, val_idxs) in enumerate(r_fold_masks, 1):
                probs = r_res[m]["probs_fold"][fold_idx - 1]
                va_y = r_actuals_fold[fold_idx - 1]
                mbs = r_res[m]["mbs_fold"][fold_idx - 1]
                nll = r_res[m]["nll_fold"][fold_idx - 1]
                for idx, p, y, ml, nl in zip(
                    val_idxs, probs, va_y, mbs, nll, strict=True
                ):
                    tgt = targets_r[idx]
                    r_pred_rows.append(
                        {
                            "plan_id": plan_id,
                            "comparison_role": role,
                            "track": "R",
                            "domain": domain,
                            "horizon": 20,
                            "target_id": r_target_id,
                            "fold": fold_idx,
                            "anchor_date": tgt["anchor_date"],
                            "entry_date": tgt["entry_date"],
                            "exit_date": tgt["exit_date"],
                            "model_id": m,
                            "p_flat": round(p[0], 10),
                            "p_bear": round(p[1], 10),
                            "p_bull": round(p[2], 10),
                            "predicted_class": classify(p),
                            "actual_class": y,
                            "mbs_loss": round(ml, 12),
                            "nll_loss": round(nl, 12),
                            "evidence_tier": EVIDENCE_TIER,
                            "strict_pit_certified": False,
                        }
                    )

        # ---- 4 Orthogonal Primary/Control Comparisons ----
        for cid, track, cand, ctrl in (
            ("R6B-V1", "V", "QLIKE_HAR_CC+IV", "QLIKE_HAR_CC"),
            ("R6B-V2", "V", "VMX+IV_SQ", "VMX"),
            ("R6B-R1", "R", "REGIME_FLOW", "RB_FREQ"),
            ("R6B-R2", "R", "REGIME_DERIV", "RB_FREQ"),
        ):
            if track == "V":
                c_row, f_rows = _summarize_comparison(
                    plan_id=plan_id,
                    role=role,
                    track="V",
                    domain=domain,
                    horizon=20,
                    target_id=v_target_id,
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
                    cand_solver_meta=v_solver_meta[cand],
                )
            else:
                c_row, f_rows = _summarize_comparison(
                    plan_id=plan_id,
                    role=role,
                    track="R",
                    domain=domain,
                    horizon=20,
                    target_id=r_target_id,
                    cid=cid,
                    cand=cand,
                    ctrl=ctrl,
                    metric_kind="mbss",
                    threshold=MBSS_THRESHOLD,
                    block_main=60,
                    block_sens=(40, 80),
                    cand_folds=r_res[cand]["mbs_fold"],
                    ctrl_folds=r_res[ctrl]["mbs_fold"],
                    fold_meta=r_fold_meta,
                    cand_solver_meta=r_res[cand]["solver_meta"],
                )
            comp_rows.append(c_row)
            fold_rows.extend(f_rows)

        # ---- Decision Diagnostics (Within-Fold AND Pooled; unrounded mean_fold_ic) ----
        flat_va_risk = [y for fl in v_actuals_fold for y in fl]
        for m in TRACK_V_MODELS:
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
        for m in TRACK_R_MODELS:
            flat_pr = [p for fl in r_res[m]["probs_fold"] for p in fl]
            cm = multiclass_classification_metrics(flat_va_cls, flat_pr)
            fold_bacs = []
            for pf, yf in zip(r_res[m]["probs_fold"], r_actuals_fold, strict=True):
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

        # ---- Primary Plan Supplementary Diagnostics & Ablations ----
        if plan_id == "CRE_LONG_6F" and domain == "economic":
            supp_list = [
                _quick_supp_summary(
                    "DIAG-V-QLIKE-IV-VS-VMX",
                    "V",
                    "QLIKE_HAR_CC+IV",
                    "VMX",
                    "qlike_gain",
                    v_loss_fold["QLIKE_HAR_CC+IV"],
                    v_loss_fold["VMX"],
                ),
                _quick_supp_summary(
                    "DIAG-V-QLIKE-IV-VS-VB0",
                    "V",
                    "QLIKE_HAR_CC+IV",
                    "VB0",
                    "qlike_gain",
                    v_loss_fold["QLIKE_HAR_CC+IV"],
                    v_loss_fold["VB0"],
                ),
                _quick_supp_summary(
                    "DIAG-V-VMX-IV-VS-VB0",
                    "V",
                    "VMX+IV_SQ",
                    "VB0",
                    "qlike_gain",
                    v_loss_fold["VMX+IV_SQ"],
                    v_loss_fold["VB0"],
                ),
                _quick_supp_summary(
                    "DIAG-R-ORTHO-ALL-VS-FREQ",
                    "R",
                    "REGIME_ORTHO_ALL",
                    "RB_FREQ",
                    "mbss",
                    r_res["REGIME_ORTHO_ALL"]["mbs_fold"],
                    r_res["RB_FREQ"]["mbs_fold"],
                ),
                _quick_supp_summary(
                    "DIAG-R-ORTHO-ALL-VS-FLOW",
                    "R",
                    "REGIME_ORTHO_ALL",
                    "REGIME_FLOW",
                    "mbss",
                    r_res["REGIME_ORTHO_ALL"]["mbs_fold"],
                    r_res["REGIME_FLOW"]["mbs_fold"],
                ),
                _quick_supp_summary(
                    "DIAG-R-ORTHO-ALL-VS-DERIV",
                    "R",
                    "REGIME_ORTHO_ALL",
                    "REGIME_DERIV",
                    "mbss",
                    r_res["REGIME_ORTHO_ALL"]["mbs_fold"],
                    r_res["REGIME_DERIV"]["mbs_fold"],
                ),
                _quick_supp_summary(
                    "DIAG-R-ORTHO-ALL-VS-R07",
                    "R",
                    "REGIME_ORTHO_ALL",
                    "REGIME_SOFTMAX_EXP",
                    "mbss",
                    r_res["REGIME_ORTHO_ALL"]["mbs_fold"],
                    r_res["REGIME_SOFTMAX_EXP"]["mbs_fold"],
                ),
                _quick_supp_summary(
                    "DIAG-R-FLOW-VS-R07",
                    "R",
                    "REGIME_FLOW",
                    "REGIME_SOFTMAX_EXP",
                    "mbss",
                    r_res["REGIME_FLOW"]["mbs_fold"],
                    r_res["REGIME_SOFTMAX_EXP"]["mbs_fold"],
                ),
                _quick_supp_summary(
                    "DIAG-R-DERIV-VS-R07",
                    "R",
                    "REGIME_DERIV",
                    "REGIME_SOFTMAX_EXP",
                    "mbss",
                    r_res["REGIME_DERIV"]["mbs_fold"],
                    r_res["REGIME_SOFTMAX_EXP"]["mbs_fold"],
                ),
            ]

            # Additional pre-registered sensitivity ablations on CRE_LONG_6F economic
            dc2_flow = _eval_softmax_model_folds(
                bars=bars,
                targets=targets_r,
                features=features,
                fold_masks=r_fold_masks,
                train_start=cfg["train_start"],
                domain="economic",
                keys=("FOREIGN_OFI_5_T0", "FOREIGN_OFI_20_T0", "TRUST_OFI_20_T0"),
            )
            dc2_ortho = _eval_softmax_model_folds(
                bars=bars,
                targets=targets_r,
                features=features,
                fold_masks=r_fold_masks,
                train_start=cfg["train_start"],
                domain="economic",
                keys=(
                    "FOREIGN_OFI_5_T0",
                    "FOREIGN_OFI_20_T0",
                    "TRUST_OFI_20_T0",
                    "LOG_TXO_PC_OI_5",
                    "IV_RV_LOG_SPREAD",
                ),
            )
            deriv_monthly_oi = _eval_softmax_model_folds(
                bars=bars,
                targets=targets_r,
                features=features,
                fold_masks=r_fold_masks,
                train_start=cfg["train_start"],
                domain="economic",
                keys=("LOG_TXO_PC_OI_5_MONTHLY", "IV_RV_LOG_SPREAD"),
            )
            deriv_taiex_vrp = _eval_softmax_model_folds(
                bars=bars,
                targets=targets_r,
                features=features,
                fold_masks=r_fold_masks,
                train_start=cfg["train_start"],
                domain="economic",
                keys=("LOG_TXO_PC_OI_5", "IV_RV_LOG_SPREAD_TAIEX"),
            )
            dealer_ofi = _eval_softmax_model_folds(
                bars=bars,
                targets=targets_r,
                features=features,
                fold_masks=r_fold_masks,
                train_start=cfg["train_start"],
                domain="economic",
                keys=("DEALER_SELF_OFI_20", "DEALER_HEDGE_OFI_20"),
            )
            legacy_domestic = _eval_softmax_model_folds(
                bars=bars,
                targets=targets_r,
                features=features,
                fold_masks=r_fold_masks,
                train_start=cfg["train_start"],
                domain="economic",
                keys=("FOREIGN_OFI_5", "FOREIGN_OFI_20", "DOMESTIC_OFI_20"),
            )

            # WARMUP_R = 60 sensitivity (M1)
            targets_r60 = _compute_regime_targets_w60(base_targets, features)
            r60_masks = _build_fold_masks_with_cutoff(
                bars, targets_r60, cfg["train_start"], cfg["folds"], "economic"
            )
            r60_freq = _eval_freq_baseline_folds(targets_r60, r60_masks, "economic")
            r60_flow = _eval_softmax_model_folds(
                bars=bars,
                targets=targets_r60,
                features=features,
                fold_masks=r60_masks,
                train_start=cfg["train_start"],
                domain="economic",
                keys=TRACK_R_MODELS["REGIME_FLOW"]["keys"],
            )
            r60_deriv = _eval_softmax_model_folds(
                bars=bars,
                targets=targets_r60,
                features=features,
                fold_masks=r60_masks,
                train_start=cfg["train_start"],
                domain="economic",
                keys=TRACK_R_MODELS["REGIME_DERIV"]["keys"],
            )

            # VOLBAND sensitivity
            vol_targets_full = compute_regime_targets(
                base_targets, features, vol_scaled=True
            )
            vol_targets = [
                t if idx >= WARMUP_R else None for idx, t in enumerate(vol_targets_full)
            ]
            vol_masks = _build_fold_masks_with_cutoff(
                bars, vol_targets, cfg["train_start"], cfg["folds"], "economic"
            )
            vol_freq = _eval_freq_baseline_folds(vol_targets, vol_masks, "economic")
            vol_flow = _eval_softmax_model_folds(
                bars=bars,
                targets=vol_targets,
                features=features,
                fold_masks=vol_masks,
                train_start=cfg["train_start"],
                domain="economic",
                keys=TRACK_R_MODELS["REGIME_FLOW"]["keys"],
            )
            vol_deriv = _eval_softmax_model_folds(
                bars=bars,
                targets=vol_targets,
                features=features,
                fold_masks=vol_masks,
                train_start=cfg["train_start"],
                domain="economic",
                keys=TRACK_R_MODELS["REGIME_DERIV"]["keys"],
            )

            sensitivity_ablations = {
                "DIAG-R-DC2-SAMEDAY-FLOW-VS-FREQ": _quick_supp_summary(
                    "DIAG-R-DC2-SAMEDAY-FLOW-VS-FREQ",
                    "R",
                    "REGIME_FLOW_DC2_T0",
                    "RB_FREQ",
                    "mbss",
                    dc2_flow["mbs_fold"],
                    r_res["RB_FREQ"]["mbs_fold"],
                ),
                "DIAG-R-DC2-SAMEDAY-ORTHO-VS-FREQ": _quick_supp_summary(
                    "DIAG-R-DC2-SAMEDAY-ORTHO-VS-FREQ",
                    "R",
                    "REGIME_ORTHO_ALL_DC2_T0",
                    "RB_FREQ",
                    "mbss",
                    dc2_ortho["mbs_fold"],
                    r_res["RB_FREQ"]["mbs_fold"],
                ),
                "DIAG-R-DERIV-MONTHLY-OI-VS-FREQ": _quick_supp_summary(
                    "DIAG-R-DERIV-MONTHLY-OI-VS-FREQ",
                    "R",
                    "REGIME_DERIV_MONTHLY_OI",
                    "RB_FREQ",
                    "mbss",
                    deriv_monthly_oi["mbs_fold"],
                    r_res["RB_FREQ"]["mbs_fold"],
                ),
                "DIAG-R-DERIV-TAIEX-VRP-VS-FREQ": _quick_supp_summary(
                    "DIAG-R-DERIV-TAIEX-VRP-VS-FREQ",
                    "R",
                    "REGIME_DERIV_TAIEX_VRP",
                    "RB_FREQ",
                    "mbss",
                    deriv_taiex_vrp["mbs_fold"],
                    r_res["RB_FREQ"]["mbs_fold"],
                ),
                "DIAG-R-DEALER-OFI-VS-FREQ": _quick_supp_summary(
                    "DIAG-R-DEALER-OFI-VS-FREQ",
                    "R",
                    "REGIME_DEALER_OFI",
                    "RB_FREQ",
                    "mbss",
                    dealer_ofi["mbs_fold"],
                    r_res["RB_FREQ"]["mbs_fold"],
                ),
                "DIAG-R-LEGACY-DOMESTIC-OFI-VS-FREQ": _quick_supp_summary(
                    "DIAG-R-LEGACY-DOMESTIC-OFI-VS-FREQ",
                    "R",
                    "REGIME_FLOW_LEGACY_DOMESTIC",
                    "RB_FREQ",
                    "mbss",
                    legacy_domestic["mbs_fold"],
                    r_res["RB_FREQ"]["mbs_fold"],
                ),
                "DIAG-R-WARMUP60-FLOW-VS-FREQ": _quick_supp_summary(
                    "DIAG-R-WARMUP60-FLOW-VS-FREQ",
                    "R",
                    "REGIME_FLOW_W60",
                    "RB_FREQ_W60",
                    "mbss",
                    r60_flow["mbs_fold"],
                    r60_freq["mbs_fold"],
                ),
                "DIAG-R-WARMUP60-DERIV-VS-FREQ": _quick_supp_summary(
                    "DIAG-R-WARMUP60-DERIV-VS-FREQ",
                    "R",
                    "REGIME_DERIV_W60",
                    "RB_FREQ_W60",
                    "mbss",
                    r60_deriv["mbs_fold"],
                    r60_freq["mbs_fold"],
                ),
                "DIAG-VOLBAND-FLOW-VS-FREQ": _quick_supp_summary(
                    "DIAG-VOLBAND-FLOW-VS-FREQ",
                    "R",
                    "REGIME_FLOW_VOLBAND",
                    "RB_FREQ_VOLBAND",
                    "mbss",
                    vol_flow["mbs_fold"],
                    vol_freq["mbs_fold"],
                ),
                "DIAG-VOLBAND-DERIV-VS-FREQ": _quick_supp_summary(
                    "DIAG-VOLBAND-DERIV-VS-FREQ",
                    "R",
                    "REGIME_DERIV_VOLBAND",
                    "RB_FREQ_VOLBAND",
                    "mbss",
                    vol_deriv["mbs_fold"],
                    vol_freq["mbs_fold"],
                ),
            }

            ex_div_sens = {
                "R6B-V1": _ex_div_window_sensitivity(
                    bars,
                    actions,
                    v_val_idxs_fold,
                    v_loss_fold["QLIKE_HAR_CC+IV"],
                    v_loss_fold["QLIKE_HAR_CC"],
                    "qlike_gain",
                ),
                "R6B-V2": _ex_div_window_sensitivity(
                    bars,
                    actions,
                    v_val_idxs_fold,
                    v_loss_fold["VMX+IV_SQ"],
                    v_loss_fold["VMX"],
                    "qlike_gain",
                ),
                "R6B-R1": _ex_div_window_sensitivity(
                    bars,
                    actions,
                    r_val_idxs_fold,
                    r_res["REGIME_FLOW"]["mbs_fold"],
                    r_res["RB_FREQ"]["mbs_fold"],
                    "mbss",
                ),
                "R6B-R2": _ex_div_window_sensitivity(
                    bars,
                    actions,
                    r_val_idxs_fold,
                    r_res["REGIME_DERIV"]["mbs_fold"],
                    r_res["RB_FREQ"]["mbs_fold"],
                    "mbss",
                ),
                "DIAG-R-ORTHO-ALL-VS-FREQ": _ex_div_window_sensitivity(
                    bars,
                    actions,
                    r_val_idxs_fold,
                    r_res["REGIME_ORTHO_ALL"]["mbs_fold"],
                    r_res["RB_FREQ"]["mbs_fold"],
                    "mbss",
                ),
            }

            bear_counts = {}
            for m in TRACK_R_MODELS:
                flat_pr = [p for fl in r_res[m]["probs_fold"] for p in fl]
                cm = multiclass_classification_metrics(flat_va_cls, flat_pr)
                bear_counts[m] = {
                    "bear_predicted": cm["per_class"]["BEAR"]["predicted"],
                    "bear_actual": cm["per_class"]["BEAR"]["actual"],
                    "bear_recall": cm["per_class"]["BEAR"]["recall"],
                    "bear_precision": cm["per_class"]["BEAR"]["precision"],
                }

            primary_bundle = {
                "supplementary_comparisons": supp_list,
                "sensitivity_ablations": sensitivity_ablations,
                "ex_div_sensitivity": ex_div_sens,
                "bear_detection_summary": bear_counts,
                "fitted_weights": {
                    "track_v": v_weights_log,
                    "track_r": {
                        m: r_res[m]["weights_log"]
                        for m in TRACK_R_MODELS
                        if m != "RB_FREQ"
                    },
                },
            }

    return {
        "comp_rows": comp_rows,
        "fold_rows": fold_rows,
        "diag_rows": diag_rows,
        "v_pred_rows": v_pred_rows,
        "r_pred_rows": r_pred_rows,
        "primary_bundle": primary_bundle,
    }


def run(output: Path, archive_dir: Path = R06B_ARCHIVE) -> dict:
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

    taiex_by_date, _ = verify_taiex_panel(cre_long_bars, core_bars)
    ext = verify_r06b_panels(cre_long_bars, taiex_by_date, archive_dir=archive_dir)

    all_comp = []
    all_fold = []
    all_diag = []
    all_v_pred = []
    all_r_pred = []
    primary_bundle = None

    for plan_id, bars, actions in (
        ("CRE_LONG_6F", cre_long_bars, cre_actions),
        ("LEGACY_CORE_4F", core_bars, core_actions),
    ):
        res = _run_plan(
            plan_id,
            bars,
            actions,
            vintage_by_id,
            ext["bfi_by_date"],
            ext["deriv_by_date"],
            taiex_by_date,
        )
        all_comp.extend(res["comp_rows"])
        all_fold.extend(res["fold_rows"])
        all_diag.extend(res["diag_rows"])
        all_v_pred.extend(res["v_pred_rows"])
        all_r_pred.extend(res["r_pred_rows"])
        if plan_id == "CRE_LONG_6F":
            primary_bundle = res["primary_bundle"]

    primary_only = [
        r for r in all_comp if r["comparison_role"] == "PRIMARY_CONFIRMATORY"
    ]
    control_only = [
        r for r in all_comp if r["comparison_role"] != "PRIMARY_CONFIRMATORY"
    ]
    by_cid = {r["comparison_id"]: r for r in primary_only}
    diag_qlike_iv_vs_vmx = next(
        x
        for x in primary_bundle["supplementary_comparisons"]
        if x["comparison_id"] == "DIAG-V-QLIKE-IV-VS-VMX"
    )

    directional_kill_switch = not (
        by_cid["R6B-R1"]["formal_pass"] or by_cid["R6B-R2"]["formal_pass"]
    )
    volatility_external_closed = not (
        by_cid["R6B-V2"]["formal_pass"]
        or (
            by_cid["R6B-V1"]["formal_pass"]
            and diag_qlike_iv_vs_vmx["point_estimate"] > 0.0
        )
    )

    summary = {
        "r06b_id": "R06B-Orthogonal-Taiwan-Internals-v1.1",
        "adr_reference": "decisions/ADR-041.md",
        "design_reference": "research/r06b-design-proposal.md",
        "owner_decisions": {
            "R6B-Q1": "A (dual-source BFI82U + TAIFEX TX/TXO annual ZIPs; FAMILY_SIZE=4)",
            "R6B-Q2": "A (DC1 18:00 unchanged; BFI82U strict t-1 lag; TX/TXO same-day t)",
            "R6B-Q3": "A (sealed at ../owner/research-archives/r06b-v1.0/ with SHA256SUMS)",
            "R6B-Q4": "A (truncated 2018-06-05+ futures institutional OI excluded)",
        },
        "evidence_tier": EVIDENCE_TIER,
        "strict_pit_certified": False,
        "frozen_dataset_admission_matrix_sha256": frozen_matrix_sha,
        "frozen_dataset_admission_matrix_unchanged": True,
        "new_strict_pit_observations": 0,
        "decision_contract": "DC1 (18:00 Asia/Taipei; BFI82U t-1 lagged)",
        "warmup": {"track_v": WARMUP_V, "track_r": WARMUP_R},
        "solver_constants": {
            "pred_floor": PRED_FLOOR,
            "target_floor": TARGET_FLOOR,
            "log_floor": LOG_FLOOR,
            "prob_clip": PROB_CLIP,
            "qlike_alphas": list(QLIKE_ALPHAS),
            "qlike_fallback_alpha": QLIKE_FALLBACK_ALPHA,
            "softmax_alphas": list(SOFTMAX_ALPHAS),
            "softmax_fallback_alpha": SOFTMAX_FALLBACK_ALPHA,
        },
        "bootstrap": {
            "seed": BOOTSTRAP_SEED,
            "draws": BOOTSTRAP_DRAWS,
            "family_size": FAMILY_SIZE,
            "bonferroni_ci_level": "98.75%",
            "block_main": 60,
            "block_sensitivity": [40, 80],
        },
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
        "external_panel_verification": ext["verification"],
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
            for r in primary_only
        ],
        "supplementary_comparisons_cre_long_economic": primary_bundle[
            "supplementary_comparisons"
        ],
        "sensitivity_ablations_cre_long_economic": primary_bundle[
            "sensitivity_ablations"
        ],
        "ex_div_sensitivity_cre_long_economic": primary_bundle["ex_div_sensitivity"],
        "bear_detection_summary_cre_long_economic": primary_bundle[
            "bear_detection_summary"
        ],
        "fitted_weights_cre_long_economic": primary_bundle["fitted_weights"],
        "any_primary_formal_pass": any(r["formal_pass"] for r in primary_only),
        "any_control_formal_pass": any(r["formal_pass"] for r in control_only),
        "directional_kill_switch_triggered": directional_kill_switch,
        "volatility_external_search_closed": volatility_external_closed,
        "r06b_authorized": True,
        "r07b_authorized": False,
        "e09_holdout_untouched": True,
    }

    output.mkdir(parents=True, exist_ok=True)
    _write_csv(output, "r06b-primary-comparisons.csv", all_comp)
    _write_csv(output, "r06b-fold-breakdown.csv", all_fold)
    _write_csv(output, "r06b-decision-diagnostics.csv", all_diag)
    _write_csv_gz(output, "r06b-track-v-predictions.csv.gz", all_v_pred)
    _write_csv_gz(output, "r06b-track-r-predictions.csv.gz", all_r_pred)
    (output / "r06b-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        raise SystemExit("Usage: python -m scripts.r06b_external <output_dir>")
    run(Path(args[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
