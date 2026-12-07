"""Paired daily returns, circular bootstrap and the pre-registered E09 gate."""

from decimal import Decimal
from fractions import Fraction
from itertools import accumulate
from random import Random

from scripts.m1a_inputs import number

SEED = 1326
BLOCK_LENGTH = 20
DRAWS = 2000
ANNUAL_SESSIONS = 252
MIN_SESSIONS = 250
MIN_ROUND_TRIPS = 10


def daily_returns(nav, capital):
    prior = capital
    for value in nav:
        if prior <= 0 or value < 0:
            raise ValueError(
                "NAV observations must be nonnegative with a positive return denominator"
            )
        yield value / prior - 1
        prior = value


def paired_days(candidate, benchmark, sessions):
    if len(set(sessions)) != len(sessions) or sessions != sorted(sessions):
        raise ValueError("common sessions must be unique and chronological")
    if any(
        [row["date"] for row in rows] != sessions for rows in (candidate, benchmark)
    ):
        raise ValueError("candidate and benchmark must match the common date sequence")
    return [
        {
            "date": left["date"],
            "candidate_return": left["daily_return"],
            "benchmark_return": right["daily_return"],
            "delta": left["daily_return"] - right["daily_return"],
        }
        for left, right in zip(candidate, benchmark, strict=True)
    ]


def to_decimal(value):
    return Decimal(value.numerator) / Decimal(value.denominator)


def annualized_delta(differences):
    if not differences:
        return None
    return to_decimal(
        sum(map(Fraction, differences)) * Fraction(ANNUAL_SESSIONS, len(differences))
    )


def percentile(sorted_values, q):
    index = (len(sorted_values) - 1) * q
    low, remainder = divmod(index.numerator, index.denominator)
    weight = Fraction(remainder, index.denominator)
    return (
        sorted_values[low] * (1 - weight)
        + sorted_values[min(low + 1, len(sorted_values) - 1)] * weight
    )


def bootstrap(differences, *, seed=SEED, block_length=BLOCK_LENGTH, draws=DRAWS):
    """Resample paired differences by uniformly selecting circular block starts."""
    values = list(map(Fraction, differences))
    n = len(values)
    result = {
        "seed": seed,
        "block_length": block_length,
        "draws": draws,
        "annual_sessions": ANNUAL_SESSIONS,
        "sessions": n,
        "annualized_delta": annualized_delta(values),
        "ci95": None,
        "reason": None if n else "no_paired_returns",
    }
    if not n:
        return result
    if min(block_length, draws) < 1:
        raise ValueError("bootstrap block length and draws must be positive")
    rng = Random(seed)
    prefix = list(accumulate(values * 2, initial=Fraction(0)))
    widths = [min(block_length, n - offset) for offset in range(0, n, block_length)]
    scale = Fraction(ANNUAL_SESSIONS, n)
    samples = []
    for _ in range(draws):
        total = Fraction(0)
        for width in widths:
            start = rng.randrange(n)
            total += prefix[start + width] - prefix[start]
        samples.append(total * scale)
    samples.sort()
    result["ci95"] = [
        to_decimal(percentile(samples, q)) for q in (Fraction(1, 40), Fraction(39, 40))
    ]
    return result


def completed_round_trips(fills):
    complete = 0
    held = False
    for fill in fills:
        if fill["side"] == "buy":
            held = True
        elif fill["side"] == "sell" and held:
            complete += 1
            held = False
    return complete


def evaluate_gate(inputs):
    reasons = []
    if inputs.get("sound_data_and_execution") is not True:
        reasons.append("data_or_execution_evidence_insufficient")
    if inputs.get("sessions", 0) < MIN_SESSIONS:
        reasons.append("fewer_than_250_sessions")
    if inputs.get("completed_round_trips", 0) < MIN_ROUND_TRIPS:
        reasons.append("fewer_than_10_completed_round_trips")
    required = (
        "annualized_delta",
        "candidate_drawdown",
        "benchmark_drawdown",
        "double_cost_delta",
        "extra_delay_delta",
    )
    missing = [key for key in required if inputs.get(key) is None]
    if missing:
        reasons.extend(f"missing_{key}" for key in missing)
    if reasons:
        return {"decision": "insufficient_evidence", "reasons": reasons}

    point, candidate, benchmark, double, delay = (
        number(inputs[key], key) for key in required
    )
    failures = [
        name
        for failed, name in (
            (point < Decimal("0.01"), "annualized_delta_below_1pp"),
            (candidate > Decimal("0.15"), "candidate_drawdown_above_15pct"),
            (candidate - benchmark > Decimal("0.05"), "drawdown_gap_above_5pp"),
            (double < 0, "double_cost_reverses_gain"),
            (delay < 0, "extra_delay_reverses_gain"),
        )
        if failed
    ]
    if failures:
        return {"decision": "no_go", "reasons": failures}
    ci_lower = inputs.get("ci95_lower")
    if ci_lower is None:
        return {"decision": "insufficient_evidence", "reasons": ["missing_ci95_lower"]}
    if number(ci_lower, "ci95_lower") <= 0:
        return {
            "decision": "insufficient_evidence",
            "reasons": ["ci95_lower_not_positive"],
        }
    return {"decision": "go", "reasons": []}
