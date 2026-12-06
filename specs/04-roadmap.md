# Milestone-driven exploration and implementation

Only open decisions for the active milestone. Each milestone has a pre-start approval and exit gate; owner can revise subsequent scope. These phases do not authorize trades.

| Milestone | Primary question | Deliverable / exit gate |
|---|---|---|
| M1 Data and baseline | Can we trust/reuse our foundation? | Validated source rights/history, canonical schema, repeatable buy-and-hold and simple timing baseline, tests |
| M2 Feature and label | Are proposed turning-point concepts measurable? | Versioned definitions, labels, causal feature tests, ablations on development data |
| M3 Regime and model | Does complexity or FLAT add value? | Walk-forward comparisons, model/threshold selection frozen, state transition tests |
| M4 Tradable robustness | Does the strategy survive realistic costs and risk? | Frozen holdout evaluation, matched-risk and instrument-policy comparisons, reconciliation and stress reports; go/no-go |
| M5 Workbench and replay | Can we understand and reproduce daily decisions? | Read-only dashboard, replay, diagnostics and paper ledger on approved policy |
| M6 Optional broker sim | Can execution handle failures safely? | Isolated Shioaji simulation, risk and OMS tests, no production credentials/orders |

## M1 — Data and baseline foundation (next)
Open decisions: (A) extend existing ETF-agnostic framework vs isolated companion vs fresh repo; inspect actual existing code and avoid duplicating working components. (B) primary/secondary historical source: TWSE, FinMind, or licensed alternative; check usable ranges, splits, distributions, timestamp availability, terms and costs. (C) canonical data store Parquet + manifests vs SQLite/DuckDB/existing storage. (D) daily signal instrument 0050 vs index for signal with ETF execution; benchmark mapping. (E) baseline engine existing validated code vs thin simulator vs LEAN spike; define capital/lot/cost and fill convention. (F) initial date coverage and validation protocol. Recommend starting with daily data, 0050, no leverage, local artifacts and reuse where appropriate; all provisional.

Before approval: present options with evidence, costs and expected effort; explicit acceptance tests and dependency constraints. After approval: implement adapter interface, synthetic fixtures, real authorized ingestion, calendar/adjustment tests, B0/B1/B2 baseline, reproducible run command and audit. Gate: authorized source manifest; data quality summary; deterministic repeated run; golden ledger/corporate-action test; no future-dependent features or fills; second-symbol config test; report actual baseline metrics or explain data blocker. If data unavailable, synthetic tests do not count as empirical completion.

## M2 — Feature and label exploration
Decide label family/horizon/neutral band, causal feature formulas, window/search budget, split design and event tolerance. Build feature registry, labels offline, rule scores, feature availability tests and ablations E01–E03. Gate: documented feature lineage, causal prefix invariance, label leakage tests, sample/coverage/class balance, comparisons and negative results. No final holdout use.

## M3 — Regime and model selection
Decide rule ensemble vs logistic regression vs LightGBM or HMM/change-point; calibrated probability vs score; hysteresis/FLAT vs two-state; cooldown and thresholds. Train/validate on chronological folds, compare E04–E06, report calibration, trade-off curves and robustness. Gate: predeclared criteria, state machine transition and data-failure tests, selected policy and code/config hash frozen before M4. No neural/RL until simple models show limitations with credible evidence.

## M4 — Realistic economic backtest
Decide whether to include actual 00631L/00632R histories, cost sources, liquidity/lot model, capital/risk budget, stress scenarios and final holdout rules. Keep unlevered version primary; pre-register portfolio comparisons before holdout. Test E07–E09; compare same date range, next-session execution, after costs, matched-risk control; use actual corporate actions and no synthetic leveraged fills. Gate: reconciliation, delay/cost/gap stress, benchmark and holdout report, uncertainty and signed go/no-go; failed edge means stop or redesign on new development data. No trading approval implied.

## M5 — Dashboard, shadow replay and paper ledger
Decide UI technology and operational cadence. Build a read-only dashboard from run artifacts, then optionally generate simulation-only daily signals using approved data. Test replay determinism, invalid data and restart. Gate: verified trace raw→feature→model→risk→intent→fill, no live execution route, clear status freshness and distinction between actual and hypothetical fills.

## M6 — Optional broker simulation
New approval required, including broker/API terms, simulation access and paper observation duration/event count. Implement simulation adapter behind independent OMS and risk interface, mock failure injection, order lifecycle and position reconciliation. Gate: rejection/partial fill/duplicate callback/disconnect/restart tests, fail-closed kill switch, no production routing or credentials. Any real-money deployment is a separate project scope with explicit human review of capital, risk, eligibility, security, legality and operational readiness; never infer permission from passing a milestone.

## 2026-12-06 · M2 研究範圍補充

依 ADR-009，M2 候選規格須分別定義及評估 Regime Transition、Trend Reversal
與 Local Peak/Trough。原 E01–E03、時間因果、消融、雙軌凍結與 holdout 規則
沿用。建議用可解釋規則搭配日頻 OHLCV，進階 AI 依 M3 的 E06 選用。
Alpha Decay 和 Crowding Stress 進入 M3–M4 待辦。M2 實作決策見
[M2 決策審查](07-m2-decision-review.md)。
