"""Verify the frozen M3A examples using the production rules and ledger."""

import json
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

from scripts.m1a_inputs import Bar
from scripts.m3a_folds import training_status
from scripts.m3a_rules import RULES, UNKNOWN, execute_policy, next_state


def verify_oracle(path, config, entry, exit_threshold):
    oracle = json.loads(path.read_text(encoding="utf-8"))
    for rule in RULES:
        actual = []
        state = UNKNOWN
        for value in oracle["score_path"]:
            score = Fraction(value) if value is not None else None
            state = next_state(rule, state, score, entry, exit_threshold)
            actual.append(state)
        if actual != oracle[rule]:
            raise ValueError(f"M3A oracle state path mismatch for {rule}")

    case = oracle["execution_case"]
    sessions = [date(2000, 1, 3) + timedelta(days=i) for i in range(len(case["open"]))]
    indices = {session.isoformat(): i for i, session in enumerate(sessions, 1)}
    bars = {
        (config.traded_symbol, session): Bar(Decimal(open_), Decimal(close), True)
        for session, open_, close in zip(
            sessions, case["open"], case["close"], strict=True
        )
        if open_ is not None
    }
    scores = [
        (Fraction(value), None) if value is not None else (None, "missing_bar")
        for value in case["hysteresis_score"]
    ]
    zero_cost = replace(
        config,
        starting_cash=Decimal(case["starting_cash"]),
        commission_per_fill=Decimal(0),
        slippage=Decimal(0),
    )
    daily, fills = execute_policy(
        "hysteresis", sessions, scores, bars, {}, zero_cost, entry, exit_threshold
    )
    actual_fills = [
        [indices[r["date"]], r["side"], r["quantity"], r["raw_price"]] for r in fills
    ]
    expected_fills = [
        [index, side, qty, Decimal(price)]
        for index, side, qty, price in case["expected_open_fills"]
    ]
    if (
        actual_fills != expected_fills
        or [r["shares"] for r in daily] != case["expected_end_of_day_shares"]
        or [r["nav"] for r in daily] != list(map(Decimal, case["expected_nav"]))
    ):
        raise ValueError("M3A oracle suspension execution mismatch")

    fold = oracle["walk_forward_case"]
    start = fold["validation_start_session"]
    candidates = fold["candidate_training_rows"]
    calendar = {
        i: i
        for i in range(
            1, max(start, *(r["label_available_through"] or 0 for r in candidates)) + 1
        )
    }
    eligible = []
    for item in candidates:
        origin, through = item["event_at"], item["label_available_through"]
        row = {
            "date": origin,
            "label_available_through": through,
            "status": "unknown" if through is None else "negative",
            "event_at": None,
            "confirmed_at": None,
        }
        if training_status(row, calendar, start) == "eligible":
            eligible.append(origin)
    if eligible != fold["expected_eligible_training_sessions"]:
        raise ValueError("M3A oracle walk-forward mismatch")
    return {
        "oracle_verified": True,
        "state_checks": len(RULES) * len(oracle["score_path"]),
        "fill_checks": len(fills),
        "nav_checks": len(daily),
        "eligible_training_sessions": eligible,
    }
