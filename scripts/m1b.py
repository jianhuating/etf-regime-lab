"""Adapt one saved FinMind TaiwanStockPrice response and run the ledger offline."""

import argparse
import json
import subprocess
import sys
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from scripts.m1a import atomic_text, sha256, write_csv, write_json, write_ledger_csv
from scripts.m1a_inputs import (
    Bar,
    Config,
    day,
    load_actions,
    load_sessions,
    parse_ohlcv,
    rows,
)
from scripts.m1a_ledger import reconcile, simulate

PRICE_FIELDS = ("open", "max", "min", "close", "Trading_Volume")
BAR_FIELDS = ("symbol", "date", "open", "high", "low", "close", "volume")
LIMITATIONS = (
    "Single symbol in all three roles; daily raw prices and explicit session calendar.",
    "Corporate actions and suspensions are supplied separately; their completeness is not inferred.",
    "Dividend credit defaults to payment-date close; pre-open availability uses 09:00 Asia/Taipei.",
    "Whole shares, zero cash yield, and configurable flat commission and adverse slippage.",
)


def normalize_prices(payload, symbol, calendar):
    if (
        not isinstance(payload, dict)
        or type(payload.get("status")) is not int
        or payload["status"] != 200
        or not isinstance(payload.get("data"), list)
    ):
        status = payload.get("status") if isinstance(payload, dict) else None
        raise ValueError(f"invalid FinMind success envelope (status={status!r})")
    bars = {}
    normalized = []
    previous = None
    required = {"stock_id", "date", *PRICE_FIELDS}
    for index, row in enumerate(payload["data"], 1):
        if not isinstance(row, dict) or not required <= row.keys():
            raise ValueError(f"FinMind row {index}: missing required fields")
        if row["stock_id"] != symbol:
            raise ValueError(f"FinMind row {index}: wrong symbol (expected {symbol})")
        session = day(row["date"])
        if session not in calendar:
            raise ValueError(f"FinMind bar outside calendar: {symbol} {session}")
        if (symbol, session) in bars:
            raise ValueError(f"duplicate FinMind bar: {symbol} {session}")
        if previous is not None and session < previous:
            raise ValueError(f"out-of-order FinMind bar: {symbol} {session}")
        previous = session
        prices = parse_ohlcv(
            (row[name] for name in PRICE_FIELDS), f"{symbol} {session}"
        )
        opening, _, _, close, _ = prices
        bars[symbol, session] = Bar(opening, close, True)
        normalized.append(
            dict(zip(BAR_FIELDS, (symbol, session, *prices), strict=True))
        )
    return normalized, bars


def load_suspensions(path, symbol, calendar):
    suspended = set()
    for row in rows(path, ("symbol", "date")):
        session = day(row["date"])
        if row["symbol"] != symbol or session not in calendar:
            raise ValueError(
                f"invalid suspension symbol or session: {row['symbol']} {session}"
            )
        if session in suspended:
            raise ValueError(f"duplicate suspension: {symbol} {session}")
        suspended.add(session)
    return suspended


def check_coverage(sessions, bars, suspended, symbol):
    dates_with_bars = {session for _, session in bars}
    conflicts = suspended & dates_with_bars
    if conflicts:
        dates = ", ".join(session.isoformat() for session in sorted(conflicts))
        raise ValueError(f"bar exists for documented suspension: {symbol} {dates}")
    missing = set(sessions) - dates_with_bars - suspended
    if missing:
        dates = ", ".join(session.isoformat() for session in sorted(missing))
        raise ValueError(f"unexplained missing bars ({len(missing)}): {symbol} {dates}")
    return {
        "sessions": len(sessions),
        "bars": len(bars),
        "documented_suspension": len(suspended),
        "unknown_gap": 0,
    }


def run(args):
    paths = {
        name: getattr(args, name)
        for name in ("source", "sessions", "actions", "suspensions")
    }
    output = args.output
    root = (Path.cwd() / ".output").resolve()
    if not output.resolve().is_relative_to(root) or output.resolve() == root:
        raise ValueError("output must be a run subdirectory inside .output")
    if any(
        path.resolve().is_relative_to(output.resolve())
        for path in (*paths.values(), args.config)
    ):
        raise ValueError("inputs must be separate from the run output directory")

    config_values = json.loads(
        args.config.read_text(encoding="utf-8"), parse_float=Decimal
    )
    config = Config.parse(config_values)
    if {
        "bars",
        "actions",
        "sessions_end",
        "unavailable_execution_dates",
    } & config_values.keys():
        raise ValueError(
            "supply the full session, action and suspension files as CLI arguments"
        )
    symbol = config.signal_symbol
    if {config.traded_symbol, config.comparison_symbol} != {symbol}:
        raise ValueError(
            "the saved response must use the same symbol in all three roles"
        )

    sessions = load_sessions(args.sessions, None)
    calendar = set(sessions)
    payload = json.loads(args.source.read_text(encoding="utf-8"), parse_float=Decimal)
    normalized, bars = normalize_prices(payload, symbol, calendar)
    suspended = load_suspensions(args.suspensions, symbol, calendar)
    counts = check_coverage(sessions, bars, suspended, symbol)
    actions = load_actions(
        args.actions, calendar, {symbol}, allow_payment_availability=True
    )
    daily, fills = simulate(
        sessions, bars, actions, config, dividends_before_open=False
    )
    reconcile(
        sessions, bars, actions, config, daily, fills, dividends_before_open=False
    )
    counts.update(
        source_rows=len(payload["data"]),
        actions=len(actions),
        daily_nav_rows=len(daily),
        fill_rows=len(fills),
    )
    quality = {
        "data_class": args.data_class,
        "validation": "passed",
        "counts": counts,
        "documented_suspension_dates": sorted(suspended),
        "unexplained_gap_dates": [],
        "stale_mark_count": sum(row["stale_mark"] for row in daily),
        "limitations": LIMITATIONS,
    }
    manifest = {
        "schema_version": 1,
        "data_class": args.data_class,
        "execution_mode": "historical",
        "cost_case": "modeled_costs"
        if config.commission_per_fill or config.slippage
        else f"zero_cost_{args.data_class}",
        "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "worktree_clean": not subprocess.check_output(
            ["git", "status", "--porcelain"], text=True
        ).strip(),
        "python_version": sys.version.split()[0],
        "command": sys.orig_argv,
        "lock_sha256": sha256(Path("uv.lock")),
        "config_path": str(args.config),
        "config_sha256": sha256(args.config),
        "config": asdict(config),
        "input_paths": {name: str(path) for name, path in paths.items()},
        "input_sha256": {name: sha256(path) for name, path in paths.items()},
        "provider": {
            "name": "FinMind",
            "dataset": "TaiwanStockPrice",
            "envelope_status": payload["status"],
            "envelope_message": str(payload.get("msg", "")),
            "symbol": symbol,
        },
        "first_session": sessions[0],
        "last_session": sessions[-1],
        "counts": counts,
        "ledger_reconciliation": "passed",
        "limitations": LIMITATIONS,
    }
    inputs = output / "normalized"
    inputs.mkdir(parents=True, exist_ok=True)
    write_csv(inputs / "bars.csv", BAR_FIELDS, normalized)
    for name in ("sessions", "actions", "suspensions"):
        with atomic_text(inputs / f"{name}.csv") as stream:
            stream.write(paths[name].read_text(encoding="utf-8"))
    write_ledger_csv(output, daily, fills)
    write_json(output / "data-quality.json", quality)
    artifacts = (
        "normalized/bars.csv",
        "normalized/sessions.csv",
        "normalized/actions.csv",
        "normalized/suspensions.csv",
        "daily-nav.csv",
        "fills.csv",
        "data-quality.json",
    )
    manifest["artifact_sha256"] = {name: sha256(output / name) for name in artifacts}
    write_json(output / "manifest.json", manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    input_files = {
        "source": "source.json",
        "sessions": "sessions.csv",
        "actions": "actions.csv",
        "suspensions": "suspensions.csv",
    }
    parser.add_argument(
        "--input-dir", type=Path, help="directory with standard input filenames"
    )
    for name in input_files:
        parser.add_argument(f"--{name}", type=Path)
    for name in ("config", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument(
        "--data-class", required=True, choices=("synthetic", "historical")
    )
    args = parser.parse_args()
    explicit = [name for name in input_files if getattr(args, name) is not None]
    if args.input_dir is not None:
        if explicit:
            parser.error("--input-dir cannot be combined with individual input paths")
        for name, filename in input_files.items():
            setattr(args, name, args.input_dir / filename)
    elif len(explicit) != len(input_files):
        parser.error("provide --input-dir or all four individual input paths")

    try:
        run(args)
    except (
        ValueError,
        OSError,
        ArithmeticError,
        subprocess.CalledProcessError,
    ) as error:
        parser.exit(2, f"M1B: {error}\n")


if __name__ == "__main__":
    main()
