"""Validate exported E07 ledgers independently from order scheduling."""

from collections import defaultdict
from decimal import Decimal
from fractions import Fraction

from scripts.m4b_ledger import SELL_TAX, ZERO


def reconcile(rows, fills, bars, actions, config, pair, *, buy_budget=None):
    by_day = defaultdict(list)
    for fill in fills:
        by_day[fill["date"]].append(fill)
    cash = config.starting_cash
    receivable = ZERO
    shares = dict.fromkeys(pair, 0)
    marks = dict.fromkeys(pair)
    credits, refunds = defaultdict(Decimal), defaultdict(Decimal)
    for row in rows:
        d = row["date"]
        entitlement = accrual = ZERO
        split_changes = {}
        for symbol in pair:
            start = shares[symbol]
            dividend = actions.get((symbol, d, "dividend"))
            if dividend:
                promised = dividend.amount * start
                entitlement += promised
                credits[dividend.payment, dividend.before_open] += promised
            split = actions.get((symbol, d, "split"))
            if split:
                numerator, base = split.new_per_old.as_integer_ratio()
                shares[symbol], rest = divmod(start * numerator, base)
                if rest:
                    exact = Fraction(rest, base) * Fraction(split.reference_nav)
                    # The exact positive value rounds half up to a whole dollar.
                    amount = Decimal(int(exact + Fraction(1, 2)))
                    refunds[split.payment] += amount
                    accrual += amount
                if marks[symbol] is not None:
                    marks[symbol] = marks[symbol] * base / numerator
            split_changes[symbol] = shares[symbol] - start
        open_credit = credits.pop((d, True), ZERO)
        cash += open_credit
        day_fills = by_day.pop(d, [])
        if len(day_fills) > 2 or (
            len(day_fills) == 2 and [f["side"] for f in day_fills] != ["sell", "buy"]
        ):
            raise ValueError(f"{d}: invalid open sequence")
        for expected_sequence, fill in enumerate(day_fills, 1):
            symbol, side, qty = (
                fill[key] for key in ("symbol_traded", "side", "quantity")
            )
            bar = bars.get((symbol, d))
            if (
                symbol not in pair
                or bar is None
                or not bar.open_available
                or qty <= 0
                or type(qty) is not int
                or fill["sequence"] != expected_sequence
                or side not in ("buy", "sell")
                or (fill["target_at"] is not None and fill["target_at"] >= d)
            ):
                raise ValueError(f"{d}: invalid fill")
            direction = 1 if side == "buy" else -1
            if (
                side == "sell"
                and (qty != shares[symbol] or row["open_target"] == symbol)
            ) or (
                side == "buy" and (any(shares.values()) or row["open_target"] != symbol)
            ):
                raise ValueError(
                    f"{d}: fill does not match held inventory and open target"
                )
            price = bar.open * (1 + direction * config.slippage)
            gross = qty * price
            tax = gross * SELL_TAX if side == "sell" else ZERO
            fee = config.commission_per_fill
            delta = -direction * gross - fee - tax
            if (
                fill["raw_price"],
                fill["price"],
                fill["commission"],
                fill["slippage_cost"],
                fill["sell_tax"],
                fill["cash_change"],
            ) != (bar.open, price, fee, qty * abs(price - bar.open), tax, delta):
                raise ValueError(f"{d}: fill price or costs do not reconcile")
            if side == "buy":
                ceiling = cash if buy_budget is None else min(cash, buy_budget)
                if not -delta <= ceiling < -delta + price:
                    raise ValueError(
                        f"{d}: purchase exceeds budget or leaves enough for one more unit"
                    )
            cash += delta
            shares[symbol] += direction * qty
            if (
                cash < 0
                or any(count < 0 for count in shares.values())
                or all(shares.values())
            ):
                raise ValueError(f"{d}: prohibited cash or exposure after fill")
        close_credit = credits.pop((d, False), ZERO)
        refund = refunds.pop(d, ZERO)
        receivable += accrual - refund
        cash += close_credit + refund
        for symbol in pair:
            bar = bars.get((symbol, d))
            if bar:
                marks[symbol] = bar.close
        value = sum((shares[key] * (marks[key] or ZERO) for key in pair), ZERO)
        expected = {
            "long_shares": shares[pair[0]],
            "inverse_shares": shares[pair[1]],
            "long_mark": marks[pair[0]],
            "inverse_mark": marks[pair[1]],
            "long_split_change": split_changes[pair[0]],
            "inverse_split_change": split_changes[pair[1]],
            "dividend_entitlement": entitlement,
            "dividend_before_open": open_credit,
            "dividend_at_close": close_credit,
            "dividend_paid": open_credit + close_credit,
            "fractional_accrued": accrual,
            "fractional_paid": refund,
            "fractional_receivable": receivable,
            "risk_market_value": value,
            "cash": cash,
            "nav": cash + receivable + value,
        }
        if any(row[key] != val for key, val in expected.items()):
            raise ValueError(f"{d}: daily cash flows, balances or NAV do not reconcile")
    if by_day:
        raise ValueError("fill dates fall outside ledger")
