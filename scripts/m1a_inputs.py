"""Validate the M1A synthetic daily data contract."""

import csv
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Config:
    currency: str
    signal_symbol: str
    traded_symbol: str
    comparison_symbol: str
    starting_cash: Decimal
    sma_window: int
    commission_per_fill: Decimal
    slippage: Decimal
    bars: str
    actions: str | None
    sessions_end: date | None
    unavailable_execution_dates: tuple[date, ...] = ()

    @classmethod
    def parse(cls, values):
        required = {
            "currency",
            "signal_symbol",
            "traded_symbol",
            "comparison_symbol",
            "starting_cash",
            "sma_window",
            "commission_per_fill",
            "slippage",
        }
        optional = {"bars", "actions", "sessions_end", "unavailable_execution_dates"}
        if not isinstance(values, dict) or not required <= values.keys() <= (
            required | optional
        ):
            raise ValueError("config has missing or unknown fields")
        if values["currency"] != "TWD":
            raise ValueError("currency must be TWD")
        for key in ("signal_symbol", "traded_symbol", "comparison_symbol"):
            if not isinstance(values[key], str) or not values[key].strip():
                raise ValueError(f"{key} must be a nonempty symbol")
        window = values["sma_window"]
        if type(window) is not int or window < 1:
            raise ValueError("sma_window must be a positive integer")
        cash = number(values["starting_cash"], "starting_cash")
        fee = number(values["commission_per_fill"], "commission_per_fill")
        slippage = number(values["slippage"], "slippage")
        if cash <= 0 or fee < 0 or not 0 <= slippage < 1:
            raise ValueError(
                "require positive starting cash, fee >= 0, 0 <= slippage < 1"
            )
        bars = values.get("bars", "bars.csv")
        actions = values.get("actions")
        for name in (bars,) if actions is None else (bars, actions):
            if (
                not isinstance(name, str)
                or Path(name).name != name
                or not name.endswith(".csv")
            ):
                raise ValueError(
                    "bars and actions must name CSV files in the input directory"
                )
        end = values.get("sessions_end")
        unavailable = values.get("unavailable_execution_dates", [])
        if not isinstance(unavailable, list) or not all(
            isinstance(value, str) for value in unavailable
        ):
            raise ValueError("unavailable_execution_dates must be a list of dates")
        return cls(
            values["currency"],
            values["signal_symbol"],
            values["traded_symbol"],
            values["comparison_symbol"],
            cash,
            window,
            fee,
            slippage,
            bars,
            actions,
            day(end) if end is not None else None,
            tuple(day(value) for value in unavailable),
        )


@dataclass(frozen=True)
class Bar:
    open: Decimal
    close: Decimal
    open_available: bool


@dataclass(frozen=True)
class Action:
    symbol: str
    kind: str
    effective: date
    payment: date | None
    amount: Decimal
    available_before_open: bool = False


def number(value, field):
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"{field} must be a finite decimal: {value!r}") from None
    if not result.is_finite():
        raise ValueError(f"{field} must be a finite decimal: {value!r}")
    return result


def day(value):
    try:
        result = date.fromisoformat(value)
        if result.isoformat() == value:
            return result
    except (TypeError, ValueError):
        pass
    raise ValueError(f"invalid session date: {value!r} (expected YYYY-MM-DD)")


def rows(path, required, optional=()):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        if len(set(fields)) != len(fields) or not set(required) <= set(fields) <= (
            set(required) | set(optional)
        ):
            raise ValueError(f"{path.name}: unexpected CSV columns")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path.name}:{reader.line_num}: malformed CSV row")
            yield row


def load_sessions(path, end):
    sessions = [day(row["date"]) for row in rows(path, ("date",))]
    if not sessions or any(a >= b for a, b in pairwise(sessions)):
        raise ValueError("sessions must be nonempty, unique and in chronological order")
    if end is not None and end not in sessions:
        raise ValueError("sessions_end must be a session on the calendar")
    return sessions


def parse_ohlcv(values, context):
    opening, high, low, close, volume = (
        number(value, field)
        for field, value in zip(
            ("open", "high", "low", "close", "volume"), values, strict=True
        )
    )
    if not (0 < low <= min(opening, close) <= max(opening, close) <= high):
        raise ValueError(f"invalid OHLC prices: {context}")
    if volume < 0 or volume != volume.to_integral_value():
        raise ValueError(f"volume must be a nonnegative integer: {context}")
    return opening, high, low, close, volume


def load_bars(path, calendar):
    bars = {}
    last_date = {}
    fields = ("symbol", "date", "open", "high", "low", "close", "volume")
    for row in rows(path, fields, ("open_available",)):
        symbol, session = row["symbol"], day(row["date"])
        if not symbol.strip() or session not in calendar:
            raise ValueError(
                f"bar has blank symbol or date outside calendar: {symbol} {session}"
            )
        if symbol in last_date and session <= last_date[symbol]:
            raise ValueError(f"duplicate or out-of-order bar: {symbol} {session}")
        last_date[symbol] = session
        opening, _, _, close, _ = parse_ohlcv(
            (row[field] for field in fields[2:]), f"{symbol} {session}"
        )
        available = row.get("open_available", "1")
        if available not in {"0", "1"}:
            raise ValueError(f"open_available must be 0 or 1: {symbol} {session}")
        bars[symbol, session] = Bar(opening, close, available == "1")
    return bars


def payment_before_open(timestamp, payment):
    if not timestamp:
        return False
    available = datetime.fromisoformat(timestamp)
    if available.utcoffset() is None:
        raise ValueError("payment_available_at requires an ISO 8601 timezone offset")
    local = available.astimezone(ZoneInfo("Asia/Taipei"))
    if local.date() != payment:
        raise ValueError("payment_available_at must be on the Taipei payment date")
    return local.time() < time(9)


def load_actions(path, calendar, symbols, *, allow_payment_availability=False):
    actions = {}
    fields = (
        "symbol",
        "type",
        "effective_date",
        "payment_date",
        "ratio",
        "cash_per_share",
    )
    optional = ("payment_available_at",) if allow_payment_availability else ()
    for row in rows(path, fields, optional):
        symbol, kind = row["symbol"], row["type"]
        effective = day(row["effective_date"])
        key = symbol, effective, kind
        if key in actions:
            raise ValueError(f"duplicate corporate action: {key}")
        if symbol not in symbols or effective not in calendar:
            raise ValueError(
                f"corporate action has unknown symbol or effective date: {key}"
            )
        availability = row.get("payment_available_at", "")
        if kind == "split" and not any(
            (row["payment_date"], row["cash_per_share"], availability)
        ):
            amount = number(row["ratio"], "ratio")
            payment = None
        elif kind == "dividend" and not row["ratio"]:
            amount = number(row["cash_per_share"], "cash_per_share")
            payment = day(row["payment_date"])
            if payment < effective or (
                payment <= max(calendar) and payment not in calendar
            ):
                raise ValueError(f"invalid dividend payment date: {key}")
        else:
            raise ValueError(
                f"unsupported corporate action or unexpected fields: {key}"
            )
        if amount <= 0:
            raise ValueError(f"corporate action amount must be positive: {key}")
        actions[key] = Action(
            symbol,
            kind,
            effective,
            payment,
            amount,
            payment_before_open(availability, payment),
        )
    return actions


def load_inputs(directory, config):
    sessions = load_sessions(directory / "sessions.csv", config.sessions_end)
    calendar = set(sessions)
    bars = load_bars(directory / config.bars, calendar)
    for session in config.unavailable_execution_dates:
        if session not in calendar:
            raise ValueError(f"unavailable execution date outside calendar: {session}")
        key = config.traded_symbol, session
        if key in bars:
            bars[key] = replace(bars[key], open_available=False)
    symbols = {symbol for symbol, _ in bars}
    for symbol in (
        config.signal_symbol,
        config.traded_symbol,
        config.comparison_symbol,
    ):
        if symbol not in symbols:
            raise ValueError(f"mapped instrument has no bars: {symbol}")
    actions = (
        load_actions(directory / config.actions, calendar, symbols)
        if config.actions
        else {}
    )
    return (
        [
            session
            for session in sessions
            if not config.sessions_end or session <= config.sessions_end
        ],
        bars,
        actions,
    )
