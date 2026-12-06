"""Point-in-time M2 observations and rule candidates."""

from collections import deque
from dataclasses import dataclass, fields
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import pairwise

from scripts.m1a_inputs import (
    day,
    load_actions,
    load_sessions,
    number,
    parse_ohlcv,
    rows,
)


@dataclass(frozen=True)
class Settings:
    schema_version: int
    symbols: tuple[str, ...]
    regime_window: int
    regime_threshold: Fraction
    regime_confirmation: int
    reversal_window: int
    reversal_threshold: Fraction
    pivot_window: int
    matching_tolerance: int
    volume_window: int
    volume_threshold: Fraction
    volume_sensitivity: Fraction
    ma_window: int
    ma_sensitivity: int
    displacement_window: int
    volatility_window: int
    displacement_threshold: Fraction
    displacement_sensitivity: Fraction
    standardized_threshold: Fraction

    @classmethod
    def parse(cls, values):
        if not isinstance(values, dict) or values.keys() != {
            field.name for field in fields(cls)
        }:
            raise ValueError("M2 config fields do not match schema version 1")
        validated = {}
        for field in fields(cls):
            key = field.name
            value = values[key]
            if key == "symbols":
                if (
                    not isinstance(value, list)
                    or not value
                    or not all(
                        isinstance(symbol, str) and symbol.strip() for symbol in value
                    )
                    or len(set(value)) != len(value)
                ):
                    raise ValueError(
                        "symbols must be a nonempty list of distinct strings"
                    )
                validated[key] = tuple(value)
            elif field.type is int:
                minimum = int(key != "matching_tolerance")
                if type(value) is not int or value < minimum:
                    raise ValueError(f"{key} must be an integer >= {minimum}")
                if key == "schema_version" and value != 1:
                    raise ValueError("unsupported M2 config schema version")
                validated[key] = value
            else:
                fraction = Fraction(number(value, key))
                if fraction <= 0:
                    raise ValueError(f"{key} must be positive")
                validated[key] = fraction
        return cls(**validated)


@dataclass(frozen=True)
class Observation:
    close: Fraction
    low: Fraction
    volume: Fraction


DIRECTIONS = {
    "regime_transition": (
        "BEAR->BULL",
        "BEAR->FLAT",
        "BULL->BEAR",
        "BULL->FLAT",
        "FLAT->BEAR",
        "FLAT->BULL",
    ),
    "trend_reversal": ("down", "up"),
    "local_peak_trough": ("peak", "trough"),
}
RULES = {
    "E01": ("volume_only", "volume_and_low", "volume_threshold_sensitivity"),
    "E02": ("volume_and_low", "ma_confirmation", "ma_window_sensitivity"),
    "E03": (
        "raw_displacement",
        "standardized_displacement",
        "raw_threshold_sensitivity",
    ),
}


def load_panel(path, settings):
    sessions = load_sessions(path / "sessions.csv", None)
    calendar = set(sessions)
    bars = {}
    last = {}
    source_symbols = set()
    fields = ("symbol", "date", "open", "high", "low", "close", "volume")
    for row in rows(path / "bars.csv", fields, ("open_available",)):
        symbol, session = row["symbol"], day(row["date"])
        source_symbols.add(symbol)
        if symbol not in settings.symbols:
            continue
        if session not in calendar:
            raise ValueError(f"bar outside calendar: {symbol} {session}")
        if symbol in last and session <= last[symbol]:
            raise ValueError(f"duplicate or out-of-order bar: {symbol} {session}")
        last[symbol] = session
        _, _, low, close, volume = parse_ohlcv(
            (row[field] for field in fields[2:]), f"{symbol} {session}"
        )
        bars[symbol, session] = Observation(
            Fraction(close), Fraction(low), Fraction(volume)
        )
    if set(last) != set(settings.symbols):
        raise ValueError(
            f"configured symbols with no bars: {sorted(set(settings.symbols) - set(last))}"
        )
    actions = load_actions(
        path / "actions.csv", calendar, source_symbols, allow_payment_availability=True
    )
    return (
        sessions,
        bars,
        {key: value for key, value in actions.items() if key[0] in settings.symbols},
    )


def point_in_time_panel(symbol, sessions, bars, actions):
    basis = Fraction(1)
    for session in sessions:
        split = actions.get((symbol, session, "split"))
        if split:
            basis *= Fraction(split.amount)
        bar = bars.get((symbol, session))
        yield (
            Observation(bar.close * basis, bar.low * basis, bar.volume) if bar else None
        )


def mean(values):
    return sum(values, start=Fraction(0)) / len(values)


def feature_rows(symbol, sessions, panel, settings):
    depth = max(
        settings.volume_window + 1,
        settings.ma_window,
        settings.ma_sensitivity,
        settings.displacement_window + 1,
        settings.volatility_window + 2,
        settings.regime_window + 1,
    )
    history = deque(maxlen=depth)
    for session, bar in zip(sessions, panel, strict=True):
        record = dict.fromkeys(
            (
                "basis_close",
                "regime_return",
                "volume_ratio",
                "low_above_prior_min",
                "ma_deviation",
                "ma_sensitivity_deviation",
                "displacement",
                "prior_variance",
            )
        )
        record.update(
            symbol=symbol,
            date=session,
            feature_available_at=session if bar else None,
            availability_phase="session_close" if bar else None,
            bar_present=bar is not None,
        )
        if bar is None:
            history.clear()
            yield record
            continue
        history.append(bar)
        trail = list(history)
        closes = [point.close for point in trail]
        record["basis_close"] = bar.close
        for key, window in (
            ("regime_return", settings.regime_window),
            ("displacement", settings.displacement_window),
        ):
            if len(closes) > window:
                record[key] = bar.close / closes[-window - 1] - 1
        for key, window in (
            ("ma_deviation", settings.ma_window),
            ("ma_sensitivity_deviation", settings.ma_sensitivity),
        ):
            if len(closes) >= window:
                record[key] = bar.close / mean(closes[-window:]) - 1
        if len(trail) > settings.volume_window:
            previous = trail[-settings.volume_window - 1 : -1]
            volume_mean = mean([point.volume for point in previous])
            if volume_mean:
                record["volume_ratio"] = bar.volume / volume_mean
            record["low_above_prior_min"] = bar.low > min(
                point.low for point in previous
            )
        if len(closes) >= settings.volatility_window + 2:
            prior = closes[-settings.volatility_window - 2 : -1]
            returns = [end / start - 1 for start, end in pairwise(prior)]
            record["prior_variance"] = (
                mean([ret * ret for ret in returns]) - mean(returns) ** 2
            )
        yield record


def decimal_text(value):
    if isinstance(value, Fraction):
        with localcontext() as context:
            context.prec = 40
            return str(Decimal(value.numerator) / Decimal(value.denominator))
    return value


def export_feature(record):
    variance = record["prior_variance"]
    displacement = record["displacement"]
    standardized = None
    if variance and displacement is not None:
        with localcontext() as context:
            context.prec = 40
            standardized = (
                Decimal(decimal_text(displacement))
                / Decimal(decimal_text(variance)).sqrt()
            )
    return {key: decimal_text(value) for key, value in record.items()} | {
        "standardized_displacement": standardized,
    }


def signed_trigger(value, active):
    return (1 if value > 0 else -1) if active else 0


def rule_scores(record, settings):
    volume = record["volume_ratio"]
    low = record["low_above_prior_min"]
    base = volume is not None and volume <= settings.volume_threshold
    combined = base and low
    volume_scores = (
        (int(base), int(combined), int(volume <= settings.volume_sensitivity and low))
        if volume is not None
        else (None,) * 3
    )
    ma_scores = (
        int(combined) if volume is not None else None,
        *(
            int(combined and record[key] > 0)
            if volume is not None and record[key] is not None
            else None
            for key in ("ma_deviation", "ma_sensitivity_deviation")
        ),
    )
    displacement = record["displacement"]
    variance = record["prior_variance"]
    displacement_scores = (
        (
            signed_trigger(
                displacement, abs(displacement) >= settings.displacement_threshold
            ),
            signed_trigger(
                displacement,
                displacement**2 >= settings.standardized_threshold**2 * variance,
            )
            if variance
            else None,
            signed_trigger(
                displacement, abs(displacement) >= settings.displacement_sensitivity
            ),
        )
        if displacement is not None
        else (None,) * 3
    )
    return volume_scores, ma_scores, displacement_scores


def candidate_rows(features, settings):
    positive = ("FLAT->BULL", "up", "trough")
    negative = ("FLAT->BEAR", "down", "peak")
    for record in features:
        for (experiment, variants), scores in zip(
            RULES.items(), rule_scores(record, settings), strict=True
        ):
            for variant, score in zip(variants, scores, strict=True):
                for event_type, up, down in zip(
                    DIRECTIONS, positive, negative, strict=True
                ):
                    symbol, session = record["symbol"], record["date"]
                    yield {
                        "symbol": symbol,
                        "date": session,
                        "experiment": experiment,
                        "variant": variant,
                        "type": event_type,
                        "candidate_id": f"{symbol}|{experiment}|{variant}|{event_type}|{session}"
                        if score
                        else None,
                        "direction": up
                        if score and score > 0
                        else down
                        if score
                        else None,
                        "score": score,
                        "eligible": score is not None,
                    }
