"""Seal Stage A after protected refs and deterministic reconstruction checks."""

import json
import re
import shutil
import subprocess
from collections import Counter
from itertools import groupby
from pathlib import Path

from scripts.r04_stage_a import PRIOR, ROOT, C, dump, rows, sha, verify, write


def main():
    folders = [Path(".output") / f"replay-final-{x}" for x in "ab"]
    evidence = [{p.name: sha(p) for p in source.iterdir()} for source in folders]
    assert evidence[0] == evidence[1]
    archive = ROOT / "owner/research-archives/r03a-v1.0"
    verify(archive)
    index = json.loads((archive / "archive-index.json").read_text())

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", str(ROOT / "owner/main"), *args],
            text=True,
        )

    protected = index["main"]
    assert protected["refs"] == git("show-ref") and not git("status", "--porcelain")
    assert not any((ROOT / "owner/benchmark/holdout").iterdir())
    log = Path(".output/regression-final.log")
    content = log.read_text()
    tests = int(re.search(r"(\d+) passed", content)[1])
    matches = {}
    for case, subdir in (("E09", "synthetic"), ("E10", "run")):
        result = re.search(f"{case} checks passed. Evidence: (.+)", content)[1]
        old = ROOT / f"owner/benchmark/{case.lower()}-integrated" / subdir
        matched = [f for f in old.iterdir() if f.name != "manifest.json"]
        assert all(sha(f) == sha(Path(result) / "run" / f.name) for f in matched)
        matches[case] = len(matched)
    seal = ROOT / "owner/benchmark/r04-stage-a-v1.0"
    seal.mkdir(mode=0o700)
    for p in sorted(folders[0].iterdir()):
        shutil.copyfile(p, seal / p.name)
    for config in sorted(C.iterdir()):
        shutil.copyfile(config, seal / config.name)
    shutil.copytree(".output/raw", seal / "raw-documents")
    shutil.copyfile(log, seal / "regression.log")
    for name in (
        "R03A-PRESERVATION.md",
        "R04-STAGE-A-ASSIGNMENT.md",
        "R04-STAGE-A-EVALUATION.md",
        "R04-STAGE-A-HANDOFF.md",
        "market-data-pit-methodology.md",
        "decision-contract-assessment.md",
        "stage-b-design-proposal.md",
    ):
        body = (
            (ROOT / name)
            .read_text()
            .replace("(owner/benchmark/r04-stage-a-v1.0/", "(")
            .replace("(owner/", "(../../")
        )
        (seal / name).write_text(body)
    shutil.copyfile(
        PRIOR / "data-exposure-registry.csv", seal / "data-exposure-registry.csv"
    )
    shutil.copyfile(
        PRIOR / "data-exposure-r03a-addendum.csv",
        seal / "data-exposure-r03a-addendum.csv",
    )
    write(
        seal,
        "data-exposure-r04-addendum.csv",
        [
            {
                "dataset": "three frozen 0050 development views",
                "interval": "2010–2024",
                "purpose": "existing calendar and window masks; no new values/labels/performance",
                "reservation": "previously engineering/development exposed",
            },
            {
                "dataset": "TWSE rules and reference documents",
                "interval": "source-dependent",
                "purpose": "official historical rule evidence",
                "reservation": "public documents only",
            },
        ],
    )
    # Outcome-independent runs of calendar coverage with complete official OHLCV in known open sessions.
    audited = rows(PRIOR / "calendar-reconciliation.csv")
    good = lambda r: r["status"] in ("TRADABLE_VALID", "MARKET_CLOSED")
    subintervals = []
    for qualified, run in groupby(audited, key=good):
        span = list(run)
        known = sum(r["market_status"] == "OPEN" for r in span)
        both = sum(r["status"] == "TRADABLE_VALID" for r in span)
        subintervals.append(
            {
                "begin": span[0]["date"],
                "end": span[-1]["date"],
                "all_calendar_slots_classified_with_observations": qualified,
                "known_open": known,
                "known_open_with_0050": both,
                "coverage": both / known if known else None,
                "strict_PIT_qualified": 0,
            }
        )
    write(seal, "verified-subinterval-coverage.csv", subintervals)
    routes = Counter()
    for r in rows(seal / "pit-route-qualification.csv"):
        routes[r["route"]] += int(r["observations"])
    sample = rows(seal / "sample-sufficiency.csv")
    assert routes["PITB"] == routes["PITA"] == 0 and len(sample) == 972
    assert all(r["new_PIT_eligible"] == "0" for r in sample)
    inherited = len(rows(seal / "inherited-corporate-vintage-evidence.csv"))
    assert inherited == 18
    dump(
        seal,
        "verification.json",
        {
            "protected_head": protected["head"],
            "protected_refs_match_archive": True,
            "formal_E09_metadata_only": True,
            "regression_passed": tests,
            "stage_A_oracle": 17,
            "protected_engineering_artifacts_byte_match": matches,
            "rebuilt_files_identical": len(evidence[0]),
            "R03A_archive_restoration_verified": index["r03a"]["recovered_files"],
            "sample_combinations": len(sample),
            "PIT_routes_field_by_contract_observations": dict(routes),
            "inherited_final_amounts_PITA": inherited,
            "strict_PIT_new_observation_count": 0,
            "training_new_observation_count": 0,
            "cutoff_adopted": None,
            "stage_B_authorized": False,
            "A-G7": "OWNER_REVIEW_PENDING",
        },
    )
    dump(
        seal,
        "manifest.json",
        {
            "ID": "R04-Stage-A-v1.0",
            "branch": "research/r04-stage-a",
            "commit_base": protected["head"],
            "candidate_uncommitted": True,
            "prior_input_seal": sha(PRIOR / "SHA256SUMS"),
            "prior_archive_checksum": index["r03a"]["sha256"],
            "deterministic_replay_sha256": evidence[0],
            "sources_sha256": {
                str(f): sha(f)
                for f in sorted(
                    [
                        *Path("scripts").glob("r04*.py"),
                        *C.iterdir(),
                        Path("tests/test_r04_pit.py"),
                        Path("decisions/ADR-031.md"),
                    ]
                )
            },
            "official_document_sha256": {
                str(f.relative_to(seal)): sha(f)
                for f in sorted((seal / "raw-documents").iterdir())
            },
        },
    )
    paths = [f for f in sorted(seal.rglob("*")) if f.is_file()]
    (seal / "SHA256SUMS").write_text(
        "".join(f"{sha(f)}  {f.relative_to(seal)}\n" for f in paths)
    )
    for f in paths:
        f.chmod(0o400)


if __name__ == "__main__":
    main()
