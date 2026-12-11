"""Distribution completeness and independent point-in-time qualification."""

from scripts.r03_announcements import verified_final
from scripts.r03a_core import R03, numeric, official_cash, read, unique, write


def quality(occurs, amount, publication, complete_versions):
    return {
        "C1": bool(occurs),
        "C2": bool(occurs and amount),
        "C3": bool(occurs and amount and publication),
        "C4": bool(occurs and amount and publication and complete_versions),
    }


def audit_actions(out, sources, dates):
    vendor = unique(
        [
            row | {"date": row["effective"]}
            for row in read(R03 / "extension-actions.csv")
            if "2010-01-01" <= row["effective"] <= "2017-12-31"
        ],
        "date",
    )
    found = sources.get("cash-register")
    if found:
        meta, path = found
        authoritative = official_cash(path.read_text())
    else:
        meta = {}
        authoritative = {}
    archived = R03 / "raw-snapshots/extension/twse-divhist.raw"
    archived_rows = official_cash(archived.read_text())
    if not authoritative:
        from scripts.r03a_core import digest

        authoritative = archived_rows
        meta = {"sha256": digest(archived)}
    candidate = []
    revisions = []
    split = sources.get("split-issuer")
    for day in sorted(vendor.keys() | authoritative.keys()):
        left, right = authoritative.get(day), vendor.get(day)
        consistent = bool(
            left
            and right
            and left["cash"] == numeric(right["cash_per_unit"])
            and left["payment"] == right["payment"]
        )
        occurs = bool(left)
        publication = None
        if left and left["cash"] is not None:
            for lag in (2, 3):
                filing = sources.get(f"action-{day}-{lag}")
                if not filing:
                    continue
                evidence, raw = filing
                published = verified_final(
                    raw.read_text(errors="replace"), day, str(left["cash"])
                )
                if published is not None:
                    revision_id = f"0050:{day}:final"
                    prior = next(
                        (r for r in revisions if r["revision_id"] == revision_id), None
                    )
                    if prior:
                        if prior["published_at"] != published.isoformat():
                            raise ValueError("conflicting final filing publication")
                        continue
                    publication = published
                    revisions.append(
                        {
                            "action_id": f"0050-dividend-{day}",
                            "revision_id": revision_id,
                            "supersedes_id": "",
                            "observation_at": day,
                            "effective_at": day,
                            "published_at": published.isoformat(),
                            "available_at": published.isoformat(),
                            "retrieved_at": evidence["at"],
                            "timestamp_precision": "T3",
                            "availability_evidence": filing[0]["url"],
                            "source_hash": evidence["sha256"],
                            "amount": str(left["cash"]),
                            "version_role": "final confirmed",
                        }
                    )
        record = {
            "action_id": f"0050-dividend-{day}",
            "action_type": "cash_distribution",
            "effective_ex_date": day,
            "official_gross_cash_per_pre_ex_beneficiary_unit": left["cash"]
            if left
            else None,
            "vendor_gross_cash": right["cash_per_unit"] if right else None,
            "payment_date_official": left["payment"] if left else None,
            "payment_date_vendor": right["payment"] if right else None,
            "source_evidence": meta.get("sha256"),
            "vendor_source_row_date": right["source_row_date"] if right else None,
            "status": "EXACT_MATCH"
            if consistent
            else "UNEXPLAINED_DIFFERENCE"
            if left and right
            else "OFFICIAL_ONLY"
            if left
            else "VENDOR_ONLY",
            "initial_publication": "",
            "independent_market_session_evidence": day in dates,
            "complete_revision_chain": False,
            "actual_credit_timestamp": "",
            "final_publication": publication.isoformat() if publication else "",
        }
        candidate.append(record | quality(occurs, consistent, publication, False))
    universe = {
        "events": len(candidate),
        "cash_registry_fetched": bool(found),
        "archived_registry_matches_current": authoritative == archived_rows,
        "matches": sum(r["status"] == "EXACT_MATCH" for r in candidate),
        "split_snapshot": split[0]["sha256"] if split else "",
        "split_basis": "2025 official split known separately; vendor empty and no earlier action identified; historical negative completeness unverified",
        "scope_qualification": "restricted pending split/unsupported action completeness, exact announcement versions and historical market vintage",
    }
    write(out, "corporate-action-reconciliation.csv", candidate)
    write(out, "corporate-action-qualification.csv", candidate)
    write(out, "corporate-action-pit.csv", candidate)
    if not revisions:
        revisions = [
            {
                "action_id": "",
                "revision_id": "",
                "version_role": "no original matching final recovered",
            }
        ]
    write(out, "corporate-action-revisions.csv", revisions)
    return candidate, universe
