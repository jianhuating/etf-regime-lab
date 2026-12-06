"""M3A state rules and next-open policy execution."""

from decimal import Decimal
from fractions import Fraction
from statistics import mean

from scripts.m1a_ledger import Position
from scripts.m2_evaluation import match_events
from scripts.m2_features import decimal_text

RULES = ("two_state", "three_state", "hysteresis")
UNKNOWN = "unknown"


def next_state(rule, previous, score, entry, exit_threshold):
    if score is None:
        return UNKNOWN
    if rule == "two_state":
        return "BULL" if score > 0 else "BEAR"
    if rule == "hysteresis":
        if previous == "BULL":
            return "FLAT" if score <= exit_threshold else "BULL"
        if previous == "BEAR":
            return "FLAT" if score >= -exit_threshold else "BEAR"
    if score >= entry:
        return "BULL"
    if score <= -entry:
        return "BEAR"
    return "FLAT"


def execute_policy(
    rule, sessions, scores, bars, actions, config, entry, exit_threshold
):
    symbol = config.traded_symbol
    position = Position(config.starting_cash)
    state, target, target_index, exit_pending = UNKNOWN, False, None, False
    daily, fills = [], []
    for index, (session, (score, reason)) in enumerate(
        zip(sessions, scores, strict=True)
    ):
        bar = bars.get((symbol, session))
        open_available = bar is not None and bar.open_available
        position.apply_actions(symbol, session, actions, False)
        paid = position.pay_dividends(session, before_open=True)
        open_target = target
        deferred = not open_available and open_target != bool(position.shares)
        fill = position.trade(open_target, bar, config, rule, symbol, session)
        if fill:
            fills.append(
                fill
                | {
                    "target_at": sessions[target_index],
                    "delay_sessions": index - target_index,
                }
            )
        if exit_pending and not position.shares:
            exit_pending = False
        if bar:
            position.mark = bar.close
        paid += position.pay_dividends(session, before_open=False)
        state = next_state(rule, state, score, entry, exit_threshold)
        if state == UNKNOWN and position.shares:
            exit_pending = True
        target_after_close = state == "BULL" and not exit_pending
        if target_after_close != target:
            target_index = index
        target = target_after_close
        value = position.shares * (position.mark or Decimal(0))
        daily.append(
            {
                "symbol": symbol,
                "strategy": rule,
                "date": session,
                "score": decimal_text(score),
                "state": state,
                "unknown_reason": reason,
                "open_available": open_available,
                "open_target": int(open_target),
                "target_after_close": int(target),
                "exit_pending": exit_pending,
                "deferred_open": deferred,
                "shares": position.shares,
                "exposed": bool(position.shares),
                "market_value": value,
                "stale_mark": position.mark is not None and bar is None,
                "cash": position.cash,
                "nav": position.cash + value,
                "dividend_paid": paid,
            }
        )
    return daily, fills


def state_transitions(daily, window):
    previous = None
    transitions = []
    for index, row in enumerate(daily):
        state = row["state"]
        if state == UNKNOWN:
            previous = None
            continue
        if previous is not None and state != previous:
            return_date = elapsed = None
            for elapsed_days, later in enumerate(
                daily[index + 1 : index + window + 1], 1
            ):
                if later["state"] == UNKNOWN:
                    break
                if later["state"] == previous:
                    return_date = later["date"]
                    elapsed = elapsed_days
                    break
            transitions.append(
                {
                    "symbol": row["symbol"],
                    "strategy": row["strategy"],
                    "date": row["date"],
                    "session_index": index,
                    "previous": previous,
                    "state": state,
                    "whipsaw": return_date is not None,
                    "return_date": return_date,
                    "whipsaw_elapsed_sessions": elapsed,
                }
            )
        previous = state
    return transitions


def transition_delays(symbol, by_policy, sessions, tolerance):
    reference = by_policy["three_state"]
    for rule in ("two_state", "hysteresis"):
        for destination in ("BULL", "FLAT", "BEAR"):
            actual = [
                row["session_index"] for row in reference if row["state"] == destination
            ]
            candidate = [
                row["session_index"]
                for row in by_policy[rule]
                if row["state"] == destination
            ]
            pairs = match_events(
                [(i, str(i)) for i in actual],
                [(i, str(i)) for i in candidate],
                tolerance,
            )
            paired_reference = {a[0] for a, _ in pairs}
            paired_candidate = {b[0] for _, b in pairs}
            for old, new in [
                *((a[0], b[0]) for a, b in pairs),
                *((i, None) for i in actual if i not in paired_reference),
                *((None, i) for i in candidate if i not in paired_candidate),
            ]:
                yield {
                    "symbol": symbol,
                    "strategy": rule,
                    "destination": destination,
                    "reference_date": sessions[old] if old is not None else None,
                    "rule_date": sessions[new] if new is not None else None,
                    "signed_delay_sessions": new - old
                    if old is not None and new is not None
                    else None,
                }


def report(symbol, rule, daily, fills, transitions=None):
    nav = [row["nav"] for row in daily]
    traded = sum((fill["price"] * fill["quantity"] for fill in fills), Decimal(0))
    delays = [fill["delay_sessions"] for fill in fills if "delay_sessions" in fill]
    return {
        "symbol": symbol,
        "strategy": rule,
        "sessions": len(daily),
        "first_close_nav": daily[0]["nav"],
        "final_nav": nav[-1],
        "exposed_sessions": sum(row["shares"] > 0 for row in daily),
        "exposure_fraction": Fraction(
            sum(row["shares"] > 0 for row in daily), len(daily)
        ),
        "fills": len(fills),
        "gross_traded_value": traded,
        "turnover_over_mean_nav": traded / mean(nav) if mean(nav) else None,
        "commission": sum((fill["commission"] for fill in fills), Decimal(0)),
        "slippage_cost": sum((fill["slippage_cost"] for fill in fills), Decimal(0)),
        "unknown_sessions": sum(row.get("state") == UNKNOWN for row in daily)
        if transitions is not None
        else None,
        "deferred_open_sessions": sum(bool(row.get("deferred_open")) for row in daily)
        if transitions is not None
        else None,
        "transitions": len(transitions) if transitions is not None else None,
        "whipsaws": sum(row["whipsaw"] for row in transitions)
        if transitions is not None
        else None,
        "mean_execution_delay_sessions": decimal_text(mean(map(Fraction, delays)))
        if delays
        else None,
        "max_execution_delay_sessions": max(delays) if delays else None,
    }
