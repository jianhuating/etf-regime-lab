# Evidence register and research digest

Source: Deep Research report dated 2026-12-04, **台股「AI 抓拐點」系統實作研究：從文章概念到可落地架構、可重用開源元件與台灣法規**. This register summarizes its findings; it is not a new independent audit of the sources. Preserve the full report separately if available. Links below are starting points; verify current versions, terms, capability and access at the relevant milestone.

| ID | Finding | Evidence type / limit | Design implication | Reference |
|---|---|---|---|---|
| R01 | Price-volume sequence, mean deviation, normalized market moves, three-state cash option | Media description, exact algorithm undisclosed | Test independent feature modules and 2/3-state ablation | [Mirror Media article](https://www.mirrormedia.mg/story/20261127money004) |
| R02 | ~76% versus ~43% performance claim | Media claim; no independently verified trade ledger, cost or OOS protocol | Do not treat as benchmark or target | R01 |
| R03 | Separate alpha, portfolio, risk, execution; reuse logic in research/live | Commercial architecture and open-source implementation; adoption figures vendor-reported | Adopt boundaries; evaluate LEAN only after fit check | [LEAN](https://github.com/QuantConnect/Lean), [QuantConnect](https://www.quantconnect.com/) |
| R04 | Strategy composition, backtest and automation | Commercial product pattern; not proof of alpha | Separate strategy config and execution | [Composer](https://www.composer.trade/) |
| R05 | Decoupled signals/alerts from execution | TradingView webhook pattern; reliability limitations | Optional notification interface, not reliable order bus | [TradingView](https://www.tradingview.com/) |
| R06 | Broker abstractions and order lifecycle | Commercial API documentation | Independent simulated OMS and broker interface | [IBKR API](https://www.interactivebrokers.com/campus/ibkr-api-page/) |
| R07 | Qlib, ML research workflows | Open-source candidate; report notes MIT license | Spike after simple model baseline | [Qlib](https://github.com/microsoft/qlib) |
| R08 | Vectorized backtests; RL and other engines | Report identifies vectorbt Commons Clause, FinRL MIT, backtrader GPL; recheck exact versions | Optional references; no RL in MVP | [vectorbt](https://github.com/polakowo/vectorbt), [FinRL](https://github.com/AI4Finance-Foundation/FinRL), [backtrader](https://github.com/mementum/backtrader) |
| R09 | Taiwan historical market data | Provider coverage/terms must be checked; code license differs from data rights | TWSE reference, FinMind candidate; validate corporate actions | [TWSE OpenAPI](https://openapi.twse.com.tw/), [FinMind](https://github.com/FinMind/FinMind) |
| R10 | Taiwan broker data, callbacks and simulated orders | Official broker API; account/access requirements; verify separately | Defer integration to M6; isolate simulation | [Shioaji](https://github.com/Sinotrade/Shioaji), [docs](https://sinotrade.github.io/) |
| R11 | 00631L and 00632R daily reset and eligibility | Product objectives and risks, not equivalent to long-horizon index multiples | Real series, eligibility and separate risk tests | [Yuanta ETFs](https://www.yuantaetfs.com/) |
| R12 | Market data use and automated advice restrictions | Report's legal synthesis; not legal advice or current re-verification | Personal research scope; review terms; obtain legal review before any client-facing activity | [Taiwan laws](https://law.moj.gov.tw/), [FSC](https://www.fsc.gov.tw/), [TWSE](https://www.twse.com.tw/) |

## Traceability
R01/R02 → E01–E06; R03/R06/R10 → architecture and simulation gates; R04/R05 → dashboard; R07/R08 → model/engine decision; R09/R11/R12 → data and economic validation gates.

## Evidence intake template
For each new claim record source URL, title, publisher, published/event/access dates, primary vs secondary vs vendor claim, exact supporting evidence, version/commit/license/data terms, relevance to requirement/experiment, uncertainty, verification owner and status. Separate observed data, hypothesis, design proposal and independently reproduced result. No vendor adoption statistic implies a strategy is profitable.
