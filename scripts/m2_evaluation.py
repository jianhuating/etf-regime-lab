"""Event matching and diagnostics on common, observable comparison dates."""

from collections import defaultdict

from scripts.m2_features import DIRECTIONS, RULES


def match_events(actual, predicted, tolerance):
    """Match (session_index, stable_id) pairs in chronological order."""
    actual = sorted(actual)
    predicted = sorted(predicted)
    # A valid crossing pair can be uncrossed without increasing absolute cost.
    # Keep two suffix rows and compare IDs only after cardinality and distance.
    empty = (0, 0, ())
    suffix = [empty] * (len(predicted) + 1)
    for truth in reversed(actual):
        row = [empty] * (len(predicted) + 1)
        for j in range(len(predicted) - 1, -1, -1):
            estimate = predicted[j]
            best = min(suffix[j], row[j + 1])
            gap = abs(truth[0] - estimate[0])
            if gap <= tolerance:
                count, cost, pairs = suffix[j + 1]
                best = min(best, (count - 1, cost + gap, ((truth, estimate), *pairs)))
            row[j] = best
        suffix = row
    return suffix[0][2]


def ratio(numerator, denominator, reason):
    return (numerator / denominator, None) if denominator else (None, reason)


def evaluate(sessions, labels, candidates, settings):
    index = {date: i for i, date in enumerate(sessions)}
    by_label = defaultdict(list)
    by_candidate = defaultdict(list)
    eligible = defaultdict(set)
    for row in labels:
        by_label[row["symbol"], row["type"]].append(row)
    for row in candidates:
        group = row["symbol"], row["type"], row["experiment"]
        by_candidate[*group, row["variant"]].append(row)
        if row["eligible"]:
            eligible[*group, row["date"]].add(row["variant"])

    metrics, matches = [], []
    for symbol in settings.symbols:
        for event_type, directions in DIRECTIONS.items():
            actual = by_label[symbol, event_type]
            known = {row["date"] for row in actual if row["status"] != "unknown"}
            for experiment, variants in RULES.items():
                group = symbol, event_type, experiment
                comparable = {
                    date
                    for date in known
                    if len(eligible.get((*group, date), ())) == len(variants)
                }
                for variant in variants:
                    predictions = by_candidate[*group, variant]
                    for direction in directions:
                        truths = {
                            (index[row["date"]], row["event_id"]): row
                            for row in actual
                            if row["direction"] == direction
                            and row["date"] in comparable
                        }
                        estimates = {
                            (index[row["date"]], row["candidate_id"]): row
                            for row in predictions
                            if row["direction"] == direction
                            and row["date"] in comparable
                        }
                        pairs = match_events(
                            truths, estimates, settings.matching_tolerance
                        )
                        matched = len(pairs)
                        ppv, ppv_na = ratio(
                            matched, len(estimates), "no eligible predictions"
                        )
                        recall, recall_na = ratio(
                            matched, len(truths), "no eligible true events"
                        )
                        f1, f1_na = ratio(
                            2 * matched,
                            len(estimates) + len(truths),
                            "no eligible predictions or true events",
                        )
                        coverage, coverage_na = ratio(
                            len(comparable), len(known), "no known label dates"
                        )
                        identity = {
                            "symbol": symbol,
                            "type": event_type,
                            "direction": direction,
                            "experiment": experiment,
                            "variant": variant,
                        }
                        metrics.append(
                            identity
                            | {
                                "known_dates": len(known),
                                "unknown_dates": len(sessions) - len(known),
                                "evaluated_dates": len(comparable),
                                "coverage": coverage,
                                "coverage_na_reason": coverage_na,
                                "known_true_events": sum(
                                    row["direction"] == direction for row in actual
                                ),
                                "true_events": len(truths),
                                "predictions": len(estimates),
                                "excluded_predictions": sum(
                                    row["direction"] == direction for row in predictions
                                )
                                - len(estimates),
                                "matched": matched,
                                "false_alarms": len(estimates) - matched,
                                "missed_events": len(truths) - matched,
                                "precision": ppv,
                                "precision_na_reason": ppv_na,
                                "recall": recall,
                                "recall_na_reason": recall_na,
                                "f1": f1,
                                "f1_na_reason": f1_na,
                            }
                        )
                        for truth, estimate in pairs:
                            event, pred = truths[truth], estimates[estimate]
                            matches.append(
                                identity
                                | {
                                    "event_id": event["event_id"],
                                    "candidate_id": pred["candidate_id"],
                                    "event_at": event["event_at"],
                                    "confirmed_at": event["confirmed_at"],
                                    "predicted_at": pred["date"],
                                    "event_delay_sessions": estimate[0] - truth[0],
                                    "confirmation_delay_sessions": estimate[0]
                                    - index[event["confirmed_at"]],
                                }
                            )
    return metrics, matches
