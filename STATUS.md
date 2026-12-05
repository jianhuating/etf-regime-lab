# Project status / handoff

Updated: 2026-12-05 | Specification v0.1

| Milestone | State | Evidence |
|---|---|---|
| M0 Research-to-spec scaffold | Complete (document creation only) | README, specs, research digest, config and templates |
| M1 Data and baseline foundation | Awaiting owner decision review | No implementation |
| M2 Signal and label exploration | Not started | — |
| M3 Regime and model validation | Not started | — |
| M4 Tradable backtest and robustness | Not started | — |
| M5 Research dashboard and paper replay | Not started | — |
| M6 Optional broker simulation | Deferred | Separate approval |

Current task: present M1 decisions; do not start code until approval. Existing ETF framework integration, actual data rights and environment remain unverified. No empirical run exists. All example config choices are proposals; none represents an approved trading policy.

Next required artifacts: M1 decision proposal, source/license verification, baseline design and test plan. After approval, data manifest, deterministic baseline run, tests and M1 gate report.

Latest snapshot: initial scaffold (no Git commit assigned). Study notes: `research/study-notes.md`. Record subsequent changes here rather than relying on chat history.

## M0.5 dual-agent setup

Owner approved the current Codex workspace with independent clones, owner
exchange and an empty holdout. See decisions/ADR-005.md and
specs/00-m0.5-dual-agent.md. The owner’s top-level STATUS.md records the
baseline and verification results. Open only the assigned clone. M1 is
pending separate authorization.
