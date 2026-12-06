"""Offline event labels with explicit knowledge dates."""

UNKNOWN = "unknown"
NEGATIVE = "negative"
EVENT = "event"


def label(symbol, event_type, date, available=None, direction=None):
    return {
        "symbol": symbol,
        "type": event_type,
        "date": date,
        "status": EVENT if direction else NEGATIVE if available else UNKNOWN,
        "direction": direction,
        "event_id": f"{symbol}|{event_type}|{date}|{direction}" if direction else None,
        "event_at": date if direction else None,
        "confirmed_at": available if direction else None,
        "label_available_through": available,
    }


def regime_labels(symbol, sessions, features, settings):
    event_type = "regime_transition"
    result = [label(symbol, event_type, date) for date in sessions]
    active = pending_state = None
    pending = []
    for i, (date, feature) in enumerate(zip(sessions, features, strict=True)):
        ret = feature["regime_return"]
        if ret is None:
            active = pending_state = None
            pending.clear()
            continue
        state = (
            "BULL"
            if ret > settings.regime_threshold
            else "BEAR"
            if ret < -settings.regime_threshold
            else "FLAT"
        )
        if state != pending_state:
            if active is not None:
                for old in pending:
                    result[old] = label(symbol, event_type, sessions[old], date)
            pending.clear()
            pending_state = state
        if state == active:
            result[i] = label(symbol, event_type, date, date)
            continue
        pending.append(i)
        if len(pending) == settings.regime_confirmation:
            if active is not None:
                first = pending[0]
                direction = f"{active}->{state}"
                for index in pending:
                    result[index] = label(
                        symbol,
                        event_type,
                        sessions[index],
                        date,
                        direction if index == first else None,
                    )
            active = state
            pending.clear()
    return result


def window_labels(symbol, sessions, panel, settings):
    closes = [bar.close if bar is not None else None for bar in panel]
    for event_type, window in (
        ("trend_reversal", settings.reversal_window),
        ("local_peak_trough", settings.pivot_window),
    ):
        for i, date in enumerate(sessions):
            if i < window or i + window >= len(sessions):
                yield label(symbol, event_type, date)
                continue
            span = closes[i - window : i + window + 1]
            if None in span:
                yield label(symbol, event_type, date)
                continue
            center = span[window]
            direction = None
            if event_type == "trend_reversal":
                left, right = center / span[0] - 1, span[-1] / center - 1
                threshold = settings.reversal_threshold
                if left >= threshold and right <= -threshold:
                    direction = "down"
                elif left <= -threshold and right >= threshold:
                    direction = "up"
            else:
                neighbors = span[:window] + span[window + 1 :]
                if center > max(neighbors):
                    direction = "peak"
                elif center < min(neighbors):
                    direction = "trough"
            yield label(symbol, event_type, date, sessions[i + window], direction)
