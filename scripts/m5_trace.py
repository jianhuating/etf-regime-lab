"""Build date/phase trace records from verified synthetic ledger rows."""

from collections import defaultdict
from decimal import Decimal
from fractions import Fraction

from scripts.m1a import sha256
from scripts.m1a_inputs import Bar, day
from scripts.m2_features import decimal_text
from scripts.m3a import simulation_config
from scripts.m3b_validation import fixed_class
from scripts.m4b import replay
from scripts.m4b_actions import Split
from scripts.m4b_ledger import CASH, SELL_TAX
from scripts.m5_source import json_data


def needed_orders(shares, target, budget_spent):
    result = [
        (symbol, "sell")
        for symbol, count in shares.items()
        if count and symbol != target
    ]
    if target is not None and not shares[target] and not budget_spent:
        result.append((target, "buy"))
    return result


def target_record(symbol):
    return {"asset": symbol, "exposure": "long" if symbol else "cash"}


def execution_path(frames, fills, bars, *, delay, budgeted):
    by_day = defaultdict(list)
    for fill in fills:
        by_day[fill["date"]].append(fill)
    pending, budget_spent = {}, False
    shares = dict.fromkeys(frames[0]["positions"], 0)
    prior_session = None
    for frame in frames:
        date_value = frame["date"]
        trades = by_day[date_value]
        fill_keys = {(row["symbol_traded"], row["side"]) for row in trades}
        before = {
            asset: count + frame["split_changes"][asset]
            for asset, count in shares.items()
        }
        opening_orders = needed_orders(before, frame["open_target"], budget_spent)
        intents, live = [], {}
        for key in opening_orders:
            asset, side = key
            introduced, count = pending.get(key, (prior_session, 0))
            bar = bars.get((asset, date_value))
            available = bar is not None and bar.open_available
            count += int(available)
            filled = key in fill_keys
            if filled:
                reason = "simulated_open_fill"
            elif not available:
                reason = "asset_open_unavailable"
            elif count < delay:
                reason = "eligible_open_delay"
            elif (
                side == "buy"
                and any(before.values())
                and not any(t["side"] == "sell" for t in trades)
            ):
                reason = "previous_position_not_sold"
            else:
                reason = "purchase_budget_below_one_share"
            if (
                budgeted
                and side == "buy"
                and (filled or reason == "purchase_budget_below_one_share")
            ):
                budget_spent = True
            elif not filled:
                live[key] = introduced, count
            intents.append(
                {
                    "asset": asset,
                    "side": side,
                    "first_target_session": introduced,
                    "target_phase": "session_close"
                    if introduced
                    else "start_of_window",
                    "eligible_opens": count,
                    "required_eligible_opens": delay,
                    "status": "filled" if filled else "unfilled",
                    "reason": reason,
                }
            )
        shares = frame["positions"]
        after = needed_orders(shares, frame["close_target"], budget_spent)
        cancelled = [
            {"asset": asset, "side": side, "reason": "close_target_replaced"}
            for asset, side in live
            if (asset, side) not in after
        ]
        pending = {key: live.get(key, (date_value, 0)) for key in after}
        yield {
            "phase": "session_open",
            "opening_target": target_record(frame["open_target"]),
            "intents": intents,
            "cancelled_after_close": cancelled,
            "simulated_fills": [
                row | {"phase": "session_open", "simulated": True} for row in trades
            ],
            "no_fill_reason": None
            if trades
            else (
                intents[0]["reason"]
                if intents
                else "no_prior_session_signal"
                if prior_session is None and frame["open_target"] is None
                else "no_position_change_requested"
            ),
        }
        prior_session = date_value


def quote(bar):
    return (
        {"open": bar.open, "close": bar.close, "open_available": bar.open_available}
        if bar
        else None
    )


def e09_decision(strategy, source, row):
    date_value = row["date"]
    feature = source["features"][date_value]
    score = feature["displacement"] if strategy == "fixed" else None
    signal_day = state = None
    if strategy == "fixed":
        if score is None:
            reason = (
                "missing_bar" if not feature["bar_present"] else "displacement_warmup"
            )
        else:
            signal_day = feature["feature_available_at"]
            state = fixed_class(score, inclusive=True)
            reason = (
                "valid_cash_signal"
                if state != "BULL"
                else (
                    "missing_signal_exit_still_pending"
                    if row["target_after_close"] is None
                    else "valid_long_signal"
                )
            )
    elif strategy == "B2":
        signal = source["sma"][date_value]
        if signal is None:
            reason = "missing_bar" if not feature["bar_present"] else "sma_warmup"
        else:
            state = "ABOVE_SMA" if signal else "AT_OR_BELOW_SMA"
            signal_day = date_value
            reason = "valid_long_signal" if signal else "valid_cash_signal"
    else:
        reason = {
            "B0": "cash_control",
            "B1": "buy_and_hold_control",
            "exposure_matched": "frozen_training_budget",
        }[strategy]
    return {
        "phase": "session_close",
        "score": decimal_text(score),
        "score_reason": None
        if score is not None
        else (reason if strategy == "fixed" else "benchmark_does_not_use_fixed_score"),
        "score_available_at": {"session": signal_day, "phase": "session_close"}
        if score is not None
        else None,
        "signal_available_at": {"session": signal_day, "phase": "session_close"}
        if signal_day is not None
        else None,
        "state": state,
        "target": target_record(row["target_after_close"]),
        "reason": reason,
    }


def e09_frames(symbol, daily):
    return [
        {
            "date": row["date"],
            "positions": {symbol: row["shares"]},
            "split_changes": {symbol: row["split_change"]},
            "open_target": row["open_target"],
            "close_target": row["target_after_close"],
        }
        for row in daily
    ]


def e09_traces(run, source, scenario, strategy, daily, fills):
    symbol = source["symbol"]
    frames = e09_frames(symbol, daily)
    executions = execution_path(
        frames,
        fills,
        source["bars"],
        delay=run["execution"]["eligible_open_delay"],
        budgeted=strategy == "exposure_matched",
    )
    for row, execution in zip(daily, executions, strict=True):
        d = row["date"]
        if strategy == "B0":
            execution["no_fill_reason"] = "cash_control"
        yield {
            "run_id": run["run_id"],
            "symbol": symbol,
            "scenario": scenario,
            "strategy": strategy,
            "date": d,
            "input": {
                "symbol": symbol,
                "session": d,
                "fixture_id": "m2-v2",
                "snapshot_sha256": run["snapshot_sha256"],
                "source_input_sha256": run["input_sha256"],
                "quote": quote(source["bars"].get((symbol, d))),
                "quote_reason": None
                if (symbol, d) in source["bars"]
                else "missing_daily_bar",
                "source_timestamp": None,
                "source_timestamp_reason": "session_and_phase_only",
            },
            "decision": e09_decision(strategy, source, row),
            "execution": execution,
            "ledger": {
                key: value
                for key, value in row.items()
                if key not in ("date", "symbol", "open_target", "target_after_close")
            }
            | {"phase": "session_close", "positions": {symbol: row["shares"]}},
        }


def oracle_replay(path):
    case = json_data(path)
    dates = [day(row[0]) for row in case["sessions"]]
    pair = ("LONG", "INVERSE")
    snapshots = {
        (asset, d): Bar(Decimal(price), Decimal(price), True)
        for d, row in zip(dates, case["sessions"], strict=True)
        for asset, price in zip(pair, row[1:3], strict=True)
        if price is not None
    }
    split = case["inverse_reverse_split"]
    effective, pay = (
        dates[split["effective_session"] - 1],
        dates[split["cash_pay_session"] - 1],
    )
    actions = {
        ("INVERSE", effective, "split"): Split(
            Fraction(1, split["old_units_per_new"]),
            pay,
            Decimal(split["nav_per_new_unit"]),
        )
    }
    config = simulation_config(
        {
            "starting_cash": case["starting_cash"],
            "commission_per_fill": case["commission"],
            "slippage": case["slippage"],
            "b2_sma_window": 5,
        },
        "LONG",
    )
    if Decimal(case["sell_tax"]) != SELL_TAX:
        raise ValueError("M4B oracle: unsupported sell tax")
    states = [row[3] for row in case["sessions"]]
    targets = [
        {"BULL": "LONG", "BEAR": "INVERSE", "FLAT": CASH}[state] for state in states
    ]
    rows, fills = replay(
        dates, targets, (snapshots, actions, pair), config, 1, "inverse_mapping"
    )
    expected = [[*row[:4], Decimal(row[4])] for row in case["fills"]]
    actual = [
        [
            dates.index(row["date"]) + 1,
            row["symbol_traded"],
            row["side"],
            row["quantity"],
            row["sell_tax"],
        ]
        for row in fills
    ]
    ledger = [
        [
            row[key]
            for key in (
                "long_shares",
                "inverse_shares",
                "cash",
                "fractional_receivable",
                "nav",
            )
        ]
        for row in rows
    ]
    if actual != expected or ledger != [
        [*row[:2], *map(Decimal, row[2:])] for row in case["closing_ledger"]
    ]:
        raise ValueError("M4B oracle: fills or closing ledger mismatch")
    return dates, pair, snapshots, states, rows, fills, sha256(path)


def oracle_traces(run, replayed):
    dates, pair, bars, states, rows, fills, digest = replayed
    frames = [
        {
            "date": row["date"],
            "positions": dict(
                zip(pair, (row["long_shares"], row["inverse_shares"]), strict=True)
            ),
            "split_changes": dict(
                zip(
                    pair,
                    (row["long_split_change"], row["inverse_split_change"]),
                    strict=True,
                )
            ),
            "open_target": row["open_target"],
            "close_target": row["target_after_close"],
        }
        for row in rows
    ]
    executions = execution_path(frames, fills, bars, delay=1, budgeted=False)
    for d, state, row, frame, execution in zip(
        dates, states, rows, frames, executions, strict=True
    ):
        yield {
            "run_id": run["run_id"],
            "symbol": run["symbol"],
            "scenario": "oracle",
            "strategy": "oracle_replay",
            "date": d,
            "input": {
                "symbol": run["symbol"],
                "session": d,
                "fixture_id": "m4b-v1",
                "snapshot_sha256": run["snapshot_sha256"],
                "source_input_sha256": {"oracle.json": digest},
                "quotes": {asset: quote(bars.get((asset, d))) for asset in pair},
                "quote_reason": "missing_asset_bar"
                if any((asset, d) not in bars for asset in pair)
                else None,
                "source_timestamp": None,
                "source_timestamp_reason": "session_and_phase_only",
            },
            "decision": {
                "phase": "session_close",
                "score": None,
                "score_available_at": None,
                "score_reason": "state_injected_by_oracle",
                "signal_available_at": {"session": d, "phase": "session_close"},
                "state": state,
                "target": target_record(row["target_after_close"]),
                "reason": "frozen_oracle_case",
            },
            "execution": execution,
            "ledger": {
                key: value
                for key, value in row.items()
                if key not in ("date", "open_target", "target_after_close")
            }
            | {"phase": "session_close", "positions": frame["positions"]},
        }
