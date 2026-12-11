"""Descriptive actual-clock windows with separate admission gates."""

import csv
import gzip
import io
from collections import Counter
from itertools import pairwise
from zoneinfo import ZoneInfo

from scripts.r03a_core import R02, R03, read, write

TZ = ZoneInfo("Asia/Taipei")
FAMILIES = (
    "close_return",
    "open_return",
    "close_risk",
    "open_risk",
    "economic_open_return",
    "economic_close_risk",
    "economic_open_risk",
    "future_variance_proxy",
    "future_path_risk",
)


def pair_window(i, horizon, family):
    is_open = family.endswith(("open_return", "open_risk"))
    open_risk = family.endswith("open_risk")
    return (
        i + int(is_open),
        i + horizon + int(is_open and not open_risk),
        "09:00" if is_open else "13:30",
        "09:00" if is_open and not open_risk else "13:30",
    )


def nonoverlap(rows):
    last = ""
    count = 0
    for first, end, _ in sorted(rows, key=lambda x: (x[1], x[0], x[2])):
        if first > last:
            last = end
            count += 1
    return count


def exclusion_state(warm, feature_complete, feature_data, observations, execution):
    return [
        reason
        for condition, reason in (
            (not warm, "warmup"),
            (not feature_complete, "calendar_unknown_or_missing"),
            (not feature_data, "feature_close_missing"),
            (not observations, "target_boundary_or_missing"),
            (not execution, "dependent_open_missing"),
        )
        if condition
    ]


def r03_reference():
    expected = {}
    for r in read(R03 / "sample-sufficiency.csv"):
        if (
            r["dataset_id"] == "0050-m3b-v1"
            and r["partition"] == "full_development"
            and r["usage_scope"] == "price_development"
            and r["horizon"] == "5"
        ):
            expected[r["target_family"]] = (
                int(r["eligible_decisions"]),
                int(r["nonoverlap_closed_intervals"]),
            )
    return expected


def audit_windows(out, datasets, actions, cfg):
    events = {r["effective_ex_date"]: r for r in actions}
    original = {
        (r["target"], r["decision"]): r["P1_label"]
        for r in read(R02 / "target-impact.csv")
        if r["record"] == "daily" and r["target"] in ("T3", "T3-X")
    }
    results = {}
    sample = []
    raw_file = (out / "target-eligibility.csv.gz").open("xb")
    with (
        raw_file,
        gzip.GzipFile(filename="", fileobj=raw_file, mode="wb", mtime=0) as zip_file,
        io.TextIOWrapper(zip_file, encoding="utf-8", newline="") as buffer,
    ):
        writer = csv.writer(buffer)
        writer.writerow(
            (
                "dataset_id",
                "instrument_id",
                "decision_at",
                "family",
                "horizon",
                "warmup",
                "calendar_valid",
                "feature_window_complete",
                "feature_data_valid",
                "feature_pit_valid",
                "execution_eligible",
                "corporate_action_valid",
                "target_window_complete",
                "observation_start",
                "observation_end",
                "label_amount_maturity_bound",
                "label_maturity_status",
                "research_access_class",
                "descriptive_eligible",
                "training_eligible",
                "overlapping_exclusions",
                "first_exclusion",
                "evidence_version",
            )
        )
        for dataset, rows in datasets.items():
            days = [r["date"] for r in rows]
            n = len(days)
            day_index = {d: i for i, d in enumerate(days)}
            event_index = {day_index[d]: r for d, r in events.items() if d in day_index}
            unknown = [0]
            no_close = [0]
            for r in rows:
                unknown.append(
                    unknown[-1]
                    + (
                        r["calendar_status"] in {"UNKNOWN", "TRADABLE_MISSING"}
                        or r.get("market_status") == "UNKNOWN"
                    )
                )
                no_close.append(no_close[-1] + (r.get("close") in (None, "")))
            for warmup in cfg["warmups"]:
                for horizon in cfg["horizons"]:
                    for family in FAMILIES:
                        sample_counts = Counter()
                        first_reason = Counter()
                        all_reason = Counter()
                        classes = Counter()
                        intervals = []
                        legacy_compatible = []
                        is_economic = family.startswith("economic")
                        for i, d in enumerate(days):
                            warm = i >= warmup
                            left = max(0, i - warmup)
                            feature_window = warm and unknown[i + 1] == unknown[left]
                            feature_data = warm and no_close[i + 1] == no_close[left]
                            start, end, starts, ends = pair_window(i, horizon, family)
                            complete = end < n and unknown[end + 1] == unknown[i + 1]
                            first_time = (
                                f"{days[start]}T{starts}:00+08:00" if start < n else ""
                            )
                            last_time = (
                                f"{days[end]}T{ends}:00+08:00" if end < n else ""
                            )
                            need_open = "_open_" in f"_{family}_"
                            execution = (
                                None
                                if not need_open
                                else bool(
                                    end < n
                                    and rows[start].get("open") not in (None, "")
                                    and (
                                        ends != "09:00"
                                        or rows[end].get("open") not in (None, "")
                                    )
                                )
                            )
                            has_required_closes = bool(
                                end < n
                                and (
                                    need_open
                                    and ends == "09:00"
                                    or family == "close_return"
                                    and rows[start].get("close") not in (None, "")
                                    and rows[end].get("close") not in (None, "")
                                    or no_close[end + 1] == no_close[start]
                                )
                            )
                            reasons = exclusion_state(
                                warm,
                                feature_window,
                                feature_data,
                                complete and has_required_closes,
                                execution is not False,
                            )
                            candidates = (
                                [
                                    r
                                    for j, r in event_index.items()
                                    if start < j <= end
                                    or (
                                        family.endswith("open_risk")
                                        and start < j <= end
                                    )
                                ]
                                if is_economic and end < n
                                else []
                            )
                            c2 = all(r["C2"] for r in candidates)
                            c3 = c2 and all(r["C3"] for r in candidates)
                            amount_bound = (
                                max(
                                    [
                                        last_time,
                                        *(r["final_publication"] for r in candidates),
                                    ]
                                )
                                if is_economic and c3 and last_time
                                else ""
                            )
                            if is_economic and not c2:
                                reasons.append("C2_event")
                            if is_economic and not c3:
                                all_reason["C3_unresolved"] += 1
                            descriptive = not reasons
                            if descriptive:
                                sample_counts["eligible"] += 1
                                intervals.append((first_time, last_time, d))
                                legacy_compatible.append(
                                    (str(start).zfill(5), str(end).zfill(5), d)
                                )
                                label = original.get(
                                    (
                                        {"close_risk": "T3", "open_risk": "T3-X"}.get(
                                            family
                                        ),
                                        d,
                                    )
                                )
                                if label and horizon == 5 and dataset == "0050-m3b-v1":
                                    classes[label] += 1
                            else:
                                first_reason[reasons[0]] += 1
                            all_reason.update(reasons)
                            sample_counts["raw_close_observed"] += rows[i].get(
                                "close"
                            ) not in (None, "")
                            sample_counts["execution"] += execution is True
                            sample_counts["c3_amount"] += (
                                is_economic and descriptive and c3
                            )
                            writer.writerow(
                                (
                                    dataset,
                                    cfg["instrument_id"],
                                    d + "T13:30:00+08:00",
                                    family,
                                    horizon,
                                    warmup,
                                    rows[i]["calendar_status"]
                                    not in {"UNKNOWN", "TRADABLE_MISSING"},
                                    feature_window,
                                    feature_data,
                                    "UNVERIFIED_HISTORICAL_VINTAGE",
                                    execution,
                                    "RESTRICTED_scope"
                                    if is_economic and c2
                                    else "BLOCKED_window_event"
                                    if is_economic
                                    else "NOT_REQUIRED",
                                    complete and has_required_closes,
                                    first_time,
                                    last_time,
                                    amount_bound,
                                    "AMOUNT_BOUND_ONLY"
                                    if amount_bound
                                    else "historical publication not independently certified",
                                    "development_exposed",
                                    descriptive,
                                    False,
                                    "|".join(reasons),
                                    reasons[0] if reasons else "",
                                    cfg["id"],
                                )
                            )
                        adjacent = list(pairwise(intervals))
                        summary = {
                            "dataset_id": dataset,
                            "target_family": family,
                            "horizon": horizon,
                            "warmup": warmup,
                            "calendar_slots": n,
                            "validated_close_present": sample_counts[
                                "raw_close_observed"
                            ],
                            "descriptive_eligible": sample_counts["eligible"],
                            "feature_PIT_qualified_new": 0,
                            "C3_amount_bound_eligible": sample_counts["c3_amount"],
                            "nonoverlap_actual_timestamps": nonoverlap(intervals),
                            "nonoverlap_R03_closed_session_convention": nonoverlap(
                                legacy_compatible
                            ),
                            "adjacent_overlap_fraction": sum(
                                b[0] <= a[1] for a, b in adjacent
                            )
                            / len(adjacent)
                            if adjacent
                            else None,
                            "class_0_H5_core": classes.get("0"),
                            "class_1_H5_core": classes.get("1"),
                            **{
                                f"waterfall_{name}": value
                                for name, value in sorted(first_reason.items())
                            },
                            **{
                                f"overlap_{name}": value
                                for name, value in sorted(all_reason.items())
                            },
                        }
                        assert n == sample_counts["eligible"] + sum(
                            first_reason.values()
                        )
                        sample.append(summary)
                        if dataset == "0050-m3b-v1" and warmup == 27 and horizon == 5:
                            results[family] = (
                                sample_counts["eligible"],
                                nonoverlap(legacy_compatible),
                            )
    expected = r03_reference()
    assert all(results[k] == expected[k] for k in expected), (expected, results)
    write(out, "sample-sufficiency.csv", sample)
    return expected
