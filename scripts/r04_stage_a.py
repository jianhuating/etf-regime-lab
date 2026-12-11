"""Rebuild R04 Stage A without target values, predictions, losses or model fitting."""

import csv
import gzip
import hashlib
import io
import itertools
import json
from collections import Counter, defaultdict
from pathlib import Path

from scripts.r04_pit import (
    classify,
    compatible,
    decision,
    greedy_windows,
    local_at,
    utc_iso,
)

ROOT = Path.cwd().parent
PRIOR = ROOT / "owner/benchmark/r03a-v1.0"
C = Path("config/r04a")
CONTRACTS = ("DC0", "DC1", "DC2", "DC3")
FIELDS = ("open", "high", "low", "close", "volume", "trading_eligibility", "calendar")
CORE = "0050-m3b-v1"
EXT = "0050-r03a-extension-v1"
COMBINED = "0050-r03a-combined-v1"
BLOCKS = {5: (20, 10, 40), 20: (60, 40, 80), 60: (180, 120, 240)}
PLANS = {
    "LEGACY_ANNUAL": (
        CORE,
        "2018-01-01",
        [(f"{y}-01-01", f"{y + 1}-01-01") for y in range(2021, 2025)],
    ),
    "COMBINED_LONG": (
        COMBINED,
        "2010-01-01",
        [("2019-01-01", "2022-01-01"), ("2022-01-01", "2025-01-01")],
    ),
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(folder):
    for r in (folder / "SHA256SUMS").read_text().splitlines():
        expected, path = r.split(maxsplit=1)
        if sha(folder / path) != expected:
            raise ValueError(f"archive integrity failure: {path}")


def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def write(output, name, data):
    data = list(data)
    columns = list(dict.fromkeys(k for r in data for k in r))
    with (output / name).open("x", newline="") as f:
        writer = csv.DictWriter(f, columns)
        writer.writeheader()
        writer.writerows(data)


def dump(output, name, data):
    (output / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def baseline():
    mounted = rows(PRIOR / "source-coverage.csv")
    official, calendar = (r for r in mounted if r["record"] == "source_total")
    s = json.loads((PRIOR / "qualification-summary.json").read_bytes())
    checks = {
        "official_months": int(official["valid_months"]),
        "market_months": int(calendar["valid_months"]),
        "finmind_rows": len(
            rows(ROOT / "owner/benchmark/r03-v1.0/0050-r03-extension-v1-bars.csv")
        ),
        "official_overlap": int(official["observed"]),
        "matching_fields": sum(
            r["comparison"] == "EXACT_MATCH"
            for r in rows(PRIOR / "ohlcv-reconciliation.csv")
        ),
        "vendor_only_rows": len(
            {
                r["date"]
                for r in rows(PRIOR / "ohlcv-reconciliation.csv")
                if r["comparison"] == "VENDOR_ONLY"
            }
        ),
        "market_open": s["market_calendar"]["OPEN"],
        "official_known_open": s["instrument_calendar"]["TRADABLE_VALID"],
        "market_unknown_dates": s["market_calendar"]["UNKNOWN"],
        "combined_close_observed": s["combined_observed"],
        "corporate_action_levels": s["cash_levels"],
        "sample_combinations": len(rows(PRIOR / "sample-sufficiency.csv")),
        "feature_pit_rows": sum(
            int(r["feature_PIT_qualified_new"])
            for r in rows(PRIOR / "sample-sufficiency.csv")
        ),
        "reported_regression": json.loads((PRIOR / "verification.json").read_bytes())[
            "suite_passed"
        ],
    }
    return checks


def documents(output, raw):
    seen = {}
    rec = json.loads((raw / "retrieval.json").read_bytes())
    for item in rec:
        source = raw / (item["id"] + ".raw")
        if item["sha256"] and sha(source) != item["sha256"]:
            raise ValueError(f"unexpected SHA-256 {source}")
        seen[item["id"]] = item
    new_rules = [
        r
        | {
            "source_reference": seen[r["source_id"]]["url"],
            "original_document_hash": seen[r["source_id"]]["sha256"],
            "retrieval_status": seen[r["source_id"]]["http_content_type"],
        }
        for r in rows(C / "historical-market-rule-registry.csv")
    ]
    write(output, "historical-market-rule-registry.csv", new_rules)
    dump(output, "document-retrieval.json", rec)
    dump(output, "r03a-baseline-reconciliation.json", baseline())


def dataset_rows():
    core = [
        r | {"calendar_status": "TRADABLE_VALID", "market_status": "OPEN"}
        for r in rows(ROOT / "owner/data/0050-m3b-v1/bars.csv")
    ]
    return {
        EXT: rows(PRIOR / (EXT + "-bars.csv")),
        CORE: core,
        COMBINED: rows(PRIOR / (COMBINED + "-bars.csv")),
    }


def field_status(row, name):
    current = (
        row["calendar_status"] == "TRADABLE_VALID" and row["market_status"] == "OPEN"
    )
    numerical = (
        current
        if name in ("calendar", "trading_eligibility")
        else row.get(name) not in (None, "")
    )
    dep = current and numerical
    return current, numerical, dep


def field_audit(output, datasets, source_seals):
    decs = {}
    summary = Counter()

    def evidence():
        for dataset, panel in datasets.items():
            for idx, r in enumerate(panel):
                day = r["date"]
                observed = r["calendar_status"] == "TRADABLE_VALID"
                successor = panel[idx + 1] if idx + 1 < len(panel) else None
                next_day = (
                    successor["date"]
                    if successor and successor["calendar_status"] == "TRADABLE_VALID"
                    else None
                )
                for contract in CONTRACTS:
                    cutoff = decision(contract, day, next_day, observed)
                    decs[dataset, day, contract] = cutoff, next_day
                    for name in FIELDS:
                        valid, numeric, dependencies = field_status(r, name)
                        evidence_route = classify(
                            (None, numeric, None, None, None, dependencies),
                            "PITB",
                            missing_or_conflicting=not dependencies,
                        )
                        summary[dataset, contract, name, evidence_route] += 1
                        yield {
                            "dataset_id": dataset,
                            "instrument_id": "TW0000050004",
                            "anchor_date": day,
                            "field_scope": name,
                            "decision_contract_id": contract,
                            "decision_timestamp_utc": utc_iso(cutoff),
                            "market_status": r["market_status"],
                            "calendar_valid": valid,
                            "numerical_valid": numeric,
                            "evidence_route": evidence_route,
                            "availability_valid": False,
                            "version_integrity_valid": False,
                            "feature_pit_valid": False,
                            "Q1_historical_applicability": "partial or unverified for exact field and date",
                            "Q2_observation_semantics": "report-level assessed; exceptions and exact feed provenance unresolved",
                            "Q5_cutoff_compatibility": "known clock; no evidence-backed availability bound",
                            "dependency_valid": dependencies,
                            "source_version": source_seals[dataset],
                            "research_access_class": "development_exposed",
                            "evidence_reference": "verified parent SHA256SUMS; join historical-market-rule-registry.csv and field-availability-evidence.csv",
                        }

    stream = evidence()
    first = next(stream)
    with (
        (output / "observation-field-evidence.csv.gz").open("xb") as raw,
        gzip.GzipFile(
            filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=2
        ) as zipped,
        io.TextIOWrapper(zipped, encoding="utf-8", newline="") as buffer,
    ):
        writer = csv.DictWriter(buffer, first)
        writer.writeheader()
        writer.writerow(first)
        writer.writerows(stream)
    write(
        output,
        "pit-route-qualification.csv",
        (
            {
                "dataset_id": ds,
                "decision_contract_id": dc,
                "field": f,
                "route": route,
                "observations": summary[ds, dc, f, route],
                "new_training_admission": 0,
            }
            for ds in datasets
            for dc in CONTRACTS
            for f in FIELDS
            for route in ("PITA", "PITB", "PITC", "PITX")
        ),
    )
    return decs


def has_future_entry(family):
    return family in (
        "open_return",
        "open_risk",
        "economic_open_return",
        "economic_open_risk",
    )


def window_audit(output, decs, datasets):
    counts = defaultdict(Counter)
    interval_groups = defaultdict(list)
    fold_windows = defaultdict(dict)
    support = defaultdict(set)
    with (
        gzip.open(PRIOR / "target-eligibility.csv.gz", "rt", newline="") as old,
        (output / "target-eligibility.csv.gz").open("xb") as raw,
        gzip.GzipFile(
            filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=2
        ) as zipfile,
        io.TextIOWrapper(zipfile, encoding="utf-8", newline="") as buffer,
    ):
        writer = csv.writer(buffer)
        writer.writerow(
            (
                "dataset_id",
                "instrument_id",
                "anchor_date",
                "target_family",
                "horizon",
                "warmup",
                "decision_contract_id",
                "decision_timestamp_utc",
                "evidence_route",
                "calendar_valid",
                "numerical_valid",
                "availability_valid",
                "version_integrity_valid",
                "feature_pit_valid",
                "dependency_valid",
                "execution_eligible_proxy",
                "target_window_complete",
                "corporate_action_valid",
                "observation_start",
                "observation_end",
                "label_maturity_at",
                "amount_only_maturity_bound",
                "research_access_class",
                "candidate_window_geometry",
                "new_training_admission",
                "overlapping_exclusion_reasons",
                "first_exclusion",
                "evidence_reference",
            )
        )
        for r in csv.DictReader(old):
            ds, family, h, w = (
                r["dataset_id"],
                r["family"],
                int(r["horizon"]),
                int(r["warmup"]),
            )
            day = r["decision_at"][:10]
            start, end = r["observation_start"], r["observation_end"]
            for t in CONTRACTS:
                when, next_day = decs[ds, day, t]
                open_family = has_future_entry(family)
                expected_open = (
                    local_at(next_day, "09:00") if next_day and open_family else None
                )
                when_valid = t != "DC3" or when is not None
                # Close-anchored outcomes become contextual when a proposed cutoff moves after the starting close.
                semantically_compatible = t == "DC0" or open_family
                proxy_compatible = not open_family or (
                    r["execution_eligible"] == "True"
                    and compatible(when, expected_open)
                )
                base = r["descriptive_eligible"] == "True"
                geometry = (
                    base and when_valid and semantically_compatible and proxy_compatible
                )
                key = ds, t, family, h, w
                summary = counts[key]
                summary["calendar_slots"] += 1
                summary["source_window_valid"] += base
                summary["known_calendar_on_anchor"] += r["calendar_valid"] == "True"
                summary["outcome_complete"] += r["target_window_complete"] == "True"
                summary["anchor_with_clock"] += when is not None
                reasons = [x for x in r["overlapping_exclusions"].split("|") if x]
                if not when_valid:
                    reasons.append("unknown_next_session")
                if not semantically_compatible:
                    reasons.append("close_anchored_context_only")
                if not proxy_compatible:
                    reasons.append("no_compatible_execution_proxy")
                if r["label_amount_maturity_bound"]:
                    summary["with_amount_maturity_bound"] += 1
                if geometry:
                    interval_groups[key].append((start, end, day))
                    if w == 60:
                        fold_windows[ds, t, family, h][day] = start, end
                else:
                    if not reasons:
                        reasons.append("parent_eligibility_restricted")
                    summary["first_" + reasons[0]] += 1
                summary.update("overlap_" + r for r in reasons)
                route = (
                    "PITC"
                    if geometry
                    else "PITX"
                    if not base or not when_valid
                    else "PITC"
                )
                evidence_reasons = [
                    *reasons,
                    "historical_availability_unverified",
                    "historical_version_unverified",
                    "training_cutoff_unapproved",
                ]
                summary["strict_primary_" + evidence_reasons[0]] += 1
                writer.writerow(
                    (
                        ds,
                        r["instrument_id"],
                        day,
                        family,
                        h,
                        w,
                        t,
                        utc_iso(when),
                        route,
                        r["calendar_valid"],
                        r["feature_data_valid"],
                        False,
                        False,
                        False,
                        r["feature_window_complete"],
                        proxy_compatible if open_family else "",
                        r["target_window_complete"],
                        r["corporate_action_valid"],
                        start,
                        end,
                        "",
                        r["label_amount_maturity_bound"],
                        r["research_access_class"],
                        geometry,
                        False,
                        "|".join(evidence_reasons),
                        evidence_reasons[0],
                        "R03A target-eligibility; keys dataset/anchor/family/horizon/warmup",
                    )
                )
                if geometry:
                    support[ds, t, h, w, family].add(day)
    sample = []
    for key, c in sorted(counts.items()):
        ds, t, f, h, w = key
        windows = interval_groups[key]
        overlap = sum(
            second[0] <= first[1] for first, second in itertools.pairwise(windows)
        )
        assert c["calendar_slots"] == len(windows) + sum(
            v for k, v in c.items() if k.startswith("first_")
        )
        sample.append(
            {
                "dataset_id": ds,
                "contract": t,
                "target_family": f,
                "horizon": h,
                "warmup": w,
                **c,
                "verified_anchor_observations": sum(
                    r["calendar_status"] == "TRADABLE_VALID" and bool(r.get("close"))
                    for r in datasets[ds]
                ),
                "new_PIT_eligible": 0,
                "candidate_geometry_eligible": len(windows),
                "nonoverlap": greedy_windows(windows),
                "adjacent_overlap": overlap / (len(windows) - 1)
                if len(windows) > 1
                else None,
            }
        )
    write(output, "sample-sufficiency.csv", sample)
    return fold_windows, support


def groups_for_partition(geometry, begin, end):
    anchored = {d: span for d, span in geometry.items() if begin <= d < end}
    valid = {
        d: span
        for d, span in anchored.items()
        if span[0] and span[1] and span[1][:10] < end
    }
    return anchored, valid


def partition_audit(output, fold_windows, support, datasets):
    audit = []
    bootstrap = []
    for plan, (ds, train, folds) in PLANS.items():
        for k, (begin, end) in enumerate(folds, 1):
            local = [r for r in datasets[ds] if begin <= r["date"] < end]
            calendar = sum(r["calendar_status"] == "TRADABLE_VALID" for r in local)
            contiguous = 0
            max_contiguous = 0
            for row in local:
                if row["calendar_status"] == "TRADABLE_VALID":
                    contiguous += 1
                else:
                    contiguous = 0
                max_contiguous = max(contiguous, max_contiguous)
            for h, (main, short, long) in BLOCKS.items():
                bootstrap.append(
                    {
                        "candidate_plan": plan,
                        "fold": k,
                        "horizon": h,
                        "validation_start": begin,
                        "validation_end_exclusive": end,
                        "calendar_slots": len(local),
                        "verified_open_slots": calendar,
                        "max_contiguous_verified_slots": max_contiguous,
                        "primary_block": main,
                        "short_sensitivity": short,
                        "long_sensitivity": long,
                        "main_block_fits_clock": max_contiguous >= main,
                        "candidate_blocks_clock_capacity": max_contiguous // main,
                        "limitation": "calendar geometry only; no bootstrap executed and no effective sample size",
                    }
                )
                for t in CONTRACTS:
                    for f in (
                        "close_return",
                        "open_return",
                        "economic_open_return",
                        "future_variance_proxy",
                        "open_risk",
                        "economic_open_risk",
                    ):
                        group = fold_windows[ds, t, f, h]
                        anchored_t, valid_t = groups_for_partition(group, train, begin)
                        anchored_v, valid_v = groups_for_partition(group, begin, end)
                        common_warm = set.intersection(
                            *(support[ds, t, h, w, f] for w in (27, 60, 120))
                        )
                        # Scale comparisons use the fixed H and the widest required finite history (60 sessions here).
                        audit.append(
                            {
                                "candidate_plan": plan,
                                "fold": k,
                                "contract": t,
                                "dataset_id": ds,
                                "target_family": f,
                                "horizon": h,
                                "shared_warmup_for_L5_L20_L60": 60,
                                "training_start": train,
                                "training_end_exclusive": begin,
                                "validation_start": begin,
                                "validation_end_exclusive": end,
                                "known_open_slots_validation": calendar,
                                "unresolved_and_placeholder_slots_validation": len(
                                    local
                                )
                                - calendar,
                                "train_geometry": len(valid_t),
                                "validation_geometry": len(valid_v),
                                "train_boundary_purge": len(anchored_t) - len(valid_t),
                                "validation_boundary_purge": len(anchored_v)
                                - len(valid_v),
                                "all_three_warmups_train_geometry": len(
                                    common_warm & valid_t.keys()
                                ),
                                "all_three_warmups_validation_geometry": len(
                                    common_warm & valid_v.keys()
                                ),
                                "strict_common_mask_count": 0,
                                "purge": "actual outcome end prior to boundary; true training maturity requires independent evidence",
                                "exposure": "development-exposed, proposal only",
                            }
                        )
    write(output, "candidate-fold-plans.csv", audit)
    write(output, "bootstrap-feasibility.csv", bootstrap)


def run(output, raw):
    for folder in (
        PRIOR,
        ROOT / "owner/research-archives/r03a-v1.0",
        ROOT / "owner/data/0050-m3b-v1",
        ROOT / "owner/benchmark/r03-v1.0",
    ):
        verify(folder)
    documents(output, raw)
    datasets = dataset_rows()
    seals = {
        CORE: sha(ROOT / "owner/data/0050-m3b-v1/SHA256SUMS"),
        EXT: sha(PRIOR / "extended-dataset-manifest.json"),
        COMBINED: sha(PRIOR / "combined-dataset-manifest.json"),
    }
    decisions = field_audit(output, datasets, seals)
    fold_windows, support = window_audit(output, decisions, datasets)
    partition_audit(output, fold_windows, support, datasets)
    filed = []
    for experiment, f in (
        ("r03a", "corporate-action-revisions.csv"),
        ("r03", "corporate-action-revisions.csv"),
    ):
        for r in rows(ROOT / f"owner/benchmark/{experiment}-v1.0" / f):
            if r.get("published_at", r.get("publication_timestamp", "")):
                filed.append(
                    {
                        "original_experiment": experiment,
                        "action_id": r["action_id"],
                        "evidence_route": "PITA",
                        "scope": "original publicly filed final cash amount/release only",
                        "available_at": r.get(
                            "available_at", r.get("publication_timestamp")
                        ),
                        "original_source_hash": r["source_hash"],
                        "new_admission": False,
                        "restriction": "no complete decision input or target admission inherited",
                    }
                )
    write(output, "inherited-corporate-vintage-evidence.csv", filed)


if __name__ == "__main__":
    import sys

    target, raw = map(Path, sys.argv[1:])
    target.mkdir(parents=True)
    run(target, raw)
