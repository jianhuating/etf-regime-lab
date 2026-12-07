"""Input-driven splits, distributions and exact fractional refunds."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction

from scripts.m1a_inputs import day, number, payment_before_open
from scripts.m3b import load_json


@dataclass(frozen=True)
class Split:
    new_per_old: Fraction
    payment: date | None = None
    reference_nav: Decimal | None = None


@dataclass(frozen=True)
class Dividend:
    amount: Decimal
    payment: date
    before_open: bool = False


def converted_units(shares, split):
    if split is None:
        return shares, Fraction(0)
    exact = shares * split.new_per_old
    whole = int(exact)
    return whole, exact - whole


def refund_for(fraction, split):
    if not fraction:
        return Decimal(0)
    if split.payment is None or split.reference_nav is None:
        raise ValueError(
            "fractional split holding requires payment date and reference NAV"
        )
    refund = fraction * Fraction(split.reference_nav)
    whole, remainder = divmod(refund.numerator, refund.denominator)
    return Decimal(whole + (2 * remainder >= refund.denominator))


def from_long(actions):
    return {
        key: Split(Fraction(action.amount))
        if action.kind == "split"
        else Dividend(action.amount, action.payment, action.available_before_open)
        for key, action in actions.items()
    }


def validate_payment(value, effective, calendar, last):
    payment = day(value)
    if payment < effective or (payment <= last and payment not in calendar):
        raise ValueError(
            "corporate action payment must be on a valid session on or after effective date"
        )
    return payment


def inverse_actions(path, symbol, sessions):
    if path is None:
        return {}
    events = load_json(path)
    if not isinstance(events, list):
        raise TypeError("inverse corporate-actions.json must contain an array")
    actions = {}
    calendar = set(sessions)
    for row in events:
        if not isinstance(row, dict) or row.get("symbol") != symbol:
            raise ValueError(f"expected inverse corporate action for {symbol}")
        date_value = day(row.get("effective_date"))
        kind = row.get("type")
        key = symbol, date_value, kind
        if date_value not in calendar or key in actions:
            raise ValueError("corporate action is outside the calendar or duplicated")
        base_fields = {"symbol", "effective_date", "type"}
        if kind == "split":
            required = base_fields | {"old_units", "new_units"}
            refund_fields = {"cash_pay_date", "reference_nav"}
            if row.keys() not in (required, required | refund_fields):
                raise ValueError(
                    "split requires integer units and both or neither refund fields"
                )
            old, new = row["old_units"], row["new_units"]
            if type(old) is not int or type(new) is not int or min(old, new) < 1:
                raise ValueError("split units must be positive integers")
            if refund_fields <= row.keys():
                nav = number(row["reference_nav"], "reference_nav")
                if nav <= 0:
                    raise ValueError("reference NAV must be positive")
                payment = validate_payment(
                    row["cash_pay_date"], date_value, calendar, sessions[-1]
                )
                actions[key] = Split(Fraction(new, old), payment, nav)
            else:
                actions[key] = Split(Fraction(new, old))
        elif kind == "dividend":
            required = base_fields | {"cash_per_share", "payment_date"}
            if row.keys() not in (required, required | {"payment_available_at"}):
                raise ValueError("dividend has unsupported fields")
            amount = number(row["cash_per_share"], "cash_per_share")
            if amount <= 0:
                raise ValueError("dividend must be positive")
            payment = validate_payment(
                row["payment_date"], date_value, calendar, sessions[-1]
            )
            before_open = payment_before_open(row.get("payment_available_at"), payment)
            actions[key] = Dividend(amount, payment, before_open)
        else:
            raise ValueError("inverse corporate actions must be split or dividend")
    return actions
