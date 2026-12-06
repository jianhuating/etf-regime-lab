"""Replay fold-local long/cash targets through the existing whole-share ledger."""

from dataclasses import replace
from decimal import Decimal
from statistics import mean

from scripts.m1a_ledger import Position

ZERO = Decimal(0)
SCENARIOS = {
    "zero": (0, 1),
    "base": (1, 1),
    "double": (2, 1),
    "extra_delay": (1, 2),
}


def scenario_config(config, name):
    multiplier, delay = SCENARIOS[name]
    return replace(
        config,
        commission_per_fill=config.commission_per_fill * multiplier,
        slippage=config.slippage * multiplier,
    ), delay


def execute(
    sessions,
    targets,
    bars,
    actions,
    config,
    strategy,
    delay,
    *,
    buy_budget=None,
    audit=False,
):
    """A changed close target replaces the pending target and restarts its open count."""
    symbol = config.traded_symbol
    position = Position(config.starting_cash)
    target = strategy == "B1" or buy_budget is not None
    budget_attempted = False
    target_index = -1
    eligible_opens = 0
    forced_exit = False
    rows, fills = [], []
    for index, (session, desired) in enumerate(zip(sessions, targets, strict=True)):
        bar = bars.get((symbol, session))
        available = bar is not None and bar.open_available
        split_change, entitlement = position.apply_actions(
            symbol, session, actions, False
        )
        open_dividends = position.pay_dividends(session, before_open=True)
        open_target = target
        fill = None
        if available and target != bool(position.shares) and not budget_attempted:
            eligible_opens += 1
            if eligible_opens >= delay:
                budget_attempted = buy_budget is not None
                fill = position.trade(
                    target,
                    bar,
                    config,
                    strategy,
                    symbol,
                    session,
                    buy_budget=buy_budget,
                )
                if fill:
                    fills.append(
                        fill
                        | {
                            "target_at": sessions[target_index]
                            if target_index >= 0
                            else None,
                            "delay_sessions": index - target_index,
                            "eligible_opens": eligible_opens,
                        }
                    )
        if not position.shares:
            forced_exit = False
        if bar is not None:
            position.mark = bar.close
        close_dividends = position.pay_dividends(session, before_open=False)
        if desired is None:
            if strategy == "B2":
                desired = target and bool(position.shares)
            else:
                forced_exit = forced_exit or bool(position.shares)
                desired = False
        desired = bool(desired) and not forced_exit
        if desired != target:
            target, target_index, eligible_opens = desired, index, 0
        value = position.shares * (position.mark or ZERO)
        rows.append(
            {
                "date": session,
                "open_available": available,
                "open_target": int(open_target),
                "target_after_close": int(target),
                "forced_exit": forced_exit,
                "shares": position.shares,
                "stale_mark": bar is None and position.mark is not None,
                "cash": position.cash,
                "nav": position.cash + value,
                "dividend_paid": open_dividends + close_dividends,
            }
        )
        if audit:
            rows[-1].update(
                mark=position.mark,
                market_value=value,
                split_share_change=split_change,
                dividend_entitlement=entitlement,
                dividend_before_open=open_dividends,
                dividend_at_close=close_dividends,
            )
    return rows, fills


def performance(rows, fills, capital):
    peak, drawdown = capital, ZERO
    for row in rows:
        peak = max(peak, row["nav"])
        drawdown = max(drawdown, 1 - row["nav"] / peak)
    traded = sum((row["quantity"] * row["price"] for row in fills), ZERO)
    average_nav = mean(row["nav"] for row in rows)
    return {
        "start": rows[0]["date"],
        "end": rows[-1]["date"],
        "sessions": len(rows),
        "starting_cash": capital,
        "final_nav": rows[-1]["nav"],
        "net_return": rows[-1]["nav"] / capital - 1,
        "max_drawdown": drawdown,
        "exposed_sessions": sum(row["shares"] > 0 for row in rows),
        "exposure_fraction": sum(row["shares"] > 0 for row in rows) / len(rows),
        "fills": len(fills),
        "gross_traded_value": traded,
        "turnover": traded / average_nav if average_nav else None,
        "commission": sum((row["commission"] for row in fills), ZERO),
        "slippage_cost": sum((row["slippage_cost"] for row in fills), ZERO),
        "mean_fill_delay": mean(row["delay_sessions"] for row in fills)
        if fills
        else None,
        "max_fill_delay": max((row["delay_sessions"] for row in fills), default=None),
    }
