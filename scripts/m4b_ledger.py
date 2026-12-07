"""Two-instrument, unlevered open replay with separate cash receivables."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from scripts.m4b_actions import converted_units, refund_for

ZERO = Decimal(0)
SELL_TAX = Decimal("0.001")
CASH = object()


def fill_at_open(symbol, side, quantity, opening, config, buying_cash):
    direction = 1 if side == "buy" else -1
    price = opening * (1 + direction * config.slippage)
    fee = config.commission_per_fill
    if side == "buy":
        quantity = max(0, Fraction(buying_cash - fee) // Fraction(price))
    if not quantity:
        return None
    tax = quantity * price * SELL_TAX if side == "sell" else ZERO
    return {
        "symbol_traded": symbol,
        "side": side,
        "quantity": quantity,
        "raw_price": opening,
        "price": price,
        "commission": fee,
        "slippage_cost": abs(price - opening) * quantity,
        "sell_tax": tax,
        "cash_change": -direction * price * quantity - fee - tax,
    }


@dataclass
class Pending:
    since: int
    eligible_opens: int = 0


def retain_orders(orders, target, shares, budget_used, since):
    desired = [
        (symbol, "sell")
        for symbol, count in shares.items()
        if count and symbol != target
    ]
    if target is not None and not shares[target] and not budget_used:
        desired.append((target, "buy"))
    return {key: orders[key] if key in orders else Pending(since) for key in desired}


def execute(
    sessions,
    targets,
    bars,
    actions,
    config,
    delay,
    pair,
    strategy,
    *,
    passive=False,
    buy_budget=None,
):
    long, inverse = pair
    shares = dict.fromkeys(pair, 0)
    marks = dict.fromkeys(pair)
    dividends, refunds = defaultdict(Decimal), defaultdict(Decimal)
    cash, receivable = config.starting_cash, ZERO
    target = long if passive else None
    budget_used = False
    pending = retain_orders({}, target, shares, budget_used, -1)
    forced_exit = False
    daily, fills = [], []
    for index, (session, desired) in enumerate(zip(sessions, targets, strict=True)):
        day_bars = {symbol: bars.get((symbol, session)) for symbol in pair}
        open_ok = {
            symbol: bar is not None and bar.open_available
            for symbol, bar in day_bars.items()
        }
        accrued = ZERO
        entitlements = ZERO
        changes = dict.fromkeys(pair, 0)
        for symbol in pair:
            dividend = actions.get((symbol, session, "dividend"))
            if dividend:
                amount = shares[symbol] * dividend.amount
                dividends[dividend.payment, dividend.before_open] += amount
                entitlements += amount
            split = actions.get((symbol, session, "split"))
            if split:
                whole, fraction = converted_units(shares[symbol], split)
                changes[symbol] = whole - shares[symbol]
                shares[symbol] = whole
                if fraction:
                    amount = refund_for(fraction, split)
                    refunds[split.payment] += amount
                    accrued += amount
                if marks[symbol] is not None:
                    ratio = split.new_per_old
                    marks[symbol] = marks[symbol] * ratio.denominator / ratio.numerator
        receivable += accrued
        open_dividend = dividends.pop((session, True), ZERO)
        cash += open_dividend
        opening_target = target
        pending = retain_orders(pending, target, shares, budget_used, index - 1)
        session_fills = []
        for (symbol, side), order in pending.items():
            if not open_ok[symbol]:
                continue
            order.eligible_opens += 1
            if order.eligible_opens < delay:
                continue
            if side == "buy" and any(shares.values()):
                continue
            if side == "buy" and buy_budget is not None:
                budget_used = True
            buying_cash = cash if buy_budget is None else min(cash, buy_budget)
            fill = fill_at_open(
                symbol, side, shares[symbol], day_bars[symbol].open, config, buying_cash
            )
            if fill:
                cash += fill["cash_change"]
                if cash < 0:
                    raise ValueError(f"insufficient cash after sell costs on {session}")
                shares[symbol] += (
                    fill["quantity"] if side == "buy" else -fill["quantity"]
                )
                session_fills.append(
                    fill
                    | {
                        "date": session,
                        "sequence": len(session_fills) + 1,
                        "target_at": sessions[order.since]
                        if order.since >= 0
                        else None,
                        "delay_sessions": index - order.since,
                        "eligible_opens": order.eligible_opens,
                    }
                )
        fills.extend(session_fills)
        for symbol, bar in day_bars.items():
            if bar is not None:
                marks[symbol] = bar.close
        close_dividend = dividends.pop((session, False), ZERO)
        refund = refunds.pop(session, ZERO)
        cash += close_dividend + refund
        receivable -= refund

        if not any(shares.values()):
            forced_exit = False
        if passive:
            desired = long
        elif desired is CASH:
            desired = None
        elif desired is None:
            if strategy == "B2":
                desired = target if any(shares.values()) else None
            elif strategy in ("fixed", "inverse_mapping"):
                # A missing signal requires an exit before accepting a new entry.
                forced_exit = forced_exit or any(shares.values())
        if forced_exit:
            desired = None
        target = desired
        pending = retain_orders(pending, target, shares, budget_used, index)
        market_value = sum(
            (shares[symbol] * (marks[symbol] or ZERO) for symbol in pair), ZERO
        )
        daily.append(
            {
                "date": session,
                "open_target": opening_target,
                "target_after_close": target,
                "long_shares": shares[long],
                "inverse_shares": shares[inverse],
                "long_mark": marks[long],
                "inverse_mark": marks[inverse],
                "long_open_available": open_ok[long],
                "inverse_open_available": open_ok[inverse],
                "long_stale": bool(shares[long]) and day_bars[long] is None,
                "inverse_stale": bool(shares[inverse]) and day_bars[inverse] is None,
                "long_split_change": changes[long],
                "inverse_split_change": changes[inverse],
                "dividend_entitlement": entitlements,
                "dividend_before_open": open_dividend,
                "dividend_at_close": close_dividend,
                "dividend_paid": open_dividend + close_dividend,
                "fractional_accrued": accrued,
                "fractional_paid": refund,
                "fractional_receivable": receivable,
                "risk_market_value": market_value,
                "cash": cash,
                "nav": cash + market_value + receivable,
            }
        )
    return daily, fills
