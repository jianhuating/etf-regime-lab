# Research workbench specification (M5)

Read-only views over versioned artifacts, not a trading terminal. Earlier milestones may produce static reports. Do not build a UI before validating data and research semantics.

| View | Required content | Key interactions |
|---|---|---|
| Research overview | Active milestone, data coverage, approved strategy, evidence strength, run registry | Filter by instrument, date, model, experiment, split, status |
| Market/regime | OHLC/volume, regime timeline, component scores, invalid/stale state | Select date, inspect causal feature snapshot and model version |
| Experiment comparison | Baselines and variants, folds, net return, drawdown, costs, exposure, confidence intervals | Compare same date/risk/cost assumptions; show mismatches |
| Robustness | Parameter neighborhoods, cost/delay stress, regime breakdown, event count | Drill into weak periods; distinguish train/validation/holdout |
| Decision replay | Feature inputs, score, regime, target, risk reasons, simulated intent/fill | Trace via audit IDs, inspect data quality, export report |
| Study notes | Hypothesis, method, results, what we learned, decisions and next experiment | Open run manifests and ADRs |

Persistent banner: research / simulation only, latest data timestamp, snapshot ID and whether results are synthetic, development or held-out. Never display an uncalibrated rule score as a probability. Show data gaps and incomplete experiments rather than hiding them. No broker keys or order buttons. Provide export of Markdown/CSV/JSON derived results only within data rights. Acceptance: reproducible report from manifest; cross-check displayed metrics against files; invalid run/error handling; readable at desktop and mobile widths.
