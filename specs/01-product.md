# Product and research specification

## Scope and falsifiable objective
The 2026-11-27 Mirror Media article describes AITPF using price/volume structure, deviation from a mean, normalized market moves and an added cash state to reduce churn. It does not disclose enough to reproduce its algorithm. Its reported ~76% annual return versus ~43% for the market is a media claim, not a validation target. Our independent question: do these concepts provide incremental out-of-sample predictive and economic value after realistic costs, compared with simple strategies and equivalent-risk exposure?

## Users and stages
Initially one individual researcher. First deliver an auditable daily-bar research and backtest system; later a monitoring dashboard and simulated execution. No commercial advice, external customer accounts, real-money execution, automatic live orders, intraday latency goals or reinforcement learning in the initial scope. The system is not intended to manage retirement funds or any real portfolio without separate assessment.

## Functional requirements
| ID | Requirement | Acceptance evidence |
|---|---|---|
| FR-01 | Configurable universe, signal series, benchmark and trade mapping | Same pipeline runs on a second configured ETF without code change, using authorized data or labeled fixtures |
| FR-02 | Data ingestion, immutable raw snapshots and canonical bars with corporate actions and as-of metadata | Manifest, validation report, reproducible adjustment and calendar tests |
| FR-03 | Independently testable price/volume, deviation and normalized volatility features | Feature definitions, unit tests, no future leakage, ablation output |
| FR-04 | Bull/neutral/bear classification independent of tradable positions | State transition tests, scores or calibrated probabilities, explanation per timestamp |
| FR-05 | Compare 2-state, 3-state and long/cash strategies | Same inputs and costs; turnover, whipsaw, risk and return report |
| FR-06 | Separate portfolio mapping and risk policy | Exposure bounds, missing data behavior, no unsupported shorting or leveraged proxy fills |
| FR-07 | Event-ordered simulation and realistic Taiwan ETF costs | Ledger reconciliation, next-tradable-time fills, cost and liquidity sensitivity |
| FR-08 | Experiment registry, walk-forward and locked holdout | Versioned configs, split manifests, reproducible metrics, documented failed runs |
| FR-09 | Research dashboard and simulated replay | View signal decomposition, decisions, NAV, drawdown, benchmarks and audit trail |
| FR-10 | Optional broker adapter behind an isolated risk/OMS boundary | Simulation-only tests, duplicate/stale/restart handling; separately gated |

## Nonfunctional requirements
Determinism where practical; time-zone aware (Asia/Taipei exchange calendar, UTC storage allowed); transparent assumptions; full decision replay; no secrets in repo; explicitly report absent inputs, unverified costs and uncertainty. A successful engineering build need not imply a profitable strategy. Negative results or inability to obtain lawful data may stop the program.

## Candidate universes (research, not recommendations)
0050 is the initial signal/trade/benchmark instrument. Compare buy-and-hold 0050 and simple timing controls. Only after unlevered validation, consider policies using the actual historical 00631L daily 2x and 00632R daily inverse products. `BEAR` is a market regime, not an instruction to short-sell. These daily-reset ETFs have compounding, tracking, gap and suitability risks; use actual series and separate eligibility checks. Keep instrument availability and lot rules time-dependent. Later extend to other eligible ETFs by config.
