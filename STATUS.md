# Project status / handoff

Updated: 2026-12-08 | Specification v0.1

| Milestone | State | Evidence |
|---|---|---|
| M0 Research-to-spec scaffold | Complete (document creation only) | README, specs, research digest, config and templates |
| M0.5 Dual-agent development infrastructure | Baselined | Owner workspace STATUS.md records validation |
| M1A Synthetic data and baseline ledger | Implementation verified | ADR-006, acceptance tests, local run registry |
| M1B Offline FinMind adapter | Integrated | ADR-008, `m1b-baseline` |
| Full M1 Data and baseline foundation | Closed | Owner workspace status and frozen M1 baselines |
| M2 Signal and label exploration | Closed | ADR-010, `m2-baseline` |
| M3 Regime and model validation | Closed · Owner accepted | ADR-011, ADR-012, `m3b-baseline` |
| M4 Tradable backtest and robustness | M4A and M4B closed · E09 pending | ADR-013–016, `m4b-baseline` |
| M5 Research dashboard and paper replay | Phase 1 closed · Owner accepted | ADR-019–020, `m5-phase1-baseline` |
| E10 Historical replay and daily simulation | Synthetic workflow closed · Owner accepted | ADR-021–022, `e10-baseline` |
| M6 Optional broker simulation | Deferred | Separate approval |

Owner 已核准 E10 合成離線流程結案。正式 E09 仍為成交證據不足。
詳細證據見 Owner workspace 的 STATUS.md 與 benchmark 封存。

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

## M3B 整合

ADR-012 記錄 E06 已核准的整合定義與保留固定規則的結果。
執行 `./scripts/check_m3b` 可離線重跑共用合成驗收。

## M3 結案 · 2026-12-07（台北）

Owner 接受 `m3b-baseline`（`66d89ac22183e95dca7a98d6cd5f82fee34d9457`）
為 M3 結案基準。M3A 完成狀態規則與時序執行驗證，M3B 完成 E06 固定
規則與 logistic regression 雙軌比較。整合版通過 82 項測試並重現凍結
輸出。M4 延續固定規則作為研究基準，Alpha Decay 與 Crowding Stress
列於 M3–M4 研究待辦。Holdout 維持空白。

## M4A 已核准 · 2026-12-07（台北）

ADR-013 記錄 E08 已核准的範圍。雙軌實作與進度以 Owner workspace 的
M4A-ASSIGNMENT.md、STATUS.md 與儀表板為準。

## M4A 整合 · 2026-12-07（台北）

Owner 已核准 ADR-014。M4A 整合保留 E08 驗收與成本敏感度診斷，
可用 `./scripts/check_m4a` 離線重跑。發布與私有開發證據見
Owner workspace 的 STATUS.md。E07 與 E09 仍各有決策閘門。

## M4A 結案 · 2026-12-07（台北）

Owner 接受 `m4a-baseline`（`71237e8aa1a9ba70124c3f52be11695c59afc47f`）
為 E08 結案基準。92 項離線測試通過，整合版重現凍結的合成與 0050
開發結果。相對曝險配對，固定規則在基本成本下平均淨報酬領先
3.28 個百分點，雙倍摩擦下落後 1.14 個百分點。交易稅尚未建模。
E07 組合映射及 E09 正式 holdout 各自待 Owner 核准，holdout 維持空白。

## M4B 已核准 · 2026-12-07（台北）

Owner 核准先跑未槓桿含稅診斷，再以 ADR-015 啟動 E07 雙軌。
使用凍結的 M4A 訊號與基準。E09 暫為登錄草案。

## M4B 整合 · 2026-12-07（台北）

Owner 核准 ADR-016。M4B 保留未槓桿固定規則作主要候選。
`./scripts/check_m4b` 可驗證換手延遲、缺訊號退場、逐日對帳與既有回歸。
私有開發診斷證據與發布資訊列於 Owner workspace 的 STATUS.md。

## M4B E07 結案 · 2026-12-07（台北）

Owner 接受 `m4b-baseline`（`f2a2fce5a3379ee7c2eb3d0cb8a12e3eabab7eb5`）
為 E07 結案基準。整合版通過 104 項離線測試並重現凍結結果。
00632R 映射在基本成本含稅時四折均落後，平均淨報酬為 −8.96%，
原 0050／現金規則為 5.19%。保留 0050／現金作主要研究候選。
E09 尚待事前登錄與 Owner 核准，holdout 維持空白。

## E09 合成工程已核准 · 2026-12-07（台北）

ADR-017 記錄已核准的驗證設計與判定門檻。先做雙軌合成工程，
正式來源、成交口徑、封存及開封待 Owner 核准。

## E09 合成工程整合 · 2026-12-07（台北）

ADR-018 記錄雙軌整合。執行 `./scripts/check_e09` 可驗證帳本、
配對重抽及判定。正式 E09 尚待來源、成交口徑與開封決策。

## M5 第一階段整合 · 2026-12-07（台北）

Owner 已核准整合。由 Work 候選保留來源快照、輸入內容與完整交易日曆
的可比性檢查，並補上三種資料錯配的回歸案例。Antigravity 的凍結輸出
用於交叉對帳。執行 `UV_OFFLINE=1 ./scripts/check_m5` 可重建離線唯讀
工作台與合成決策重播。實際瀏覽器的桌面與手機驗收待確認。
見 [ADR-019](decisions/ADR-019.md) 與 [ADR-020](decisions/ADR-020.md)。


## M5 第一階段結案 · 2026-12-08（台北）

Owner 接受 `m5-phase1-baseline`（`c7b5366eb4d4a734bfb7bb13ae4c30036921cfdf`）
為第一階段結案基準。120 項離線測試、合成帳本對帳，以及 1440、390、
320 px 瀏覽器驗收均通過。證據見 Owner workspace 的 STATUS.md
及 benchmark 封存。完整 E10 的逐日模擬流程待範圍核准。

## E10 合成離線流程整合 · 2026-12-08（台北）

Owner 已核准整合。主線保留 Work 的批次比對、逐日事件入口與
checkpoint 續跑，並以 Antigravity 的凍結結果獨立核對日帳與成交。
整合加入並行重送回歸，兩個程序重送同一交易日只接受一次。
`UV_OFFLINE=1 ./scripts/check_e10` 重建並驗證。
見 [ADR-021](decisions/ADR-021.md) 與 [ADR-022](decisions/ADR-022.md)。

## E10 合成離線流程結案 · 2026-12-08（台北）

Owner 接受 `e10-baseline`（`370f53a1fe07c7f2cdbddd6476585941ea03b0b1`）
為 E10 結案基準。整合版通過 128 項離線測試，293 筆合成日帳與
10 筆模擬成交全數對帳，並行重送只入帳一次。驗收依 ADR-021、ADR-022，
證據見 Owner workspace 的 STATUS.md 與 benchmark 封存。
正式 E09 維持成交證據不足，holdout 未啟動。M6 待獨立核准。
