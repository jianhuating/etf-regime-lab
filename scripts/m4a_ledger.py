"""E08 policy replays, exposure training, and cash-flow reconciliation."""

from collections import defaultdict
from decimal import Decimal
from fractions import Fraction
from statistics import mean

from scripts.m1a_ledger import Position

ZERO = Decimal(0)


def _trade_with_budget(
    position, target, bar, config, strategy, symbol, session, budget
):
    if budget is None:
        return position.trade(target, bar, config, strategy, symbol, session)
    # Hold the remaining cash outside the one-time buy budget during sizing.
    # The existing ledger still prices the fill and deducts its commission.
    cash = position.cash
    position.cash = min(cash, budget)
    try:
        fill = position.trade(target, bar, config, strategy, symbol, session)
    finally:
        position.cash = cash
    if fill is not None:
        position.cash += fill["cash_change"]
    return fill


def execute(
    sessions,
    targets,
    bars,
    actions,
    config,
    strategy,
    delay,
    *,
    buy_budget=None,
):
    """Replay E08 targets with cash-flow records and an optional one-time buy budget."""
    symbol = config.traded_symbol
    position = Position(config.starting_cash)
    target = strategy == "B1" or buy_budget is not None
    budget_attempted = False
    target_index = -1
    eligible_opens = 0
    forced_exit = False
    rows, fills = [], []
    for index, (session, desired) in enumerate(zip(sessions, targets, strict=True)):
        bar = bars.get((symbol, session))
        available = bar is not None and bar.open_available
        split_change, entitlement = position.apply_actions(
            symbol, session, actions, False
        )
        open_dividends = position.pay_dividends(session, before_open=True)
        open_target = target
        fill = None
        if available and target != bool(position.shares) and not budget_attempted:
            eligible_opens += 1
            if eligible_opens >= delay:
                budget_attempted = buy_budget is not None
                fill = _trade_with_budget(
                    position,
                    target,
                    bar,
                    config,
                    strategy,
                    symbol,
                    session,
                    buy_budget,
                )
                if fill:
                    fills.append(
                        fill
                        | {
                            "target_at": sessions[target_index]
                            if target_index >= 0
                            else None,
                            "delay_sessions": index - target_index,
                            "eligible_opens": eligible_opens,
                        }
                    )
        if not position.shares:
            forced_exit = False
        if bar is not None:
            position.mark = bar.close
        close_dividends = position.pay_dividends(session, before_open=False)
        if desired is None:
            if strategy == "B2":
                desired = target and bool(position.shares)
            else:
                forced_exit = forced_exit or bool(position.shares)
                desired = False
        desired = bool(desired) and not forced_exit
        if desired != target:
            target, target_index, eligible_opens = desired, index, 0
        value = position.shares * (position.mark or ZERO)
        rows.append(
            {
                "date": session,
                "open_available": available,
                "open_target": int(open_target),
                "target_after_close": int(target),
                "forced_exit": forced_exit,
                "shares": position.shares,
                "stale_mark": bar is None and position.mark is not None,
                "cash": position.cash,
                "nav": position.cash + value,
                "dividend_paid": open_dividends + close_dividends,
                "mark": position.mark,
                "market_value": value,
                "split_share_change": split_change,
                "dividend_entitlement": entitlement,
                "dividend_before_open": open_dividends,
                "dividend_at_close": close_dividends,
            }
        )
    return rows, fills


def train_exposure(sessions, targets, bars, actions, config, delay):
    if not sessions:
        return None, "no_training_sessions"
    if all(target is None for target in targets):
        return None, "no_valid_training_signals"
    symbol = config.traded_symbol
    if not any(
        (symbol, date) in bars and bars[symbol, date].open_available
        for date in sessions
    ):
        return None, "no_tradable_training_open"
    rows, fills = execute(sessions, targets, bars, actions, config, "fixed", delay)
    reconcile(rows, fills, actions, config)
    return mean(row["market_value"] / row["nav"] for row in rows), None


def reconcile(daily, fills, actions, config):
    by_day = {fill["date"]: fill for fill in fills}
    if len(by_day) != len(fills):
        raise ValueError("multiple fills on a ledger session")
    symbol = config.traded_symbol
    cash, shares = config.starting_cash, 0
    receivables = defaultdict(Decimal)
    for row in daily:
        date = row["date"]
        fill = by_day.pop(date.isoformat(), None)
        dividend = actions.get((symbol, date, "dividend"))
        entitlement = shares * dividend.amount if dividend else ZERO
        if dividend:
            receivables[dividend.payment, dividend.available_before_open] += entitlement
        open_dividends = receivables.pop((date, True), ZERO)
        close_dividends = receivables.pop((date, False), ZERO)
        if (
            entitlement != row["dividend_entitlement"]
            or open_dividends != row["dividend_before_open"]
            or close_dividends != row["dividend_at_close"]
        ):
            raise ValueError(
                f"{date}: dividend entitlement or payment does not reconcile"
            )
        split = actions.get((symbol, date, "split"))
        after_split = (
            Fraction(shares) * Fraction(split.amount) if split else Fraction(shares)
        )
        if (
            after_split.denominator != 1
            or row["split_share_change"] != after_split - shares
        ):
            raise ValueError(f"{date}: split shares do not reconcile")
        shares = int(after_split)
        cash += row["dividend_before_open"]
        if fill is not None:
            side = 1 if fill["side"] == "buy" else -1
            notional = fill["raw_price"] * fill["quantity"]
            expected_delta = (
                -side * notional - fill["commission"] - fill["slippage_cost"]
            )
            if expected_delta != fill["cash_change"]:
                raise ValueError(f"{date}: fill costs do not reconcile")
            shares += side * fill["quantity"]
            cash += expected_delta
            if cash < 0 or shares < 0:
                raise ValueError(f"{date}: unfunded open fill")
        cash += row["dividend_at_close"]
        market_value = shares * (row["mark"] or ZERO)
        if (cash, shares, market_value, cash + market_value) != (
            row["cash"],
            row["shares"],
            row["market_value"],
            row["nav"],
        ) or row["dividend_before_open"] + row["dividend_at_close"] != row[
            "dividend_paid"
        ]:
            raise ValueError(f"{date}: NAV or cash flows do not reconcile")
    if by_day:
        raise ValueError("fills fall outside the ledger interval")
