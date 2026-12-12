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

Research dashboard: `research/dashboard.html` (source of truth: `research/dashboard-data.json`; rebuild deterministically via `python3 -m scripts.render_dashboard` whenever a step is completed).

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

## R04 Stage A

九份歷史證據已保存。新增 Strict PIT 資格 0，DC1 僅候選。177 項測試通過，待 A-G7。

## R04 Temporal Evidence Contract Amendment · 2026-12-09（台北）

Owner 有條件結案 Stage A，並於 Antigravity 確認交接 `r04-temporal-20261209-01` ACK 後核准 [ADR-032](decisions/ADR-032.md)（採納 D1-A 至 D5-A）：建立 CRE（Causal Research Eligibility，`CRE-1..CRE-7`）與 Strict PIT Certification（`Q1–Q6` 不變）雙層架構，以 DC1（台北當日 18:00）為 CRE 主要決策時鐘；維持原 `config/r04a/dataset-admission-matrix.csv` 零修改與新增 Strict PIT 0。原核心 `0050-m3b-v1`（2018–2024，1,705 日，標註 `LEGACY_CORE_VENDOR_OHLC_UNRECONCILED`）與連續長歷史子集 `0050-cre-long-2015-2024`（`2015-05-04–2024-12-31`，2,364 日）納入 CRE 開發驗收；排除 `2010–2015-04` 缺口前段、`volume` 主特徵與股息預測特徵，`P2` 維持 `AUDIT_ONLY`。Stage B、R05 與正式 E09 holdout 仍受各自獨立閘門管制。

## R04 Stage B · 2026-12-09（台北）

Owner 確認 R04 Amendment 結案並以 [ADR-033](decisions/ADR-033.md) 核准 R04 Stage B（`SB-1A..SB-4A`）。離線實作完成（`196 passed`，兩次重跑 5 檔逐位元一致，證據層級 `CRE_DEVELOPMENT_ONLY`，新增 Strict PIT `0`）。主評估集 `CRE_LONG_6F`（`H20` 經濟域 `n=1,332`）7 項主比較正式通過數為 `0/7`：線性動能報酬模型（`P-R1..P-R4`）MSE skill 皆為負值；多尺度風險 NNLS `VMX` vs `VM20`（`P-V3`）點估 QLIKE 改善 `+0.023686`、`5/6` 折正、最小 LOFO `+0.015101`，惟 60 日區塊重抽 Bonferroni 99.286% 下界為 `−0.007359`（未大於 0），同樣不予升級。維持 Model-v0、受保護主線與正式 E09 holdout 空白；停於 R04 結案／R05 啟動審查關卡。詳見 [r04-stage-b-handoff.md](research/r04-stage-b-handoff.md)。

## R04 結案與 R05 實驗設計審查 · 2026-12-09（台北）

Owner 核准正式結案 R04，並以 [ADR-034](decisions/ADR-034.md) 授權交付 R05（下行與風險目標）實驗設計草案與獨立提案審查。已完成 [r05-design-proposal.md](research/r05-design-proposal.md)（`v1.1-draft`）並通過唯讀對抗式提案審查（[r05-design-review.md](research/r05-design-review.md)，已修訂 3 項 Critical 與 2 項 Moderate 缺口）。鎖定雙軌 6 項確認家族（`R5-D1..D3` H5 `T3-X-ER` 二元 Brier Skill、`R5-S1..S3` H20 `economic_open_semivar` QLIKE 改善，`B=5,000` 區塊重抽）。尚未撰寫 R05 實作程式或執行訓練，停於 R05 實作核准關卡。

## R05 下行與風險目標實作與驗證 · 2026-12-09（台北）

Owner 以 [ADR-035](decisions/ADR-035.md) 核准依 `v1.1-draft` 執行 R05 實作與驗證（`scripts/r05_downside.py`、`tests/test_r05_downside.py`，`200 passed`，兩次重跑 5 檔逐位元一致，`evidence_tier=CRE_DEVELOPMENT_ONLY`，新增 Strict PIT `0`）。主確認家族 `CRE_LONG_6F` 經濟域（D1 H5 `T3-X-ER` `n=1,428`、D2 H20 `economic_open_semivar` `n=1,338`）正式通過數為 `0/6`：D1 三項羅吉斯模型 Brier Skill 為負（`−0.0058` 至 `−0.0274`，ROC-AUC `0.533–0.556`）；D2 原始持續性 `SB_RVN20` 遜於均值 `SB0`（`−0.3485`），多尺度 `SM_MULTI` vs `SM_RVN20`（`+0.0290`、`5/6` 折正）與 vs `SB0`（`+0.0700`、`5/6` 折正）均因 Bonferroni 99.167% 下界微幅跨零未過。保留 `Model-v0`、原准入矩陣與正式 E09 holdout 空白。詳見 [r05-handoff.md](research/r05-handoff.md)。

## R05 結案與 R06（增量資訊研究）Stage A 稽核與設計審查 · 2026-12-09（台北）

Owner 核准正式結案 R05，並以 [ADR-036](decisions/ADR-036.md)（`R06-1A..R06-3A`）授權 R06 Stage A（Free-First 增量資訊來源稽核）與實驗設計審查。實測清查本地已封存 `TAIEX` 日收盤（2015–2017 `FMTQIK` 接縫 2018–2024 `calendar.json` `TAIEX`，共 `2,364/2,364` 日缺漏 `0`、接縫差距 `0.0`，全數納入既有 `SHA256SUMS`）為唯一零外部下載且符合 Free-first／DC1 之主候選；排除含 19 日零值與盤後零股混雜之本地大盤成交量／金額、TWSE `STOCK_DAY` `0050` `volume`、缺 2015–2017 之 `00632R` 及禁止 ML 開發訓練且發布迫近 DC1 之 FRED（`VIXCLS`、`T10Y2Y`），將 TWSE `BFI82U`／`T86` 延後為可選擴充軌道 `R06-B`。已完成 [r06-design-proposal.md](research/r06-design-proposal.md)（`v1.1-draft`）並通過唯讀對抗式提案審查（[r06-design-review.md](research/r06-design-review.md)，已修訂 2 項 Critical 與 2 項 Moderate 缺口）：將 `PRIMARY_CONFIRMATORY` 緊縮為 4 項純增量邊際比較（`R6-V1`、`R6-S1`、`R6-R1`、`R6-R2`，`FAMILY_SIZE=4`、Bonferroni `98.75%`），並鎖定 `verify_taiex_panel()` 及軌道 X3 擴張 5 區塊／4 內折淨化 Ridge CV。

## R06 核心實作與本地 TAIEX 驗證 · 2026-12-10（台北）

Owner 以 [ADR-037](decisions/ADR-037.md) 核准依 `v1.1-draft` 執行零外部下載 R06 Core 實作與驗證（`scripts/r06_incremental.py`、`tests/test_r06_incremental.py`，乾淨暫存 clone 通過 Ruff、`206 passed in 3.01s`、`M1A–E10` 及 R06／R05／Stage B／CRE／Stage A 共 30 檔重跑逐位元一致，獨立無匯入稽核 `PASS` 0 bugs，`evidence_tier=CRE_DEVELOPMENT_ONLY`，新增 Strict PIT `0`）。主確認家族 `CRE_LONG_6F` 經濟域（4 項純增量比較）正式通過數為 **`0/4`**（對照層亦 `0/12`）：`R6-V1`（`+0.006460`、4/6 折正）、`R6-S1`（`+0.038702`、4/6 折正、Bonferroni 98.75% 下界 `−0.017466`）、`R6-R1`/`R6-R2`（`−0.000524`/`−0.004512`）。除息窗敏感度實證揭露 `R6-V1`/`R6-S1` 表面 QLIKE 改善高度集中於含 20 日內 `0050` 除息窗（`n=240`），非除息一般交易日僅為 `−0.0116`／`+0.0092`。保留 `Model-v0`、原准入矩陣與正式 E09 holdout 空白；停於 R06 結案／`R06-B` 裁定關卡。詳見 [r06-handoff.md](research/r06-handoff.md)。

## R06 Core 結案與 R07（選項 A）實驗設計審查 · 2026-12-11（台北）

Owner 核准正式結案 R06 Core（`r06b_authorized = False`），並以 [ADR-038](decisions/ADR-038.md) 授權啟動選項 A（R07：零外部下載內生模型重設與 `0050` `BULL / FLAT / BEAR` 三態基準）之實驗設計提案與獨立審查。已完成 [r07-design-proposal.md](research/r07-design-proposal.md)（`v1.1-draft`）並通過唯讀對抗式提案審查（[r07-design-review.md](research/r07-design-review.md)，已修訂 4 項 Critical、3 項 Moderate 與 3 項 Minor 缺口）。

## R07A 內生模型重設與 H20 三態基準實作與驗證 · 2026-12-11（台北）

Owner 以 [ADR-039](decisions/ADR-039.md) 核准全數推薦方案（`R7-Q1A..R7-Q4A`）並依 `v1.1-draft` 執行 R07A 離線實作與驗證（`scripts/r07_endogenous.py`、`tests/test_r07_endogenous.py`，Ruff 全過、`216 passed in 3.00s`、`UV_OFFLINE=1 ./scripts/check_e10` `M1A–E10` 全過，兩次獨立重跑 6 檔逐位元一致並封存於 `.output/r07-freeze/`，獨立無匯入稽核覆核 **`PASS`**，`evidence_tier=CRE_DEVELOPMENT_ONLY`，新增 Strict PIT `0`）。主確認家族 `CRE_LONG_6F` 經濟域正式通過數為 **`0/4`**（對照層亦 `0/12`；R04–R07A 累計 `0/21`）：純內生 5 構念 Softmax 在 1,332 個驗證日中預測 `BEAR = 0` 次且衰減先驗產生跨年反鞭（`−0.0193`）；多尺度 20 日波動持續性（`VMX` `+0.1179`、`QLIKE_HAR_CC` `+0.1100`，`6/6` 折勝 `VB0`）仍是唯一強實證內生訊號。詳見 [r07-handoff.md](research/r07-handoff.md)。

## R07A 結案與 R06-B（正交台股外部因子）Stage A 稽核與設計審查 · 2026-12-11（台北）

Owner 裁定 **`R07-CLOSE-A`**，以 [ADR-040](decisions/ADR-040.md) 正式結案 R07A（`r07b_authorized = False`）並授權啟動選項 B（`R06-B` 正交台股外部因子）之 Stage A 稽核與實驗設計審查。已完成 [r06b-stage-a-audit.md](research/r06b-stage-a-audit.md)（`v1.1`）與 [r06b-design-proposal.md](research/r06b-design-proposal.md)（`v1.1-draft`），並通過唯讀對抗式審查（[r06b-design-review.md](research/r06b-design-review.md)，全數修訂 **6 Critical、5 Moderate、4 Minor** 缺口）。

## R06-B 正交台股外部因子封存、離線驗證與硬停損判定 · 2026-12-11（台北）

Owner 核准全數推薦方案（`R6B-Q1A..R6B-Q4A`）與封存路徑 `../owner/research-archives/r06b-v1.0/`，記錄於 [ADR-041](decisions/ADR-041.md)。兩階段隔離執行全部完成：
- **階段一（外部資料取得與跨源封存 `scripts/r06b_fetch.py`）**：於 `../owner/research-archives/r06b-v1.0/` 封存 `77` 筆檔案（`192.1 MiB`）並簽署 `SHA256SUMS`。`2,364/2,364` 日完整對齊；`34` 日直連 TWSE `BFI82U`（含 `24` 日非零 `Foreign_Dealer_Self`）對帳 **`max_abs_diff = 0 TWD`**；`116/116` 月合約到期日吻合；`242/242` 日 2024 官方 `pcRatio` Put/Call OI 誤差 **`0` 口**；`2,364/2,364` 日合成遠期價平 Black-76 IV 全數收斂（`[7.66%, 67.90%]`，0 筆結算價退回）。
- **階段二（100% 離線驗證 `scripts/r06b_external.py`、`tests/test_r06b_external.py`）**：Ruff 全過、`222 passed in 2.94s`、`UV_OFFLINE=1 ./scripts/check_e10`（`M1A–E10`）全過，兩次獨立離線重跑 6 檔逐位元一致並封存於 `.output/r06b-freeze/`，與 R07A 凍結基準（`13,314`/`8,876` 筆重疊預測）最大誤差 `0.000e+00`，獨立唯讀無匯入稽核判定 **`PASS`（`0 Critical / 0 Moderate / 4 Minor`）**。
- **核心實證與硬停損判定（`evidence_tier=CRE_DEVELOPMENT_ONLY`、新增 Strict PIT `0`）**：`CRE_LONG_6F` 經濟域主確認家族 **`0/4`**（對照層 `0/12`；R04–R06B 累計 `0/25`）：
  1. **觸發方向硬停損（`directional_kill_switch_triggered = True`）**：`R6B-R1 = −0.015557`（Bonf 嚴格負值）、`R6B-R2 = −0.005063`，所有軌道 R 模型於 6/6 折退縮 `alpha=1.0` 且預測 **`BEAR = 0 / 1,332`**（實際 `329`），`10/10` 項敏感度消融（含 `DC2` 同日籌碼、`WARMUP_R=60`、月選 OI、`TAIEX` VRP、`VOLBAND`）全數為負。依 `ADR-041` 永久終止單一 `0050` 方向預測搜尋。
  2. **前瞻 `TXO` 隱波具真實經濟訊號惟 2024 台積電偏離致嚴格確認 `0/2`（`volatility_external_search_closed = True`）**：`R6B-V1 = +0.053406`、`R6B-V2 = +0.035323` 雙雙 **`5/6` 折正**（非除息一般日反升至 `+0.0702`/`+0.0406`）；`VMX+IV_SQ` NNLS 於 6/6 折清零歷史 RV 並將折內 `mean_fold_ic` 自 `−0.0892` 推升至 **`+0.1665`（`6/6` 折全正）**、`tertile_risk_ratio = 2.53×`；`DIAG-V-QLIKE-IV-VS-VMX = +0.0455`（95% CI `>0`、min LOFO `+0.0118 > 0`，僅 Bonf 下界差 `0.0029`）。因 Fold 6（2024）台積電佔 `0050` 超 55% 使 `TXO` 偏低（`cal_ratio 1.903`），嚴守事前紀律不升級 `Model-v0`。
- **目前關卡**：保留 `Model-v0`、原准入矩陣與正式 `E09` holdout 鎖定空白；詳見 [r06b-handoff.md](research/r06b-handoff.md)。

## R06-B 正式結案與 R07B（波動目標曝險管理）實驗設計審查 · 2026-12-11（台北）

Owner 裁定 **`R06B-CLOSE-A`**，以 [ADR-042](decisions/ADR-042.md) 正式結案 R06-B（雙硬停損生效，永久終止單一 `0050` 方向預測搜尋），並授權啟動 **`R07B`（務實波動目標曝險管理經濟驗證，零新增外部下載）** 之實驗設計與獨立對抗式審查。已完成 [r07b-design-proposal.md](research/r07b-design-proposal.md)（`v1.1-draft`）並通過獨立唯讀審查（[r07b-design-review.md](research/r07b-design-review.md)，全數修訂 **5 Critical、6 Moderate、4 Minor** 缺口）：(1) 依 `historical-market-rule-registry.csv` 翻轉推薦 **`5,000,000 TWD` × `1,000` 股台灣原生整張**為主口徑（`2019–2024` `09:00` 集合競價 100% 歷史合規），附 `1M` 風格化整股開盤代理與 `100k` `M4B` 延續對照；(2) 鎖定錨點索引折別因果不變量（`train_cutoff(k) <= DC1(t)`）、可動用現金感知 `10%` 遲滯帶、對稱股息再投資與無飢餓 FIFO `extra_delay` 管線；(3) 升級統計檢定為**非分層全序列環狀區塊重抽（`n=1,458`、`block=60`、`B=5,000`）＋ 精確 Ledoit–Wolf (2008) 學生化檢定**，並以活躍年穩健＋`min_lofo > 0`＋無災難年解決平穩年零交易平手與 2022 負 Sharpe 悖論；(4) 鎖定 6 項聯立門檻與硬停損條款（`0/4` 或 `0/2` 即依選項 C 結案）。- **目前關卡**：停於 **R07B 實作核准關卡**（已完成並於 ADR-043 核准）。

## R07B 務實波動目標曝險管理經濟驗證與硬停損判定 · 2026-12-11（台北）

Owner 核准 **`全採推薦方案`**（`R7B-Q1A..R7B-Q4A`），記錄於 [ADR-043](decisions/ADR-043.md)。已完成 100% 離線實作（零新增外部下載）：`scripts/r07b_voltarget.py`、`tests/test_r07b_voltarget.py`（12 項專項單元測試），重疊 `6,660` 筆預測與 R06-B 凍結基準最大誤差 `4.9996e-13 <= 1e-12`，通過 Ruff（`73 files already formatted`）、`235 passed in 2.85s`、`UV_OFFLINE=1 ./scripts/check_e10`（`M1A–E10` 全過），雙次獨立離線重播 7 檔逐位元一致並封存於 `.output/r07b-freeze/R07B-REPLAY-SHA256SUMS`（零 `/Users/` 絕對路徑），獨立唯讀無匯入稽核判定 **`PASS`（`0 Critical / 0 Moderate / 4 Minor`）**。
- **核心實證與硬停損判定（`evidence_tier=CRE_DEVELOPMENT_ONLY`、新增 Strict PIT `0`）**：於 `TW_BOARDLOT_5M`（`5,000,000 TWD × 1,000` 股原生整張、保守台灣法定 `0.1425%` 手續費 ＋ `10 bps` 滑價 ＋ `0.1%` 賣稅、連續 6 年 `1,458` 交易日）主確認通過 **`0 / 4`**（`free_endogenous_pass = False`、`txo_only_pass = False` → **`r07b_economic_kill_switch_triggered = True`**；專案 R04–R07B 累計 **`0 / 29`**）：
  - `R7B-V1`（`VT_VMX`）：`ΔSharpe −0.0281`（`p_lw 0.591`、`MaxDD 32.64%` 遜靜態 `31.59%`、`double −0.0667`）；`R7B-V2`（`VT_QLIKE_CC`）：`ΔSharpe −0.0042`（`p_lw 0.936`、`MaxDD 32.72%` 遜靜態 `32.05%`）；`R7B-V3`（`VT_QLIKE_CC_IV`）：`ΔSharpe −0.0120`（`p_lw 0.883`、`double −0.0474`）；`R7B-V4`（`VT_VMX_IV`）：`ΔSharpe +0.0196`（`p_lw 0.811`、`MaxDD 32.93%` 遜靜態 `31.51%`、`double −0.0121` 翻負）。
  - 經濟機制：前瞻 `TXO` 雖於 2020 COVID 急跌將回撤壓低 `-8.0 pp`（`19.98%` vs `28.00%`），但 2022 升息緩跌熊市無波動尖峰致所有策略 6 年 `MaxDD` 均輸給同曝險靜態基準，且 45 組敏感度高原無一達 `+0.05`；`B1_NO_REINV`（91% 自然曝險、`11,962 TWD` 總成本）在 CAGR（`19.93%`）、Sharpe（`1.1065`）與 MaxDD（`30.88%`）雙雙勝出；既有 `Model-v0` 於台灣法定費率下因 230 次高週轉 6 年虧損 `−4.47%`（`ΔSharpe −1.1447`，`313.5 萬` 總摩擦）。
- **目前關卡**：維持 `Model-v0` 不升級、原准入矩陣與正式 `E09` holdout 鎖定空白；詳見 [r07b-handoff.md](research/r07b-handoff.md)。

## R08-OOS · 2024 年底凍結模型之 2025–2026 真實樣本外檢驗 · 2026-12-11（台北）

Owner 核准 **`OOS-A` + `MOD-A` + `WIN-A` + `CAP-A`**（[ADR-044](decisions/ADR-044.md)），授權執行一次性 `2024-12-31 18:00` 完全凍結模型於 `2025–2026` 真實 `0050` 資料之樣本外檢驗（嚴禁事後調參、不開正式 `E09` holdout）。
- **階段一（[scripts/r08_oos_fetch.py](scripts/r08_oos_fetch.py) → `../owner/research-archives/r08-oos-2025-2026/`）**：抓取並跨源封存 TWSE 官方 `STOCK_DAY`（`466` 日，`2025-01-02 .. 2026-12-11`）、`FMTQIK`（`471` 開盤日，差額精準驗證 `2025-06-11..2025-06-17` 5 日 `1 拆 4` 分割停牌與 `2025-06-18` `188.65 → 47.50` 恢復買賣）、`etfDiv` vs FinMind **`4/4` 除權息完全吻合**（含 `2026-01-22: 1.00`、`2026-07-21: 0.60`）及 FinMind 分割前後全一致 OHLC，`57/57 SHA256SUMS OK`。
- **階段二（[scripts/r08_oos_eval.py](scripts/r08_oos_eval.py)、[tests/test_r08_oos.py](tests/test_r08_oos.py)）**：Ruff 全過、`245 passed in 2.95s`、`UV_OFFLINE=1 ./scripts/check_e10` 全過，雙次 `UV_OFFLINE=1` 離線重播 7 檔逐位元一致封存於 `.output/r08-oos-freeze/R08-OOS-REPLAY-SHA256SUMS`（零 `/Users/` 路徑），獨立唯讀無匯入稽核 Checks 2–6 及工作區 Check 1 **`PASS`**（`52,192` 筆帳本、`3,462` 筆成交、全部 168 組指標與 4×4 矩陣 Ledoit–Wolf 檢定重算誤差 `<= 5.2e-7`；外部 `../owner/` 封存由主工作區直接驗證 `57/57 OK`）。
- **實證結論（`2025–2026` 標記為已消耗樣本外診斷，不升級 `Model-v0`）**：
  1. **Track V 波動預測強烈成立**：2026 實現波動跳升至 `36.1%`（凍結目標 `17.93%`），`QLIKE_HAR_CC +1.0744`、`VMX +0.8631`、`QLIKE_HAR_OHLC_EXP +0.9365`（IC `+0.219`）；兩年合併（`n=445`）四組動態模型 95% CI 皆嚴格為正（`OHLC_EXP` IC `+0.456`、`2.42×` 風險比）。
  2. **Track R 三態方向 ＋ `Model-v0` 徹底失效**：`REGIME_SOFTMAX` 於 `2025–2026` 實際 `109` 個 `BEAR` 區間預測 **`BEAR = 0 / 445`**（`2026 MBSS = −0.0214`）；`Model-v0` 2026 單年大虧 **`−15.87%`**（兩年 **`−15.27%`**、摩擦 `144.9 萬`）。
  3. **波動目標動態減倉（2026 單年強，2025 與兩年合併不成立）**：`OOS_2026`（`5M base`，`n=228`）中 `VT_VMX`（`ΔSharpe +0.237`、`p_lw = 0.399`、`MaxDD 20.93%` vs `B1 27.26%`）雖砍低回撤且在 `1M` 口徑一致，但 `OOS_2025` 因急跌 V 轉重傷 **`ΔSharpe −0.310`**（`exp_alpha −9.74%`），導致兩年連續合併 `OOS_2025_2026` 回落至 `VT_VMX ΔSharpe +0.039`（**`p_lw = 0.883`**、`2×` 翻負 **`−0.0091`**、`MaxDD 25.79%` 遜靜態 `B4 23.40%`），且零擬合 `VT_RV20` 表現不遜於模型。詳見 [r08-oos-handoff.md](research/r08-oos-handoff.md)。

## 單一 `0050` 主動擇時研究正式結案（ADR-045） · 2026-12-11（台北）

Owner 核准依建議正式結案（[ADR-045](decisions/ADR-045.md) · `R07B-CLOSE-C` 與 `R08-OOS` 後收尾）並授權建立本地 Git commit（不執行 `git push`）。正式結束單一 `0050` 日頻方向預測與波動目標擇時開發週期（R04–R07B 累計 `0/29`，`2025–2026` OOS 標記已消耗）；僅保留 `QLIKE_HAR_OHLC_EXP`／`VMX` 作為非交易性風險預警儀表。維持 `Model-v0` 不升級、原 `dataset-admission-matrix.csv` 不變、新增 Strict PIT `0`、受保護 `main`（`31b525a`）不動、正式 `E09` holdout 維持鎖定空白未消耗。未來若有需求，另案依 `FR-01` 多檔 ETF 橫斷面面板啟動新研究。

## 正式研究論文初稿（正體中文，ADR-046） · 2026-12-11（台北）

依 Owner `/grill-me` 核准（[ADR-046](decisions/ADR-046.md)），完成正體中文學術實證工作論文第一版初稿（[paper/zh-TW/manuscript.md](paper/zh-TW/manuscript.md)、[paper/zh-TW/references.bib](paper/zh-TW/references.bib)、6 張純標準庫確定性向量 SVG 圖表於 `paper/zh-TW/figures/`、單檔可列印排版 [paper/zh-TW/manuscript.html](paper/zh-TW/manuscript.html) 與 26 頁 A4 成稿 [paper/zh-TW/manuscript.pdf](paper/zh-TW/manuscript.pdf)），並建立 [scripts/build_paper_assets.py](scripts/build_paper_assets.py) 與 [tests/test_paper_assets.py](tests/test_paper_assets.py) 執行引文閉合、HTML 無洩漏與凍結產物數值自動化稽核。既有凍結研究腳本、原准入矩陣、`Model-v0`、受保護 `main` 與正式 `E09` holdout 維持零變動；保留工作區未提交，待 Owner 審閱後決定 Git commit 與英文版本轉譯時機。
