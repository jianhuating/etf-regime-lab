"""Run the three long-or-cash baselines in session event order."""

from collections import defaultdict, deque
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction

ZERO = Decimal(0)


@dataclass
class Position:
    cash: Decimal
    shares: int = 0
    mark: Decimal | None = None
    receivables: dict = field(default_factory=lambda: defaultdict(Decimal))

    def apply_actions(self, symbol, session, actions, dividends_before_open):
        dividend = actions.get((symbol, session, "dividend"))
        entitlement = ZERO
        if dividend:
            entitlement = self.shares * dividend.amount
            before_open = dividends_before_open or dividend.available_before_open
            self.receivables[dividend.payment, before_open] += entitlement

        split = actions.get((symbol, session, "split"))
        share_change = 0
        if split:
            shares = self.shares * Fraction(split.amount)
            if shares.denominator != 1:
                raise ValueError(
                    f"split creates unsupported fractional shares: {symbol} {session}"
                )
            share_change = int(shares) - self.shares
            self.shares = int(shares)
            if self.mark is not None:
                self.mark /= split.amount
        return share_change, entitlement

    def pay_dividends(self, session, *, before_open):
        payment = self.receivables.pop((session, before_open), ZERO)
        self.cash += payment
        return payment

    def trade(self, target, bar, config, strategy, symbol, session, *, buy_budget=None):
        if bar is None or not bar.open_available or target == bool(self.shares):
            return None
        direction = 1 if target else -1
        price = bar.open * (1 + direction * config.slippage)
        fee = config.commission_per_fill
        budget = self.cash if buy_budget is None else min(self.cash, buy_budget)
        quantity = (
            max(0, int(Fraction(budget - fee) // Fraction(price)))
            if target
            else self.shares
        )
        if not quantity:
            return None
        cash_change = -direction * price * quantity - fee
        if self.cash + cash_change < ZERO:
            raise ValueError(
                f"commission exceeds available sale proceeds: {symbol} {session}"
            )
        self.cash += cash_change
        self.shares += direction * quantity
        return {
            "strategy": strategy,
            "date": session.isoformat(),
            "symbol": symbol,
            "side": "buy" if target else "sell",
            "quantity": quantity,
            "raw_price": bar.open,
            "price": price,
            "commission": fee,
            "slippage_cost": abs(price - bar.open) * quantity,
            "cash_change": cash_change,
        }


def signals(sessions, bars, actions, config):
    window = deque(maxlen=config.sma_window)
    basis = Fraction(1)
    symbol = config.signal_symbol
    for session in sessions:
        split = actions.get((symbol, session, "split"))
        if split:
            basis *= Fraction(split.amount)
        bar = bars.get((symbol, session))
        if bar is None:
            window.clear()
            yield None
            continue
        # Normalize past closes using only splits effective by each observation.
        # A comparison to their mean is invariant to the current basis multiplier.
        close = Fraction(bar.close) * basis
        window.append(close)
        yield int(
            len(window) == config.sma_window and close * len(window) > sum(window)
        )


def simulate(sessions, bars, actions, config, *, dividends_before_open=True):
    daily, fills = [], []
    close_signals = list(signals(sessions, bars, actions, config))
    for strategy, symbol in (
        ("B0", None),
        ("B1", config.comparison_symbol),
        ("B2", config.traded_symbol),
    ):
        position = Position(config.starting_cash)
        target = strategy == "B1"
        for session, signal in zip(sessions, close_signals):
            bar = bars.get((symbol, session))
            share_change, entitlement = position.apply_actions(
                symbol, session, actions, dividends_before_open
            )
            payment = position.pay_dividends(session, before_open=True)
            fill = position.trade(target, bar, config, strategy, symbol, session)
            if fill:
                fills.append(fill)
            if bar:
                position.mark = bar.close
            payment += position.pay_dividends(session, before_open=False)
            if strategy == "B2":
                # Missing signals cancel new entries and preserve any pending exit.
                target = (
                    target and bool(position.shares) if signal is None else bool(signal)
                )
            daily.append(
                {
                    "strategy": strategy,
                    "date": session.isoformat(),
                    "symbol": symbol,
                    "close_signal": signal if strategy == "B2" else None,
                    "target_after_close": int(target),
                    "open_available": int(bar.open_available) if bar else 0,
                    "mark": position.mark,
                    "stale_mark": int(position.mark is not None and bar is None),
                    "shares": position.shares,
                    "split_share_change": share_change,
                    "dividend_entitlement": entitlement,
                    "dividend_paid": payment,
                    "cash": position.cash,
                    "nav": position.cash + position.shares * (position.mark or ZERO),
                }
            )
    return daily, fills


def reconcile(
    sessions, bars, actions, config, daily, fills, *, dividends_before_open=True
):
    """Replay cash and shares from input actions and exported fills."""
    records = {(row["strategy"], row["date"]): row for row in daily}
    pending_fills = {(fill["strategy"], fill["date"]): fill for fill in fills}
    if len(records) != len(daily) or len(pending_fills) != len(fills):
        raise ValueError("ledger reconciliation found duplicate records or fills")

    for strategy, symbol in (
        ("B0", None),
        ("B1", config.comparison_symbol),
        ("B2", config.traded_symbol),
    ):
        cash, shares, mark = config.starting_cash, 0, None
        payments = defaultdict(Decimal)
        for session in sessions:
            key = strategy, session.isoformat()
            row = records.pop(key, None)
            bar = bars.get((symbol, session))
            dividend = actions.get((symbol, session, "dividend"))
            entitlement = shares * dividend.amount if dividend else ZERO
            if dividend:
                before_open = dividends_before_open or dividend.available_before_open
                payments[dividend.payment, before_open] += entitlement
            paid = payments.pop((session, True), ZERO)
            cash += paid

            previous_shares = shares
            split = actions.get((symbol, session, "split"))
            if split:
                exact_shares = shares * Fraction(split.amount)
                if exact_shares.denominator != 1:
                    raise ValueError(
                        f"ledger reconciliation found fractional shares: {key}"
                    )
                shares = int(exact_shares)
                if mark is not None:
                    mark /= split.amount
            share_change = shares - previous_shares

            fill = pending_fills.pop(key, None)
            if fill:
                if (
                    bar is None
                    or not bar.open_available
                    or fill["symbol"] != symbol
                    or fill["side"] not in ("buy", "sell")
                    or type(fill["quantity"]) is not int
                    or fill["quantity"] <= 0
                    or fill["raw_price"] != bar.open
                ):
                    raise ValueError(f"ledger reconciliation found invalid fill: {key}")
                direction = 1 if fill["side"] == "buy" else -1
                quantity = fill["quantity"]
                price = bar.open * (1 + direction * config.slippage)
                fee = config.commission_per_fill
                delta = -direction * quantity * price - fee
                if (
                    fill["price"] != price
                    or fill["commission"] != fee
                    or fill["slippage_cost"] != abs(price - bar.open) * quantity
                    or fill["cash_change"] != delta
                ):
                    raise ValueError(
                        f"ledger reconciliation found invalid fill costs: {key}"
                    )
                shares += direction * quantity
                cash += delta

            if cash < ZERO or shares < 0:
                raise ValueError(
                    f"ledger reconciliation found an unfunded open fill: {key}"
                )
            if bar:
                mark = bar.close
            close_payment = payments.pop((session, False), ZERO)
            cash += close_payment
            paid += close_payment
            expected = {
                "symbol": symbol,
                "shares": shares,
                "cash": cash,
                "mark": mark,
                "split_share_change": share_change,
                "dividend_entitlement": entitlement,
                "dividend_paid": paid,
                "nav": cash + shares * (mark or ZERO),
            }
            if (
                cash < ZERO
                or shares < 0
                or row is None
                or any(row[field] != value for field, value in expected.items())
            ):
                raise ValueError(f"ledger reconciliation failed: {key}")

    if records or pending_fills:
        raise ValueError("ledger reconciliation found records outside the run")
