"""Strict registry utilities. No model fit, strategy evaluation or remote ingestion."""

from dataclasses import dataclass
from datetime import UTC, datetime, time
from decimal import Decimal
from itertools import pairwise
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Version:
    revision_id: str
    observation_at: datetime
    effective_at: datetime
    retrieved_at: datetime
    source_hash: str
    timestamp_precision: str
    availability_evidence: str = ""
    published_at: datetime | None = None
    available_at: datetime | None = None
    supersedes_id: str | None = None

    def bound(self, decisions, timezone):
        if not self.availability_evidence or self.timestamp_precision in ("T0", "T1"):
            return None
        if self.timestamp_precision == "T2" and self.published_at:
            day = self.published_at.astimezone(timezone).date()
            result = next(
                (d for d in decisions if d.astimezone(timezone).date() > day), None
            )
        elif self.timestamp_precision == "T3" and self.published_at:
            result = self.published_at
        elif self.timestamp_precision == "T4":
            result = max(self.retrieved_at, self.published_at or self.retrieved_at)
        else:
            return None
        return max(result, self.available_at or result) if result else None


def as_of(versions, cutoff, decisions, timezone):
    eligible = [
        (bound, v)
        for v in versions
        if v.observation_at <= cutoff
        and (bound := v.bound(decisions, timezone)) is not None
        and bound <= cutoff
    ]
    ids = {v.supersedes_id for _, v in eligible if v.supersedes_id}
    unsuperseded = [(bound, v) for bound, v in eligible if v.revision_id not in ids]
    if not unsuperseded:
        return None
    latest = max(v.observation_at for _, v in unsuperseded)
    candidates = [v for _, v in unsuperseded if v.observation_at == latest]
    if len(candidates) != 1:
        raise ValueError("conflicting current versions")
    return candidates[0]


def close_at(day, market, hour, minute=0):
    return datetime.combine(day, time(hour, minute), ZoneInfo(market)).astimezone(UTC)


def mature(end, bounds):
    return None if any(v is None for v in bounds) else max([end, *bounds])


def supported_bar(row):
    try:
        o, h, low, c, vol = (
            Decimal(row[k]) for k in ("open", "high", "low", "close", "volume")
        )
        return all(x.is_finite() for x in (o, h, low, c, vol)) and (
            0 < low <= min(o, c) <= max(o, c) <= h and vol >= 0 and vol == int(vol)
        )
    except (ArithmeticError, KeyError, ValueError):
        return False


def span(intervals):
    """Closed calendar-session intervals. A shared endpoint counts as overlap."""
    ordered = sorted(intervals, key=lambda x: (x[1], x[0]))
    chosen = []
    for item in ordered:
        if item[1] < item[0]:
            raise ValueError("reversed interval")
        if not chosen or item[0] > chosen[-1][1]:
            chosen.append(item)
    return chosen


def overlap_fraction(intervals):
    adjacent = list(pairwise(intervals))
    return (
        sum(max(l1, l2) <= min(r1, r2) for (l1, r1), (l2, r2) in adjacent)
        / len(adjacent)
        if adjacent
        else None
    )


def scale_dependencies(actions, start, end):
    """Ratios and normalized rolling quantities cancel index factors at/before start."""
    return set().union(*(ids for i, ids in actions.items() if start < i <= end))


def causal_dependencies(input_dependencies, valid, confirmations):
    """Conservative support for decisions involving pending confirmation and active state.

    Only an observed reset establishes independence from all previous input versions.
    A numeric confirmation under final amounts cannot certify its own independence.
    """
    propagated = set()
    for dependencies, present in zip(input_dependencies, valid, strict=True):
        if not present:
            propagated.clear()
        else:
            propagated.update(dependencies)
        yield frozenset(propagated)


def backward_join(versions, cutoff, decisions, timezone, source_sessions):
    """Return acquisition-qualified observation, age and source-session distance."""
    selected = as_of(versions, cutoff, decisions, timezone)
    if selected is None:
        return None
    age = cutoff - selected.observation_at
    sessions = sum(
        selected.observation_at < stamp <= cutoff for stamp in source_sessions
    )
    return selected, age, sessions


def permitted_access(access_class, purpose):
    return access_class in {"development", "synthetic"} and purpose in {
        "audit",
        "engineering",
        "development",
    }


def membership_as_of(membership, cutoff, decisions, timezone):
    """Absent evidence stays unknown, including modern lists for an older decision."""
    return as_of(
        [v for v in membership if v.effective_at <= cutoff], cutoff, decisions, timezone
    )
