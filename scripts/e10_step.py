"""One-session ledger and signal transitions for the E10 synthetic replay."""

from decimal import Decimal
from fractions import Fraction

from scripts.e09 import daily_export
from scripts.m3b_validation import fixed_class
from scripts.m4b_actions import converted_units, refund_for
from scripts.m4b_ledger import CASH, ZERO, fill_at_open
from scripts.m5_trace import e09_decision, needed_orders, target_record


def initialize_book(group, assets):
    return {
        "cash": str(group.config.starting_cash),
        "positions": dict.fromkeys(assets, 0),
        "marks": dict.fromkeys(assets),
        "target": assets[0] if group.passive else None,
        "budget_used": False,
        "forced_exit": False,
        "pending": [{"asset": assets[0], "side": "buy", "since": -1, "count": 0}]
        if group.passive
        else [],
        "dividends": {},
        "refunds": {},
        "fractional_receivable": "0",
        "prior_nav": str(group.config.starting_cash),
    }


def retain(book, index, previous):
    return {
        key: previous.get(key, {"since": index, "count": 0})
        for key in needed_orders(book["positions"], book["target"], book["budget_used"])
    }


def credit(payments, date_key, amount):
    payments[date_key] = str(Decimal(payments.get(date_key, "0")) + amount)


def open_ledger(book, group, dates, index, bars, actions):
    date_value = dates[index]
    session = str(date_value)
    shares, marks = book["positions"], book["marks"]
    cash = Decimal(book["cash"])
    accrued = entitlements = ZERO
    changes = dict.fromkeys(shares, 0)
    open_ok = {
        symbol: bar is not None and bar.open_available for symbol, bar in bars.items()
    }
    for symbol in shares:
        dividend = actions.get((symbol, "dividend"))
        if dividend:
            amount = shares[symbol] * dividend.amount
            phase = "open" if dividend.before_open else "close"
            credit(book["dividends"], f"{dividend.payment}/{phase}", amount)
            entitlements += amount
        split = actions.get((symbol, "split"))
        if split:
            whole, fraction = converted_units(shares[symbol], split)
            changes[symbol] = whole - shares[symbol]
            shares[symbol] = whole
            if fraction:
                amount = refund_for(fraction, split)
                credit(book["refunds"], str(split.payment), amount)
                accrued += amount
            if marks[symbol] is not None:
                ratio = split.new_per_old
                marks[symbol] = str(
                    Decimal(marks[symbol]) * ratio.denominator / ratio.numerator
                )

    open_dividend = Decimal(book["dividends"].pop(f"{session}/open", "0"))
    cash += open_dividend
    previous = {
        (order["asset"], order["side"]): {
            "since": order["since"],
            "count": order["count"],
        }
        for order in book["pending"]
    }
    pending = retain(book, index - 1, previous)
    opening_target = book["target"]
    fills, intents, live = [], [], {}
    for (symbol, side), order in pending.items():
        since = order["since"]
        count = order["count"] + int(open_ok[symbol])
        target_date = dates[since] if since >= 0 else None
        fill = None
        if not open_ok[symbol]:
            reason = "asset_open_unavailable"
        elif count < group.delay:
            reason = "eligible_open_delay"
        elif side == "buy" and any(shares.values()):
            reason = "previous_position_not_sold"
        else:
            if side == "buy" and group.budget is not None:
                book["budget_used"] = True
            buying_cash = cash if group.budget is None else min(cash, group.budget)
            fill = fill_at_open(
                symbol,
                side,
                shares[symbol],
                bars[symbol].open,
                group.config,
                buying_cash,
            )
            reason = (
                "simulated_open_fill" if fill else "purchase_budget_below_one_share"
            )
        if fill:
            cash += fill["cash_change"]
            if cash < 0:
                raise ValueError(f"insufficient cash after sell costs on {date_value}")
            shares[symbol] += fill["quantity"] if side == "buy" else -fill["quantity"]
            fills.append(
                fill
                | {
                    "date": date_value,
                    "sequence": len(fills) + 1,
                    "target_at": target_date,
                    "delay_sessions": index - since,
                    "eligible_opens": count,
                    "phase": "session_open",
                    "simulated": True,
                }
            )
        elif not (side == "buy" and book["budget_used"]):
            live[symbol, side] = {"since": since, "count": count}
        intents.append(
            {
                "asset": symbol,
                "side": side,
                "first_target_session": target_date,
                "target_phase": "session_close" if target_date else "start_of_window",
                "eligible_opens": count,
                "required_eligible_opens": group.delay,
                "status": "filled" if fill else "unfilled",
                "reason": reason,
            }
        )

    reason = None
    if not fills:
        if group.strategy == "B0":
            reason = "cash_control"
        elif intents:
            reason = intents[0]["reason"]
        elif index == 0 and opening_target is None:
            reason = "no_prior_session_signal"
        else:
            reason = "no_position_change_requested"
    book["cash"] = str(cash)
    book["fractional_receivable"] = str(
        Decimal(book["fractional_receivable"]) + accrued
    )
    raw = {
        "date": date_value,
        "open_target": opening_target,
        "dividend_entitlement": entitlements,
        "dividend_before_open": open_dividend,
        "fractional_accrued": accrued,
    }
    execution = {
        "phase": "session_open",
        "opening_target": target_record(opening_target),
        "intents": intents,
        "simulated_fills": fills,
        "no_fill_reason": reason,
    }
    return raw, execution, live, changes, open_ok


def close_ledger(book, group, index, bars, desired, opening):
    raw, execution, live, changes, open_ok = opening
    date_value = raw["date"]
    session = str(date_value)
    shares, marks = book["positions"], book["marks"]
    for symbol, bar in bars.items():
        if bar is not None:
            marks[symbol] = str(bar.close)
    close_dividend = Decimal(book["dividends"].pop(f"{session}/close", "0"))
    refund = Decimal(book["refunds"].pop(session, "0"))
    cash = Decimal(book["cash"]) + close_dividend + refund
    receivable = Decimal(book["fractional_receivable"]) - refund
    book["cash"], book["fractional_receivable"] = str(cash), str(receivable)

    holding = any(shares.values())
    forced_exit = book["forced_exit"] and holding
    if group.passive:
        desired = group.config.traded_symbol
    elif desired is CASH:
        desired = None
    elif desired is None:
        if group.strategy == "B2":
            desired = book["target"] if holding else None
        elif group.strategy in ("fixed", "oracle_replay"):
            forced_exit = forced_exit or holding
    book["forced_exit"] = forced_exit
    book["target"] = None if forced_exit else desired
    pending = retain(book, index, live)
    book["pending"] = [
        {"asset": symbol, "side": side, **order}
        for (symbol, side), order in pending.items()
    ]
    execution["cancelled_after_close"] = [
        {"asset": symbol, "side": side, "reason": "close_target_replaced"}
        for symbol, side in live
        if (symbol, side) not in pending
    ]
    execution["pending_after_close"] = [
        {
            "asset": symbol,
            "side": side,
            "since_index": order["since"],
            "eligible_opens": order["count"],
        }
        for (symbol, side), order in pending.items()
    ]

    market_value = sum(
        (count * Decimal(marks[symbol] or "0") for symbol, count in shares.items()),
        ZERO,
    )
    nav = cash + market_value + receivable
    raw.update(
        target_after_close=book["target"],
        dividend_at_close=close_dividend,
        dividend_paid=raw["dividend_before_open"] + close_dividend,
        fractional_paid=refund,
        fractional_receivable=receivable,
        risk_market_value=market_value,
        cash=cash,
        nav=nav,
    )
    for role, symbol in zip(("long", "inverse"), (*shares, None)):
        raw[f"{role}_shares"] = shares.get(symbol, 0)
        mark = marks.get(symbol)
        raw[f"{role}_mark"] = Decimal(mark) if mark is not None else None
        raw[f"{role}_open_available"] = open_ok.get(symbol, False)
        raw[f"{role}_stale"] = bool(shares.get(symbol, 0)) and bars.get(symbol) is None
        raw[f"{role}_split_change"] = changes.get(symbol, 0)
    return raw, execution


def update_signals(state, symbol, bars, actions, depth, window):
    basis = Fraction(state["basis"])
    if split := actions.get((symbol, "split")):
        basis *= split.new_per_old
        state["basis"] = str(basis)
    bar = bars[symbol]
    trail = [Fraction(value) for value in state["closes"]]
    trail = (
        [*trail, Fraction(bar.close) * basis][-max(depth + 1, window) :] if bar else []
    )
    state["closes"] = list(map(str, trail))
    score = trail[-1] / trail[-depth - 1] - 1 if len(trail) > depth else None
    sma = (
        int(len(trail) >= window and trail[-1] * window > sum(trail[-window:]))
        if trail
        else None
    )
    return score, sma, sma if len(trail) >= window else None


def e09_day(group, plan, date_value, raw, score, sma_evidence, bar, prior_nav):
    ledger = daily_export(plan.symbol, [raw], Decimal(prior_nav))[0]
    source = {
        "features": {
            date_value: {
                "displacement": score,
                "bar_present": bar is not None,
                "feature_available_at": date_value if bar else None,
            }
        },
        "sma": {date_value: sma_evidence},
    }
    return e09_decision(group.strategy, source, ledger), ledger


def close_targets(plan, state, date_value, bars, actions, oracle):
    if plan.stream == "oracle":
        return (
            {
                "oracle_replay": {"BULL": "LONG", "BEAR": "INVERSE", "FLAT": CASH}[
                    oracle
                ]
            },
            None,
            None,
        )
    score, sma, evidence = update_signals(
        state, plan.symbol, bars, actions, plan.depth, plan.window
    )
    fixed = None
    if score is not None:
        fixed = plan.symbol if fixed_class(score, inclusive=True) == "BULL" else CASH
    return (
        {
            "B0": CASH,
            "B1": plan.symbol,
            "B2": plan.symbol if sma else CASH if sma is not None else None,
            "fixed": fixed,
            "exposure_matched": plan.symbol,
        },
        score,
        evidence,
    )
