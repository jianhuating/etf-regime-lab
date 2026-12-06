# Project status / handoff

Updated: 2026-12-06 | Specification v0.1

| Milestone | State | Evidence |
|---|---|---|
| M0 Research-to-spec scaffold | Complete (document creation only) | README, specs, research digest, config and templates |
| M0.5 Dual-agent development infrastructure | Baselined | Owner workspace STATUS.md records validation |
| M1A Synthetic data and baseline ledger | Implementation verified | ADR-006, acceptance tests, local run registry |
| M1B Offline FinMind adapter | Synthetic candidate for owner freeze | `./scripts/check_m1b`, local handoff |
| Full M1 Data and baseline foundation | Pending separate approval and evidence | Historical source rights, coverage, and baseline validation |
| M2 Signal and label exploration | Not started | — |
| M3 Regime and model validation | Not started | — |
| M4 Tradable backtest and robustness | Not started | — |
| M5 Research dashboard and paper replay | Not started | — |
| M6 Optional broker simulation | Deferred | Separate approval |

Current gate: M1B candidate commit, owner freeze and independent evaluation.
See `decisions/ADR-006.md`, `runs/README.md`, and the clone-local
`.output/session-summary.md`. No historical baseline run exists.

Study notes: `research/study-notes.md`. Record subsequent changes here
rather than relying on chat history.

## M0.5 dual-agent setup

Owner approved the current Codex workspace with independent clones, owner
exchange and an empty holdout. See decisions/ADR-005.md and
specs/00-m0.5-dual-agent.md. The owner’s top-level STATUS.md records the
baseline and verification results. Open only the assigned clone. M1A received separate authorization in the owner brief.

## Integrated M1A baseline

The owner approved combining the Work ledger and Antigravity verification
approach. See ADR-007 and the owner workspace STATUS.md for the published
baseline and final check evidence. Historical data remains gated on M1B.

## Integrated M1B baseline

The owner approved integrating the Work offline adapter and adding the
Antigravity-style input-directory option. See ADR-008 and owner status
for the published tag, verification evidence, and M1 exit decision.

## M2 整合

Owner 已核准雙軌 M2 整合。ADR-010 記錄初始化 unknown、E03 的 t−1
窗口及共同消融日期。整合驗收與 M2 結案狀態以 Owner workspace 的 STATUS.md 為準。

## M3A 整合

ADR-011 記錄已核准的 oracle、自我檢查與逐次震盪明細。
發布與驗收證據見 Owner workspace 的 STATUS.md。
