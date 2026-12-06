"""Forward labels, purged folds, and paired classification diagnostics."""

from bisect import bisect_left, bisect_right
from collections import Counter
from fractions import Fraction
from math import floor
from random import Random
from statistics import mean

from scripts.m3b_model import CLASSES, classify

HORIZON = 5
GAPS = (0, 5)
THRESHOLD = Fraction(1, 50)
BLOCK_SIZE = 20
BOOTSTRAP_DRAWS = 2000
BOOTSTRAP_SEED = 1326
MIN_VALID_DRAWS = 1000


def fixed_class(score, *, inclusive):
    magnitude = abs(score)
    if magnitude > THRESHOLD or (inclusive and magnitude == THRESHOLD):
        return "BULL" if score > 0 else "BEAR"
    return "FLAT"


def forward_rows(features):
    """Use causal M2 data at confirmation to form a separate E06 target."""
    for i, row in enumerate(features):
        confirm = i + HORIZON
        future = features[confirm] if confirm < len(features) else None
        target = None
        if future is None:
            reason = "tail_unconfirmed"
        elif any(not r["bar_present"] for r in features[i : confirm + 1]):
            reason = "gap_to_confirmation"
        elif future["regime_return"] is None:
            reason = "incomplete_20_session_return"
        else:
            target = fixed_class(future["regime_return"], inclusive=False)
            reason = None
        yield {
            "symbol": row["symbol"],
            "signal_at": row["date"],
            "feature_available_at": row["feature_available_at"],
            "score": row["displacement"],
            "label": target,
            "confirmed_at": future["date"] if target else None,
            "label_available_through": future["date"] if target else None,
            "unknown_reason": reason,
        }


def fold_indices(sessions, fold):
    start = bisect_left(sessions, fold["train_start"])
    validation = bisect_left(sessions, fold["validation_start"])
    end = bisect_right(sessions, fold["validation_end"])
    return start, validation, end


def training_reason(index, available, validation_start, gap):
    if index >= validation_start:
        return "outside_training"
    if available is None:
        return "unknown_label"
    if available < index:
        return "invalid_availability"
    if available >= validation_start - gap:
        return "cross_boundary" if available >= validation_start else "purge_gap"
    return None


def select_rows(rows, sessions, bounds, gap):
    indices = {session: i for i, session in enumerate(sessions)}
    start, validation, end = bounds
    included = {"train": [], "validation": []}
    evidence = []
    for i in range(start, end):
        row = rows[i]
        side = "train" if i < validation else "validation"
        available = indices.get(row["label_available_through"])
        if row["label"] is None:
            reason = "unknown_label"
        elif (
            row["signal_at"] != sessions[i]
            or available is None
            or available != i + HORIZON
            or row["confirmed_at"] != row["label_available_through"]
        ):
            reason = "invalid_availability"
        elif (
            row["score"] is not None and row["feature_available_at"] != row["signal_at"]
        ):
            reason = "late_or_invalid_feature"
        elif side == "train":
            reason = training_reason(i, available, validation, gap)
        else:
            reason = "validation_label_after_fold" if available >= end else None
        if reason is None and row["score"] is None:
            reason = "missing_feature"
        if reason is None:
            included[side].append(i)
        evidence.append(
            {
                "partition": side,
                "signal_at": row["signal_at"],
                "status": reason or "eligible",
                "label_available_through": row["label_available_through"],
                "label": row["label"] if reason is None else None,
            }
        )
    return included, evidence


def class_counts(labels):
    counts = Counter(labels)
    return {name: counts[name] for name in CLASSES}


def blocks(indices):
    count = 0
    next_start = 0
    for i in indices:
        if i >= next_start:
            count += 1
            next_start = i + HORIZON
    return count


def classification(truth, predicted):
    actual, estimates = class_counts(truth), class_counts(predicted)
    tp = class_counts(a for a, b in zip(truth, predicted, strict=True) if a == b)
    per_class = {
        key: {
            "actual": actual[key],
            "predicted": estimates[key],
            "tp": tp[key],
            "precision": tp[key] / estimates[key] if estimates[key] else None,
            "recall": tp[key] / actual[key] if actual[key] else None,
        }
        for key in CLASSES
    }
    balanced = (
        mean(Fraction(tp[key], actual[key]) for key in CLASSES)
        if all(actual.values())
        else None
    )
    return balanced, per_class


def probability_diagnostics(truth, probabilities):
    bins = [[0, 0.0, 0] for _ in range(10)]
    brier = 0.0
    for label, vector in zip(truth, probabilities, strict=True):
        brier += sum(
            (p - (name == label)) ** 2 for name, p in zip(CLASSES, vector, strict=True)
        )
        chosen = classify(vector)
        confidence = vector[CLASSES.index(chosen)]
        bin_values = bins[min(int(confidence * 10), 9)]
        bin_values[0] += 1
        bin_values[1] += confidence
        bin_values[2] += chosen == label
    reliability = [
        {
            "lower": index / 10,
            "upper": (index + 1) / 10,
            "count": n,
            "mean_confidence": confidence / n if n else None,
            "accuracy": correct / n if n else None,
        }
        for index, (n, confidence, correct) in enumerate(bins)
    ]
    return brier / len(truth) if truth else None, reliability


def percentile(sorted_values, quantile):
    index = (len(sorted_values) - 1) * quantile
    lower = floor(index)
    return sorted_values[lower] + (
        sorted_values[min(lower + 1, len(sorted_values) - 1)] - sorted_values[lower]
    ) * (index - lower)


def paired_bootstrap(folds):
    result = {
        "seed": BOOTSTRAP_SEED,
        "block": BLOCK_SIZE,
        "attempts": BOOTSTRAP_DRAWS,
        "valid_draws": 0,
        "lower_95": None,
        "upper_95": None,
        "reason": "no_qualified_folds",
    }
    if not folds:
        return result
    rng = Random(BOOTSTRAP_SEED)
    encoded = [
        [
            (CLASSES.index(actual), int(actual == model) - int(actual == rule))
            for actual, rule, model in rows
        ]
        for rows in folds
    ]
    draws = []
    for _ in range(BOOTSTRAP_DRAWS):
        fold_deltas = []
        for fold in encoded:
            length = len(fold)
            count, difference = [0] * 3, [0] * 3
            for offset in range(0, length, BLOCK_SIZE):
                start = rng.randrange(length)
                for step in range(min(BLOCK_SIZE, length - offset)):
                    label, delta = fold[(start + step) % length]
                    count[label] += 1
                    difference[label] += delta
            fold_deltas.append(
                mean(d / n for d, n in zip(difference, count, strict=True))
                if all(count)
                else None
            )
        if all(value is not None for value in fold_deltas):
            draws.append(mean(fold_deltas))
    result["valid_draws"] = len(draws)
    if len(draws) < MIN_VALID_DRAWS:
        result["reason"] = "fewer_than_1000_valid_draws"
    else:
        draws.sort()
        result.update(
            lower_95=percentile(draws, 0.025),
            upper_95=percentile(draws, 0.975),
            reason=None,
        )
    return result
