# Proposed architecture and interfaces

Status: proposal; lock choices per milestone. Prefer a modular Python monolith and local storage for the first research slice, not a distributed system. Reuse existing ETF research components if validated.

```mermaid
flowchart TD
    A[Authorized historical data] --> B[Ingest and validate]
    B --> C[Immutable raw and canonical store]
    C --> D[Point-in-time features]
    C --> L[Offline labels only]
    D --> E[Independent signal modules]
    E --> F[Regime ensemble and state machine]
    L -. training and evaluation only .-> F
    F --> G[Portfolio mapping]
    G --> H[Independent risk policy]
    H --> I[Event-driven simulator or simulated OMS]
    I --> J[Ledger and performance]
    J --> H
    C --> K[Experiment registry and audit]
    F --> K
    H --> K
    J --> K
    K --> M[Research dashboard]
```

## Logical module contracts
| Module / proposed path | Input | Output and invariant |
|---|---|---|
| data/providers | symbol, date range, entitlement | Raw snapshot + manifest; no silent provider fallback |
| data/canonical | raw bars, corporate actions, session calendar | `Bar`: instrument_id, session, end_ts, available_at, OHLCV, currency, source_id, quality flags; raw execution prices separate from research adjustments |
| features | as-of bar history, config | FeatureSnapshot: feature_set_version, as_of, max_input_available_at, values, validity flags; all inputs available at decision time |
| labels | future returns/path, horizon, thresholds | Label: t, horizon_end, class, label_version; offline training only; purge overlap |
| signals | FeatureSnapshot + frozen model | Signal: timestamp, module scores, validity, model ID, explanations; probabilities only if meaningfully calibrated |
| regime | Signal, prior regime, policy config | RegimeDecision: BULL/FLAT/BEAR, confidence/score, reason, effective timestamp; hysteresis/cooldown configurable |
| portfolio | RegimeDecision, universe, positions | TargetWeights: mapped symbols, cash, gross exposure, reasons; no broker interaction |
| risk | targets, current account, data quality, rules | RiskDecision: allow/modify/reject, constrained target, reason, audit ID; fail-closed |
| execution | approved intent, market events | Simulated orders/fills/rejects with IDs, timestamps, fees, price and quantity; no same-bar lookahead |
| ledger | fills, distributions, corporate actions | Cash, position, realized/unrealized P&L and NAV; independently reconcilable |
| evaluation | ledger, benchmark, splits, labels | Metrics, diagnostics, uncertainty and comparison reports |
| registry | code/config/data hashes, run metadata | Immutable run ID, manifest and results; dashboard read-only |

Events carry `run_id`, schema version and relevant parent IDs. Decision time <= intent time <= fill time; available_at <= decision time. Feature generation must be invariant to appending future bars. A stale feed or missing required data forbids new exposure; existing-position handling must be an explicit tested policy. Do not treat an invalid signal as a confirmed FLAT regime.

## Technology decision candidates
| Layer | Proposed starting option | Alternative / upgrade trigger |
|---|---|---|
| Language/runtime | Python, isolated env, pinned dependency lock | Existing project runtime if compatible |
| Data | TWSE reference + FinMind adapter after terms review | Other licensed provider if history or corporate actions inadequate |
| Storage | Parquet + JSON manifests, optional DuckDB query layer | SQLite/Postgres when durable multi-user or concurrent writes are needed |
| Research | NumPy/pandas or Polars, scikit-learn | Qlib when repeated ML workflow justifies integration; LightGBM after simple baselines |
| Backtest | Minimal event-ordered simulator / existing validated engine | LEAN if multi-market or fidelity warrants cost; vectorbt for independent quick sweeps subject to license review |
| UI | Static HTML or Streamlit after M4 | Existing workbench or browser frontend if justified |
| Simulation | Local mock/replay | Shioaji simulation, subject to separate approval and access |
| Orchestration | CLI + config; no background worker required | Scheduler only after deterministic replay |

No dependencies selected or installed yet. Verify actual versions, licensing, API limits, and cross-platform setup at approval. Build domain-specific feature definitions, regime policy and experiment traceability; reuse generic data/ML libraries and tested engine components where sensible.

## Planned repository shape
`src/etf_regime/` with modules above; `tests/{unit,integration,regression}/`; `config/` for versioned variants; `runs/<run_id>/` for manifest and results; `data/` local only and ignored by Git. Create implementation files only after M1 approval. No absolute paths, no external service required to run fixtures. CLI contract to propose in M1: `validate-data`, `backtest`, `experiment`, `report` (names illustrative, not runnable today).
