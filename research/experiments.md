# Prioritized experiment backlog

All hypotheses are untested. Before each run fill `templates/experiment.md`, freeze scope and metrics, and register all outcomes. Use same cost, dates, splits and capital within comparisons. Do not change holdout after seeing results.

| ID | Hypothesis | Control vs variant | Main evidence / rejection criterion | Gate |
|---|---|---|---|---|
| E00 | Data and accounting are reliable | Independent source sample and hand-calculated fixtures vs pipeline | Missing/duplicated sessions, adjustment/fill/ledger discrepancy; any material unexplained discrepancy blocks | M1 |
| E01 | Sequential price-volume pattern adds signal | Volume contraction alone vs contraction + causal failure to make new lows | Incremental balanced accuracy/event precision and economic value on validation; no gain rejects | M2 |
| E02 | Mean deviation adds distinct information | Price-volume only vs plus normalized MA deviation | Ablation across folds; check correlation and regime dependency | M2 |
| E03 | Normalized movement is more stable | Fixed point move vs percentage/ATR/volatility-scaled movement | Cross-period parameter stability and predictive quality; no future scale | M2 |
| E04 | Neutral state reduces whipsaw | Two-state BULL/BEAR vs three-state BULL/FLAT/BEAR with comparable confidence; plus long/cash control | Net churn cost, exposure, whipsaw, drawdown, missed upside; compare same mapping/risk where possible | M3 |
| E05 | Hysteresis improves transitions | Single threshold vs distinct entry/exit thresholds and optional cooldown | Reduced churn without excessive lag or lost net value | M3 |
| E06 | Model complexity adds durable skill | Rule score → logistic → LightGBM; HMM/change-point optional | Walk-forward incremental benefit, calibration, uncertainty, parameter stability; reject unnecessary complexity | M3 |
| E07 | Portfolio mapping adds value beyond exposure | 0050/cash vs 0050/00632R vs 00631L/cash/00632R, only when approved | Actual product history; equal-risk and common dates; cost, risk and compounding effects; compare leverage-matched passive control | M4 |
| E08 | Edge survives implementation friction | Base assumptions vs cost increases, delayed fills, gaps, liquidity and missing data | Sensitivity and risk budget; failure if edge depends on unrealistic fills | M4 |
| E09 | Result generalizes | Frozen selected strategy vs strongest simple baseline on locked final holdout; second ETF separately if licensed | Predeclared net risk-adjusted threshold, uncertainty and regime stability; reject if weak or inconclusive | M4 |
| E10 | Research and simulation semantics match | Historical event replay vs paper workflow | Same input → same decision; reconciliation and trace consistency | M5/M6 |

Later branch (not approved): intraday data, other markets, macro/alternative data, neural models or RL. Each needs a hypothesis, evidence for unmet need, lawful data and a new decision. No exploration by model proliferation alone.
