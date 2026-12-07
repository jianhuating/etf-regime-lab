"""Point-in-time stress flags and stratified replay diagnostics."""

from collections import deque
from decimal import Decimal
from fractions import Fraction
from statistics import mean

ZERO = Decimal(0)
WINDOW = 20
THRESHOLD = Fraction(1, 50)
KINDS = (
    "high_volatility",
    "overnight_gap",
    "missing_price",
    "untradable_open",
    "stale_mark",
)


def market_flags(symbol, sessions, bars, actions):
    basis = Fraction(1)
    close_history = deque(maxlen=WINDOW)
    prior_close = contiguous_close = None
    for date in sessions:
        split = actions.get((symbol, date, "split"))
        if split:
            basis *= Fraction(split.amount)
        bar = bars.get((symbol, date))
        variance = None
        if len(close_history) == WINDOW:
            average = mean(close_history)
            variance = mean(value**2 for value in close_history) - average**2
        gap = (
            Fraction(bar.open) * basis / prior_close - 1
            if bar and prior_close
            else None
        )
        yield {
            "high_volatility": variance >= THRESHOLD**2
            if variance is not None
            else None,
            "overnight_gap": abs(gap) >= THRESHOLD if gap is not None else None,
            "missing_price": bar is None,
            "untradable_open": bar is None or not bar.open_available,
        }
        if bar is None:
            close_history.clear()
            contiguous_close = None
        else:
            close = Fraction(bar.close) * basis
            if contiguous_close is not None:
                close_history.append(close / contiguous_close - 1)
            prior_close = contiguous_close = close


def stress_summary(daily):
    strata = []
    for kind in KINDS:
        for flag, category in (
            (True, "stress"),
            (False, "nonstress"),
            (None, "unknown"),
        ):
            segment = [row for row in daily if row[kind] is flag]
            returns = [
                row["nav_daily_return"]
                for row in segment
                if row["nav_daily_return"] is not None
            ]
            strata.append(
                {
                    "kind": kind,
                    "status": category,
                    "window_sessions": len(daily),
                    "sessions": len(segment),
                    "return_observations": len(returns),
                    "mean_nav_daily_return": mean(returns) if returns else None,
                    "mean_exposure": mean(row["exposure"] for row in segment)
                    if segment
                    else None,
                    "exposed_sessions": sum(row["shares"] > 0 for row in segment),
                    "fills": sum(row["fills"] for row in segment),
                    "commission": sum((row["commission"] for row in segment), ZERO),
                    "slippage_cost": sum(
                        (row["slippage_cost"] for row in segment), ZERO
                    ),
                    "dividend_paid": sum(
                        (row["dividend_paid"] for row in segment), ZERO
                    ),
                    "tax_cost": ZERO,
                    "tax_status": "unmodeled",
                    "reason": None if segment else "no_sessions_in_stratum",
                }
            )
    return strata
