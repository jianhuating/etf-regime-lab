"""R04 Temporal Evidence Contract Amendment (ADR-032): CRE verification and replay."""

import csv
import hashlib
import itertools
import json
import math
from datetime import date, datetime
from pathlib import Path

from scripts.r04_pit import TZ, compatible, decision, greedy_windows, local_at

ROOT = Path.cwd().parent
PRIOR_R03A = ROOT / "owner/benchmark/r03a-v1.0"
PRIOR_R04A = ROOT / "owner/benchmark/r04-stage-a-v1.0"
CORE_DIR = ROOT / "owner/data/0050-m3b-v1"
FROZEN_ADMISSION_MATRIX = Path("config/r04a/dataset-admission-matrix.csv")
EXPECTED_ADMISSION_MATRIX_SHA256 = (
    "9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066"
)

EVIDENCE_TIER = "CRE_DEVELOPMENT_ONLY"
ALLOWED_CRE_PRICE_FIELDS = ("open", "high", "low", "close")
DIVIDEND_FEATURE_TOKENS = (
    "dividend",
    "cash_final_amount",
    "yield_estimate",
    "ex_dividend",
)
CRE_LONG_START = "2015-05-04"
CORE_START = "2018-01-02"
STITCH_LEFT = "2017-12-29"
STITCH_RIGHT = "2018-01-02"
MAX_STITCH_GAP_RATIO = 0.10


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sha256sums(folder):
    for line in (folder / "SHA256SUMS").read_text().splitlines():
        expected, rel = line.split(maxsplit=1)
        if sha256_file(folder / rel) != expected:
            raise ValueError(f"archive integrity failure: {folder / rel}")


def verify_frozen_admission_matrix(matrix_path=FROZEN_ADMISSION_MATRIX):
    actual = sha256_file(matrix_path)
    if actual != EXPECTED_ADMISSION_MATRIX_SHA256:
        raise ValueError(
            f"frozen dataset-admission-matrix.csv modified: {actual} != "
            f"{EXPECTED_ADMISSION_MATRIX_SHA256}"
        )
    return actual


def read_csv(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def write_csv(output, name, data):
    records = list(data)
    columns = list(dict.fromkeys(k for r in records for k in r))
    with (output / name).open("x", newline="") as f:
        writer = csv.DictWriter(f, columns)
        writer.writeheader()
        writer.writerows(records)


def write_json(output, name, payload):
    (output / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def check_cre1_session_finality(
    contract,
    *,
    legacy_h5_control=False,
    uses_indicative_quote=False,
    backdates_post2020_rule=False,
):
    reasons = []
    if uses_indicative_quote:
        reasons.append("pre_close_indicative_quote_prohibited")
    if backdates_post2020_rule:
        reasons.append("backdated_continuous_matching_rule_prohibited")
    if not (contract == "DC1" or (contract == "DC0" and legacy_h5_control)):
        reasons.append(f"unsupported_cre_primary_contract:{contract}")
    return not reasons, reasons


def check_cre2_calendar_and_warmup(
    bars,
    reconciliation_by_date,
    *,
    min_allowed_date=CRE_LONG_START,
    legacy_core_start=CORE_START,
    warmup_borrow_before_min=False,
):
    reasons = []
    if not bars:
        return False, "EMPTY", ["empty_bars"]
    if warmup_borrow_before_min:
        reasons.append("warmup_borrows_excluded_prefix")

    dates = [r["date"] for r in bars]
    if any(b <= a for a, b in itertools.pairwise(dates)):
        reasons.append("non_monotonic_or_duplicate_dates")
    if min_allowed_date and any(d < min_allowed_date for d in dates):
        reasons.append(f"date_before_cre_boundary:{min_allowed_date}")

    pitx_count = sum(
        r.get("calendar_status") != "TRADABLE_VALID" or r.get("market_status") != "OPEN"
        for r in bars
    )
    if pitx_count:
        reasons.append(f"calendar_or_pitx_invalid:{pitx_count}")

    pre_core = [r["date"] for r in bars if r["date"] < legacy_core_start]
    in_core = [r["date"] for r in bars if r["date"] >= legacy_core_start]
    vendor_only = 0
    unreconciled_ext = 0
    for d in pre_core:
        statuses = reconciliation_by_date.get(d)
        if not statuses or any(f not in statuses for f in ALLOWED_CRE_PRICE_FIELDS):
            unreconciled_ext += 1
        elif any(statuses[f] != "EXACT_MATCH" for f in ALLOWED_CRE_PRICE_FIELDS):
            if any(statuses[f] == "VENDOR_ONLY" for f in ALLOWED_CRE_PRICE_FIELDS):
                vendor_only += 1
            else:
                unreconciled_ext += 1
    if vendor_only:
        reasons.append(f"extension_vendor_only_present:{vendor_only}")
    if unreconciled_ext:
        reasons.append(f"extension_unreconciled_present:{unreconciled_ext}")

    if pre_core and in_core:
        provenance = "HYBRID_TWSE_EXACT_2015_2017_PLUS_LEGACY_CORE_2018_2024"
    elif in_core:
        provenance = "LEGACY_CORE_VENDOR_OHLC_UNRECONCILED"
    elif vendor_only or unreconciled_ext or pitx_count:
        provenance = "PARTIAL_TWSE_OVERLAP_WITH_GAPS_AND_VENDOR_ONLY"
    else:
        provenance = "TWSE_OFFICIAL_PRIMARY_EXACT_MATCH"
    return not reasons, provenance, reasons


def check_cre3_price_and_stitch(bars, *, series_basis="P0", expect_stitch=False):
    reasons = []
    if series_basis == "P2":
        reasons.append("p2_economic_index_audit_only")
    elif series_basis not in ("P0", "P1"):
        reasons.append(f"unsupported_series_basis:{series_basis}")

    for r in bars:
        try:
            o = float(r["open"])
            h = float(r["high"])
            low = float(r["low"])
            c = float(r["close"])
        except (KeyError, TypeError, ValueError):
            reasons.append(f"non_numeric_ohlc:{r.get('date', '?')}")
            break
        if (
            not all(math.isfinite(x) for x in (o, h, low, c))
            or low <= 0
            or low > min(o, c)
            or h < max(o, c)
        ):
            reasons.append(f"ohlc_geometry_invalid:{r['date']}")
            break

    stitch_info = {"checked": expect_stitch, "valid": not expect_stitch}
    if expect_stitch:
        idx_map = {r["date"]: i for i, r in enumerate(bars)}
        left_idx = idx_map.get(STITCH_LEFT)
        right_idx = idx_map.get(STITCH_RIGHT)
        if left_idx is None or right_idx is None or right_idx != left_idx + 1:
            reasons.append("stitch_boundary_missing_or_non_adjacent")
            stitch_info["valid"] = False
        else:
            left_close = float(bars[left_idx]["close"])
            right_open = float(bars[right_idx]["open"])
            rel_gap = abs(right_open / left_close - 1.0)
            stitch_info = {
                "checked": True,
                "left_date": STITCH_LEFT,
                "right_date": STITCH_RIGHT,
                "left_close": left_close,
                "right_open": right_open,
                "relative_open_vs_prev_close": round(rel_gap, 6),
                "valid": rel_gap <= MAX_STITCH_GAP_RATIO,
            }
            if rel_gap > MAX_STITCH_GAP_RATIO:
                reasons.append(f"stitch_scale_discontinuity:{rel_gap:.6f}")
    return not reasons, stitch_info, reasons


def check_cre4_field_isolation(feature_fields):
    reasons = []
    if not feature_fields:
        return False, ["empty_feature_fields"]
    for f in feature_fields:
        low_f = f.lower()
        if low_f == "volume":
            reasons.append("volume_excluded_from_cre_primary_features")
        elif "p2" in low_f:
            reasons.append("p2_audit_only_excluded_from_features")
        elif any(tok in low_f for tok in DIVIDEND_FEATURE_TOKENS):
            reasons.append(f"dividend_feature_prohibited:{f}")
        elif f not in ALLOWED_CRE_PRICE_FIELDS:
            reasons.append(f"unapproved_cre_feature:{f}")
    return not reasons, reasons


def parse_t3_timestamp(raw_ts):
    if not raw_ts or "T" not in raw_ts:
        return None
    try:
        parsed = datetime.fromisoformat(raw_ts)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(TZ)


def resolve_event_availability(raw_timestamp, precision, decision_clocks):
    """Enforce DC1 boundary: T3 <= C(t) inclusive; > C(t) or T2/no-tz defers to next day."""
    if precision not in ("T2", "T3") or not raw_timestamp:
        return None
    try:
        day_part = date.fromisoformat(raw_timestamp[:10]).isoformat()
    except ValueError:
        return None
    ordered = sorted(decision_clocks)
    if precision == "T2" or "T" not in raw_timestamp:
        later = [d for d in ordered if d.astimezone(TZ).date().isoformat() > day_part]
        return later[0] if later else None
    parsed = parse_t3_timestamp(raw_timestamp)
    if parsed is None:
        later = [d for d in ordered if d.astimezone(TZ).date().isoformat() > day_part]
        return later[0] if later else None
    eligible = [d for d in ordered if parsed <= d]
    return eligible[0] if eligible else None


def economic_label_mature(observation_end_ts, event_availabilities, train_cutoff_ts):
    if observation_end_ts is None or train_cutoff_ts is None:
        return False, None
    if any(ts is None for ts in event_availabilities):
        return False, None
    mature_at = max([observation_end_ts, *event_availabilities])
    return mature_at <= train_cutoff_ts, mature_at


def check_cre5_corporate_actions(
    actions,
    vintage_by_id,
    feature_fields,
    *,
    c4_complete=False,
):
    reasons = []
    if not c4_complete:
        for f in feature_fields:
            if any(tok in f.lower() for tok in DIVIDEND_FEATURE_TOKENS):
                reasons.append("dividend_feature_prohibited_when_c4_incomplete")
                break
    if not actions:
        reasons.append("no_corporate_actions_verified")
    for act in actions:
        aid = act["action_id"]
        if act.get("C1") != "True" or act.get("C2") != "True":
            reasons.append(f"action_unreconciled_c1_c2:{aid}")
        if act.get("C3") != "True":
            reasons.append(f"action_missing_c3_timestamp:{aid}")
        ts = parse_t3_timestamp(vintage_by_id.get(aid, ""))
        if ts is None:
            reasons.append(f"action_invalid_t3_vintage:{aid}")
    return not reasons, reasons


def check_cre6_clock_and_execution_proxy(
    contract,
    anchor_day,
    next_day,
    calendar_valid,
    *,
    outcome_anchor="open",
):
    reasons = []
    cutoff = decision(contract, anchor_day, next_day, calendar_valid)
    if cutoff is None:
        return False, None, ["invalid_decision_clock_or_calendar"]
    if contract != "DC0" and outcome_anchor == "close":
        reasons.append("close_anchored_target_context_only_after_dc0")
    if outcome_anchor == "open":
        if not next_day:
            reasons.append("missing_next_eligible_session")
        elif not compatible(cutoff, local_at(next_day, "09:00")):
            reasons.append("cutoff_not_prior_to_next_open")
    return not reasons, cutoff, reasons


def build_cre_admission_tag(passed):
    return {
        "evidence_tier": EVIDENCE_TIER,
        "strict_pit_certified": False,
        "cre_admitted": bool(passed),
    }


def load_local_panels():
    reconciled = {}
    for r in read_csv(PRIOR_R03A / "ohlcv-reconciliation.csv"):
        if r["field"] in ALLOWED_CRE_PRICE_FIELDS:
            reconciled.setdefault(r["date"], {})[r["field"]] = r["comparison"]

    ext_bars = read_csv(PRIOR_R03A / "0050-r03a-extension-v1-bars.csv")
    core_bars = [
        r | {"calendar_status": "TRADABLE_VALID", "market_status": "OPEN"}
        for r in read_csv(CORE_DIR / "bars.csv")
    ]
    pre_2015_bars = [r for r in ext_bars if r["date"] < CRE_LONG_START]
    ext_2015_2017_bars = [r for r in ext_bars if r["date"] >= CRE_LONG_START]
    cre_long_bars = ext_2015_2017_bars + core_bars

    vintage_rows = read_csv(PRIOR_R04A / "inherited-corporate-vintage-evidence.csv")
    vintage_by_id = {r["action_id"]: r["available_at"] for r in vintage_rows}

    ext_actions = read_csv(PRIOR_R03A / "corporate-action-qualification.csv")
    core_actions = [
        {
            "action_id": f"0050-dividend-{r['effective_date']}",
            "effective_ex_date": r["effective_date"],
            "payment_date": r["payment_date"],
            "gross_cash": r["cash_per_share"],
            "C1": "True",
            "C2": "True",
            "C3": "True"
            if f"0050-dividend-{r['effective_date']}" in vintage_by_id
            else "False",
            "C4": "False",
        }
        for r in read_csv(CORE_DIR / "actions.csv")
        if r["type"] == "dividend"
    ]
    norm_ext_actions = [
        {
            "action_id": r["action_id"],
            "effective_ex_date": r["effective_ex_date"],
            "payment_date": r["payment_date_official"],
            "gross_cash": r["official_gross_cash_per_pre_ex_beneficiary_unit"],
            "C1": r["C1"],
            "C2": r["C2"],
            "C3": r["C3"],
            "C4": r["C4"],
        }
        for r in ext_actions
    ]
    all_actions = norm_ext_actions + core_actions
    return (
        reconciled,
        pre_2015_bars,
        core_bars,
        cre_long_bars,
        all_actions,
        vintage_by_id,
    )


def evaluate_subset(
    subset_id,
    bars,
    actions,
    reconciled,
    vintage_by_id,
    *,
    min_allowed_date,
    expect_stitch,
):
    c1_ok, c1_reasons = check_cre1_session_finality("DC1")
    c2_ok, provenance, c2_reasons = check_cre2_calendar_and_warmup(
        bars, reconciled, min_allowed_date=min_allowed_date
    )
    c3_ok, stitch, c3_reasons = check_cre3_price_and_stitch(
        bars, series_basis="P0", expect_stitch=expect_stitch
    )
    c4_ok, c4_reasons = check_cre4_field_isolation(ALLOWED_CRE_PRICE_FIELDS)
    c5_ok, c5_reasons = check_cre5_corporate_actions(
        actions, vintage_by_id, ALLOWED_CRE_PRICE_FIELDS, c4_complete=False
    )
    # Check CRE-6 on all valid non-terminal sessions
    c6_failures = 0
    for idx in range(len(bars) - 1):
        cur, nxt = bars[idx], bars[idx + 1]
        cur_valid = cur["calendar_status"] == "TRADABLE_VALID"
        nxt_day = nxt["date"] if nxt["calendar_status"] == "TRADABLE_VALID" else None
        ok, _, _ = check_cre6_clock_and_execution_proxy(
            "DC1", cur["date"], nxt_day, cur_valid, outcome_anchor="open"
        )
        if not ok:
            c6_failures += 1
    c6_ok = c6_failures == 0
    c6_reasons = [f"clock_proxy_failures:{c6_failures}"] if c6_failures else []

    price_ok = c1_ok and c2_ok and c3_ok and c4_ok and c6_ok
    econ_ok = price_ok and c5_ok
    price_reasons = c1_reasons + c2_reasons + c3_reasons + c4_reasons + c6_reasons
    econ_reasons = price_reasons + c5_reasons
    return {
        "subset_id": subset_id,
        "start_date": bars[0]["date"],
        "end_date": bars[-1]["date"],
        "sessions": len(bars),
        "provenance": provenance,
        "stitch": stitch,
        "price_ok": price_ok,
        "econ_ok": econ_ok,
        "price_reasons": price_reasons,
        "econ_reasons": econ_reasons,
        "dividends_count": len(actions),
        "dividends_c3_count": sum(a["C3"] == "True" for a in actions),
    }


def compute_fold_capacities(
    bars, actions, vintage_by_id, plan_name, train_start, folds
):
    """Compute exact L=60 open-to-open price & economic window capacities under DC1."""
    dates = [r["date"] for r in bars]
    n = len(dates)
    date_to_idx = {d: i for i, d in enumerate(dates)}

    event_ts = []
    for a in actions:
        if a["effective_ex_date"] in date_to_idx:
            ts = (
                parse_t3_timestamp(vintage_by_id.get(a["action_id"], ""))
                if a.get("C3") == "True"
                else None
            )
            event_ts.append((a["effective_ex_date"], ts))

    out = []
    for h in (5, 20, 60):
        # Match scripts/r03a_windows.py exact warmup i >= 60 and exit i + h + 1 < n
        all_win = []
        win_by_anchor = {}
        for i in range(60, n - h - 1):
            anchor = dates[i]
            entry_d = dates[i + 1]
            exit_d = dates[i + h + 1]
            all_win.append((entry_d, exit_d, anchor))
            win_by_anchor[anchor] = (entry_d, exit_d)
        total_windows = len(all_win)
        total_nonoverlap = greedy_windows(all_win)

        for fold_idx, (val_begin, val_end) in enumerate(folds, 1):
            train_raw = sum(train_start <= d < val_begin for d in dates)
            val_raw = sum(val_begin <= d < val_end for d in dates)

            # Last session before val_begin defines DC1 training cutoff
            train_sessions = [d for d in dates if train_start <= d < val_begin]
            train_cutoff = local_at(train_sessions[-1], "18:00")

            anchored_train = [
                (a, span)
                for a, span in win_by_anchor.items()
                if train_start <= a < val_begin
            ]
            mature_price = [
                (a, span) for a, span in anchored_train if span[1] < val_begin
            ]
            mature_econ = 0
            for _a, (ent, ext) in mature_price:
                obs_end = local_at(ext, "09:00")
                in_win_events = [ts for ex_d, ts in event_ts if ent < ex_d <= ext]
                ok, _ = economic_label_mature(obs_end, in_win_events, train_cutoff)
                if ok:
                    mature_econ += 1

            anchored_val = [
                (a, span)
                for a, span in win_by_anchor.items()
                if val_begin <= a < val_end
            ]
            contained_val = [
                (ent, ext, a) for a, (ent, ext) in anchored_val if ext < val_end
            ]
            out.append(
                {
                    "plan_id": plan_name,
                    "fold": fold_idx,
                    "contract": "DC1",
                    "warmup": 60,
                    "horizon": h,
                    "dataset_total_open_windows": total_windows,
                    "dataset_nonoverlap_open_windows": total_nonoverlap,
                    "training_start": train_start,
                    "training_end_exclusive": val_begin,
                    "validation_start": val_begin,
                    "validation_end_exclusive": val_end,
                    "train_raw_sessions": train_raw,
                    "train_mature_price_windows": len(mature_price),
                    "train_mature_economic_windows": mature_econ,
                    "train_boundary_purge": len(anchored_train) - len(mature_price),
                    "validation_raw_sessions": val_raw,
                    "validation_contained_windows": len(contained_val),
                    "validation_nonoverlap_windows": greedy_windows(contained_val),
                    "validation_boundary_purge": len(anchored_val) - len(contained_val),
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                    "strict_pit_qualified": 0,
                }
            )
    return out


def audit_dividends_against_dc1(cre_long_bars, all_actions, vintage_by_id):
    dates = [r["date"] for r in cre_long_bars]
    date_to_idx = {d: i for i, d in enumerate(dates)}
    records = []
    for act in all_actions:
        aid = act["action_id"]
        ex_date = act["effective_ex_date"]
        raw_avail = vintage_by_id.get(aid, "")
        ts = parse_t3_timestamp(raw_avail)
        if ts is None:
            records.append(
                {
                    "action_id": aid,
                    "effective_ex_date": ex_date,
                    "gross_cash": act["gross_cash"],
                    "c3_certified": act["C3"] == "True",
                    "available_at": "",
                    "dc0_same_day_known": False,
                    "dc1_same_day_known": False,
                    "margin_to_dc1_seconds": "",
                    "lead_trading_days": "",
                    "cre_economic_eligible": False,
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                }
            )
            continue
        filing_day = ts.date().isoformat()
        dc0 = local_at(filing_day, "13:30")
        dc1 = local_at(filing_day, "18:00")
        margin_s = int((dc1 - ts).total_seconds())
        ex_idx = date_to_idx.get(ex_date)
        prior_idxs = [i for i, d in enumerate(dates) if d <= filing_day]
        lead_td = ex_idx - prior_idxs[-1] if ex_idx is not None and prior_idxs else ""
        records.append(
            {
                "action_id": aid,
                "effective_ex_date": ex_date,
                "gross_cash": act["gross_cash"],
                "c3_certified": act["C3"] == "True",
                "available_at": raw_avail,
                "dc0_same_day_known": ts <= dc0,
                "dc1_same_day_known": ts <= dc1,
                "margin_to_dc1_seconds": margin_s,
                "lead_trading_days": lead_td,
                "cre_economic_eligible": act["C3"] == "True" and ts <= dc1,
                "evidence_tier": EVIDENCE_TIER,
                "strict_pit_certified": False,
            }
        )
    return records


def run(output):
    for folder in (CORE_DIR, PRIOR_R03A, PRIOR_R04A):
        verify_sha256sums(folder)
    frozen_matrix_sha = verify_frozen_admission_matrix()

    (
        reconciled,
        pre_2015_bars,
        core_bars,
        cre_long_bars,
        all_actions,
        vintage_by_id,
    ) = load_local_panels()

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
    pre_eval = evaluate_subset(
        "0050-r03a-extension-pre201505",
        pre_2015_bars,
        [a for a in all_actions if a["effective_ex_date"] < CRE_LONG_START],
        reconciled,
        vintage_by_id,
        min_allowed_date="2010-01-04",
        expect_stitch=False,
    )

    assert core_eval["price_ok"] and core_eval["econ_ok"]
    assert long_eval["price_ok"] and long_eval["econ_ok"]
    assert not pre_eval["price_ok"] and not pre_eval["econ_ok"]

    registry = []
    for ev in (core_eval, long_eval, pre_eval):
        for scope, ok, reasons in (
            ("CRE-Price (unadjusted OHLC P0/P1)", ev["price_ok"], ev["price_reasons"]),
            (
                "CRE-Economic (ex-post T2-X-ER / T3-X-ER labels only; no dividend features)",
                ev["econ_ok"],
                ev["econ_reasons"],
            ),
        ):
            registry.append(
                {
                    "subset_id": ev["subset_id"],
                    "interval": f"{ev['start_date']}..{ev['end_date']}",
                    "sessions": ev["sessions"],
                    "contract": "DC1",
                    "cre_scope": scope,
                    "cre_status": "ADMITTED_CRE" if ok else "BLOCKED_CRE",
                    "provenance_class": ev["provenance"],
                    "dividends_in_window": ev["dividends_count"],
                    "dividends_with_t3": ev["dividends_c3_count"],
                    "evidence_tier": EVIDENCE_TIER,
                    "strict_pit_certified": False,
                    "new_strict_pit_observations": 0,
                    "rejection_or_residual_notes": "|".join(reasons)
                    if reasons
                    else "Q3_daily_release_and_Q4_correction_ledger_absent;development_only",
                }
            )
    registry.extend(
        [
            {
                "subset_id": "0050-m3b-v1",
                "interval": "2018-01-02..2024-12-31",
                "sessions": len(core_bars),
                "contract": "DC0",
                "cre_scope": "Legacy Core H5 frozen control only",
                "cre_status": "PRESERVED_LEGACY_CONTROL",
                "provenance_class": "LEGACY_CORE_VENDOR_OHLC_UNRECONCILED",
                "dividends_in_window": 14,
                "dividends_with_t3": 14,
                "evidence_tier": EVIDENCE_TIER,
                "strict_pit_certified": False,
                "new_strict_pit_observations": 0,
                "rejection_or_residual_notes": "frozen_legacy_h5_reference_unchanged",
            },
            {
                "subset_id": "all_0050_2010_2024",
                "interval": "2010-01-04..2024-12-31",
                "sessions": len(pre_2015_bars) + len(cre_long_bars),
                "contract": "DC0-DC3",
                "cre_scope": "volume as primary predictive feature",
                "cre_status": "EXCLUDED_PRIMARY_FEATURE",
                "provenance_class": "MIXED_REGULAR_AND_AFTER_HOURS_REPORT_SCOPE",
                "dividends_in_window": 23,
                "dividends_with_t3": 18,
                "evidence_tier": EVIDENCE_TIER,
                "strict_pit_certified": False,
                "new_strict_pit_observations": 0,
                "rejection_or_residual_notes": "volume_excluded_from_cre_primary_features",
            },
            {
                "subset_id": "all_0050_2010_2024",
                "interval": "2010-01-04..2024-12-31",
                "sessions": len(pre_2015_bars) + len(cre_long_bars),
                "contract": "DC0-DC3",
                "cre_scope": "dividend-derived predictive features",
                "cre_status": "BLOCKED_C4_INCOMPLETE",
                "provenance_class": "INCOMPLETE_REVISION_CHAIN_C4_0_OF_9",
                "dividends_in_window": 23,
                "dividends_with_t3": 18,
                "evidence_tier": EVIDENCE_TIER,
                "strict_pit_certified": False,
                "new_strict_pit_observations": 0,
                "rejection_or_residual_notes": "dividend_feature_prohibited_when_c4_incomplete",
            },
            {
                "subset_id": "all_0050_2010_2024",
                "interval": "2010-01-04..2024-12-31",
                "sessions": len(pre_2015_bars) + len(cre_long_bars),
                "contract": "all",
                "cre_scope": "P2 retrospective economic index",
                "cre_status": "AUDIT_ONLY",
                "provenance_class": "RETROSPECTIVE_CHAINED_INDEX",
                "dividends_in_window": 23,
                "dividends_with_t3": 18,
                "evidence_tier": EVIDENCE_TIER,
                "strict_pit_certified": False,
                "new_strict_pit_observations": 0,
                "rejection_or_residual_notes": "p2_economic_index_audit_only",
            },
        ]
    )
    write_csv(output, "cre-admission-registry.csv", registry)

    field_matrix = [
        {
            "field": "open/high/low/close (P0/P1)",
            "interval": "2015-05-04..2024-12-31",
            "allowed_cre_usage": "CRE-Price primary features and open-to-open price targets (H5/H20; H60 exploratory)",
            "residual_gap": "no per-day TWSE file receipt timestamp (Q3) or daily correction ledger (Q4); 2018-2024 LEGACY_CORE_VENDOR_OHLC_UNRECONCILED per ADR-032 D2-A",
            "failure_condition": "PITX>0 | extension VENDOR_ONLY>0 | OHLC mismatch>0 | warmup borrows <2015-05-04 | 2017/2018 stitch jump>10%",
            "status": "ADMITTED_CRE",
            "evidence_tier": EVIDENCE_TIER,
            "strict_pit_certified": False,
        },
        {
            "field": "open/high/low/close (P0/P1)",
            "interval": "2010-01-04..2015-04-30",
            "allowed_cre_usage": "NONE (excluded from CRE training/validation; restricted geometry archive only)",
            "residual_gap": "7 missing OHLCV months / 8 missing calendar months (of 96), 245 unknown dates, 140 VENDOR_ONLY rows",
            "failure_condition": "any inclusion or warmup borrow into CRE datasets",
            "status": "BLOCKED_CRE",
            "evidence_tier": EVIDENCE_TIER,
            "strict_pit_certified": False,
        },
        {
            "field": "volume",
            "interval": "2010-01-04..2024-12-31",
            "allowed_cre_usage": "diagnostic and data-integrity audit only; excluded from primary CRE features",
            "residual_gap": "regular vs combined after-hours/odd-lot volume scope not uniformly separated",
            "failure_condition": "including volume in CRE primary model feature vector",
            "status": "EXCLUDED_PRIMARY_FEATURE",
            "evidence_tier": EVIDENCE_TIER,
            "strict_pit_certified": False,
        },
        {
            "field": "calendar & trading_eligibility",
            "interval": "2015-05-04..2024-12-31",
            "allowed_cre_usage": "session indexing, L-bar warmup counting, and t+1 open execution proxy under DC1",
            "residual_gap": "2015-2017 FMTQIK reconciled; 2018-2024 frozen M3B calendar; special-status daily ledger absent",
            "failure_condition": "any market_unknown or PITX session or skipping unknown calendar slots",
            "status": "ADMITTED_CRE",
            "evidence_tier": EVIDENCE_TIER,
            "strict_pit_certified": False,
        },
        {
            "field": "cash_final_amount (18 T3 filings)",
            "interval": "2015-05-04..2024-12-31",
            "allowed_cre_usage": "CRE-Economic ex-post labels (T2-X-ER, T3-X-ER) and fold-boundary maturity gating; prohibited as feature",
            "residual_gap": "C4=0/9 revision chain incomplete; T2 payment-date close credit proxy; negative split completeness unverified",
            "failure_condition": "missing C1/C2/C3 | available_at>DC1(t) used early | used as predictive feature",
            "status": "ADMITTED_CRE_LABEL_ONLY",
            "evidence_tier": EVIDENCE_TIER,
            "strict_pit_certified": False,
        },
        {
            "field": "cash_final_amount (5 pre-2015 distributions)",
            "interval": "2010-01-04..2015-04-30",
            "allowed_cre_usage": "NONE for CRE-Economic (retrospective audit only)",
            "residual_gap": "all 5 distributions lack C3 final publication timestamps",
            "failure_condition": "any inclusion in CRE-Economic training or maturity calculation",
            "status": "BLOCKED_CRE",
            "evidence_tier": EVIDENCE_TIER,
            "strict_pit_certified": False,
        },
        {
            "field": "P2 economic index",
            "interval": "2010-01-04..2024-12-31",
            "allowed_cre_usage": "AUDIT_ONLY",
            "residual_gap": "retrospective chained series",
            "failure_condition": "any use as feature or trade execution price",
            "status": "AUDIT_ONLY",
            "evidence_tier": EVIDENCE_TIER,
            "strict_pit_certified": False,
        },
    ]
    write_csv(output, "cre-field-interval-matrix.csv", field_matrix)

    div_audit = audit_dividends_against_dc1(cre_long_bars, all_actions, vintage_by_id)
    write_csv(output, "cre-dividend-dc1-audit.csv", div_audit)

    folds = compute_fold_capacities(
        core_bars,
        [a for a in all_actions if a["effective_ex_date"] >= CORE_START],
        vintage_by_id,
        "LEGACY_CORE_4F",
        CORE_START,
        [(f"{y}-01-01", f"{y + 1}-01-01") for y in range(2021, 2025)],
    ) + compute_fold_capacities(
        cre_long_bars,
        [a for a in all_actions if a["effective_ex_date"] >= CRE_LONG_START],
        vintage_by_id,
        "CRE_LONG_6F",
        CRE_LONG_START,
        [(f"{y}-01-01", f"{y + 1}-01-01") for y in range(2019, 2025)],
    )
    write_csv(output, "cre-fold-capacity.csv", folds)

    admitted_divs = [d for d in div_audit if d["cre_economic_eligible"]]
    min_margin = min(int(d["margin_to_dc1_seconds"]) for d in admitted_divs)
    summary = {
        "amendment_id": "R04-Temporal-Evidence-Contract-Amendment-v1.0",
        "adr_reference": "decisions/ADR-032.md",
        "evidence_tier": EVIDENCE_TIER,
        "strict_pit_certified": False,
        "primary_cre_contract": "DC1",
        "dc1_local_time": "18:00 Asia/Taipei (10:00 UTC)",
        "frozen_dataset_admission_matrix_sha256": frozen_matrix_sha,
        "frozen_dataset_admission_matrix_unchanged": True,
        "new_strict_pit_observations": 0,
        "admitted_subsets": {
            "0050-m3b-v1": {
                "interval": f"{core_eval['start_date']}..{core_eval['end_date']}",
                "sessions": core_eval["sessions"],
                "provenance": core_eval["provenance"],
                "cre_price": core_eval["price_ok"],
                "cre_economic": core_eval["econ_ok"],
                "dividends_t3_verified": core_eval["dividends_c3_count"],
            },
            "0050-cre-long-2015-2024": {
                "interval": f"{long_eval['start_date']}..{long_eval['end_date']}",
                "sessions": long_eval["sessions"],
                "provenance": long_eval["provenance"],
                "cre_price": long_eval["price_ok"],
                "cre_economic": long_eval["econ_ok"],
                "dividends_t3_verified": long_eval["dividends_c3_count"],
                "stitch_audit": long_eval["stitch"],
            },
        },
        "excluded_subsets": {
            "0050-r03a-extension-pre201505": {
                "interval": f"{pre_eval['start_date']}..{pre_eval['end_date']}",
                "sessions": pre_eval["sessions"],
                "cre_price": pre_eval["price_ok"],
                "cre_economic": pre_eval["econ_ok"],
                "rejection_reasons": pre_eval["econ_reasons"],
            }
        },
        "dc1_dividend_boundary": {
            "total_2015_2024_dividends": len(admitted_divs),
            "dc0_same_day_covered": sum(d["dc0_same_day_known"] for d in admitted_divs),
            "dc1_same_day_covered": sum(d["dc1_same_day_known"] for d in admitted_divs),
            "minimum_margin_to_dc1_seconds": min_margin,
        },
        "stage_b_authorized": False,
        "r05_authorized": False,
        "e09_holdout_untouched": True,
    }
    write_json(output, "cre-verification-summary.json", summary)


if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1])
    target.mkdir(parents=True)
    run(target)
