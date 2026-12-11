"""Stage A evidence classification and descriptive clock functions."""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")


def applies(day, earliest, latest):
    """Both ends must have an evidence-backed effective date."""
    return bool(earliest and latest and earliest <= day <= latest)


def local_at(day, hm):
    return datetime.combine(date.fromisoformat(day), time.fromisoformat(hm), TZ)


def decision(contract, anchor_day, next_session, calendar_valid):
    """DC0 is only a displayed nominal time; the original close event remains frozen."""
    hm = {"DC0": "13:30", "DC1": "18:00", "DC2": "22:00", "DC3": "08:30"}[contract]
    day = next_session if contract == "DC3" else anchor_day
    return local_at(day, hm) if calendar_valid and day else None


def conservative_bound(precision, publication, decisions, extra_bound=None):
    if precision in ("T0", "T1") or publication is None:
        return None
    if precision == "T2":
        source_day = publication.astimezone(TZ).date()
        after = [d for d in decisions if d.astimezone(TZ).date() > source_day]
        publication = min(after) if after else None
    if publication is None:
        return None
    return max(publication, extra_bound) if extra_bound else publication


def classify(gates, candidate_route, missing_or_conflicting=False):
    if len(gates) != 6:
        raise ValueError("all six evidence gates must be present")
    if missing_or_conflicting:
        return "PITX"
    if candidate_route in ("PITA", "PITB") and all(g is True for g in gates):
        return candidate_route
    return "PITC"


def observable(formation, production, publication, availability, cutoff):
    """Processing and publication clocks are separate evidence."""
    events = (formation, production, publication, availability)
    return (
        cutoff is not None
        and all(t is not None for t in events)
        and tuple(sorted(events)) == events
        and availability <= cutoff
    )


def compatible(cutoff, opening):
    return bool(cutoff and opening and cutoff < opening)


def common_mask(*masks):
    return set.intersection(*(set(m) for m in masks)) if masks else set()


def maturity(outcome, required_availability):
    return (
        max([outcome, *required_availability])
        if outcome is not None and all(t is not None for t in required_availability)
        else None
    )


def greedy_windows(windows):
    last = ""
    selected = 0
    for start, end, key in sorted(windows, key=lambda r: (r[1], r[0], r[2])):
        del key
        if end < start:
            raise ValueError("reversed interval")
        if start > last:
            last = end
            selected += 1
    return selected


def utc_iso(ts):
    return ts.astimezone(UTC).isoformat() if ts else ""
