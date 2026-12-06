"""Exposure training and cash-flow checks for E08 policy replays."""

from collections import defaultdict
from decimal import Decimal
from fractions import Fraction
from statistics import mean

from scripts.m3b_policy import execute

ZERO = Decimal(0)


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
    rows, fills = execute(
        sessions, targets, bars, actions, config, "fixed", delay, audit=True
    )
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
