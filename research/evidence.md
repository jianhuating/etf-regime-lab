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

## 2026-12-06 · AI-aware Robustness 證據補充

來源為英文 Deep Research 報告 *AI Adoption and ETF Trading Strategies:
Market Impact, Crowding Risk, and a Practical Research Framework*（13 頁，
SHA-256 `9f2fe4b079e73f69d49006be159625682e7e500adb3faf00761274f54e62b4f9`）。
以下保留報告主張與原始研究的連結。只有註明已核對的項目經本次查閱原始來源，
其餘仍是文獻待核對項目。報告第 8 頁成本公式轉錄不完整，成本研究沿用既有
研究協定及 E08 的情境設計。

| ID | 證據與適用限制 | 專案用途 |
| --- | --- | --- |
| R13 | McLean 與 Pontiff 發現公開後的股票預測因子報酬衰減。已核對原文摘要，樣本為橫斷面股票因子。 [原始論文](https://doi.org/10.1111/jofi.12365) | Alpha Decay 假說依據。0050 的衰減速度及其與 AI 採用的因果關係仍待檢驗。 |
| R14 | 報告引用 AI 基金及 LLM 新聞訊號研究，提出工具普及可能降低部署優勢。研究樣本、識別方法及工作論文版本各異，待核對。 [NBER 工作論文](https://www.nber.org/papers/w35273) · [LLM 新聞研究](https://doi.org/10.48550/arXiv.2304.07619) | 把 AI 採用視為可能的競爭機制。維持簡單對照組，進階模型依 E06 評估。 |
| R15 | 歷史量化去槓桿案例與金融穩定評估提示壓力下共同減碼及流動性撤出。兩者分別是歷史事件研究及風險機制評估，待核對。 [Khandani 與 Lo](https://www.nber.org/papers/w14465) · [FSB](https://www.fsb.org/2024/11/fsb-assesses-the-financial-stability-implications-of-artificial-intelligence/) | Crowding Stress 研究。把代理變數、曝險重疊與成交摩擦分開報告。 |
| R16 | BIS 債券 ETF 研究說明申贖籃子與標的流動性如何影響套利。已核對原文，結果適用於該研究的債券 ETF。 [BIS 原文](https://www.bis.org/publications/anatomy-bond-etf-arbitrage) | 保留 ETF 結構差異。日成交量可作篩選，價差、深度、申贖與折溢價需要各自的資料。 |
| R17 | 報告引用 IMF 對 AI ETF 周轉率及市場壓力傳導的討論。觀察到的周轉差異與假設中的壓力機制須分開，待核對。 [IMF GFSR](https://www.imf.org/en/Publications/GFSR/Issues/2024/10/22/global-financial-stability-report-october-2024) | 保守設計成本敏感度。M2 只建立因果特徵與事件評估，不估計市場衝擊或 AI 因果效果。 |

追溯關係為 R13–R14 → Alpha Decay、E06，R15–R17 → Crowding Stress、E08。
使用者核准的是研究方向與候選範圍，專案的實證結果仍需另行取得。

## R04 Stage A

封存於 `owner/benchmark/r04-stage-a-v1.0/`。R03A 還原 442 檔，已保存原決議與原資料版本。Stage A 有 972 組純描述窗，模型訓練與策略回測未執行。

## 2026-12-09 · R04 Temporal Evidence Contract Amendment（ADR-032）

詳見 [r04-temporal-evidence-contract-amendment.md](r04-temporal-evidence-contract-amendment.md) §2（`E-AC1` Arnott, Harvey & Markowitz 2019 DOI `10.3905/jfds.2019.1.064`；`E-AC2` López de Prado 2018 & Bailey et al. 2014；`E-AC3` CRSP 市場成交價與 Compustat PIT 會計重編區分；`E-TW1..E-TW6` 本機凍結 TWSE 2012/2019/2020/2022 規則、使用條款與 18 件 MOPS T3 公告封存）。所有補充查核均符合 Free-first 與個人非商業研究條款，僅支持離線 `CRE_DEVELOPMENT_ONLY`，不改變 Strict PIT `Q1–Q6` 或原 `dataset-admission-matrix.csv`。
