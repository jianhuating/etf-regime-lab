# Project status / handoff

Updated: 2026-12-05 | Specification v0.1

| Milestone | State | Evidence |
|---|---|---|
| M0 Research-to-spec scaffold | Complete (document creation only) | README, specs, research digest, config and templates |
| M0.5 Dual-agent development infrastructure | Baselined | Owner workspace STATUS.md records validation |
| M1 Data and baseline foundation | Awaiting owner decision review | No implementation |
| M2 Signal and label exploration | Not started | — |
| M3 Regime and model validation | Not started | — |
| M4 Tradable backtest and robustness | Not started | — |
| M5 Research dashboard and paper replay | Not started | — |
| M6 Optional broker simulation | Deferred | Separate approval |

Current task: verify the M0.5 setup in the assigned clone and stop. Future M1
decisions cover existing framework reuse, data rights, baseline design and
tests. Example config choices are proposals. No empirical run exists.

Study notes: `research/study-notes.md`. Record subsequent changes here
rather than relying on chat history.

## M0.5 dual-agent setup

Owner approved the current Codex workspace with independent clones, owner
exchange and an empty holdout. See decisions/ADR-005.md and
specs/00-m0.5-dual-agent.md. The owner’s top-level STATUS.md records the
baseline and verification results. Open only the assigned clone. M1 is
pending separate authorization.
