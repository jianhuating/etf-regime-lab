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

## AI-aware Robustness 補充待辦 · 2026-12-06

原 E00–E10 的 ID、意義與里程碑閘門沿用。下列名稱是待辦項目，正式註冊時才編配
新 ID 或掛到既有實驗。英文來源報告的 H1–H8 保留原編號，屬於外部研究假說。

| 待辦與追溯 | 設計及可推翻條件 | 階段 |
| --- | --- | --- |
| Alpha Decay（來源 H1、H3、H8，R13–R14） | 凍結特徵與簡單對照，按時間比較固定窗口的訊號分數、樣本量及成本後增益。報告區間、事件密度及跨期不穩定性。增益持續衰減或不穩定時，標記衰減風險。把市場變化與 AI 採用因果分開。 | M3 探索、M4 驗證 |
| Crowding Stress（來源 H4、H5，R15–R17） | 先比較高波動與普通時段的曝險重疊、周轉、延遲與成本敏感度。只有取得有時間戳與權利的流量、折溢價或深度資料後才加入代理變數。若結果依賴單一代理、壓力定義或極端期間，視為證據不足。成交摩擦與 E08 共用。 | M3–M4 |
| 來源 H2、H6 | 基準曝險與複雜度增益沿用 E06／E09 的消融、同條件比較與驗證。 | M3–M4 |
| 來源 H7 | 只有選用 ML／LLM 模型時才驗證版本擾動與封存重跑。 | 選用模型後 |

M2 只把三種事件作為 E01–E03 的候選評估維度。每種事件各自記錄有效樣本、
精確率、召回率與延遲，不以合併分數取代單項結果。輸入與評估契約仍待 Owner 核准。

## R04-Stage-A-v1.0

按欄位歷史發布、版本與 Q1–Q6 檢核，DC0–DC3 可行性、描述樣本及未凍結開發折。待 Owner Gate。Stage B 未獲准。

## R04-Amendment-v1.0（ADR-032）

核准 CRE／Strict PIT 雙層架構與 DC1（18:00 Asia/Taipei），實作離線 `CRE-1..CRE-7` 機械驗收與負向邊界測試（`scripts/r04_cre.py`、`tests/test_r04_cre.py`），僅產出資格登錄與折次幾何容量，未執行模型訓練、策略回測或 bootstrap。停於 Stage B 啟動前關卡。

## R04-Stage-B-v1.0（ADR-033）

核准執行 H20 經濟／價格報酬 OLS 與風險 NNLS 七項主比較（`CRE_LONG_6F` 與 `LEGACY_CORE_4F`、`H5` 參照、`H60` 延後）。實作 `scripts/r04_stage_b.py` 與 `tests/test_r04_stage_b.py`，離線回歸 `196 passed`、重跑逐位元一致。主集 `0/7` 正式通過（`P-R1..P-R4` 負技能；`P-V1`/`P-V3` 具正向點估與排序訊號但 Bonferroni 99.286% 下界跨零），停於 R04 結案與 R05 審查關卡。

## R05-Downside-Risk-v1.0（ADR-034 / ADR-035）

正式結案 R04 後核准執行 R05 雙軌下行與風險比較（D1 H5 `T3-X-ER` L2 羅吉斯 vs `DB0`；D2 H20 `economic_open_semivar` 精確 NNLS）。實作 `scripts/r05_downside.py` 與 `tests/test_r05_downside.py`，離線回歸 `200 passed`、重跑逐位元一致。主確認家族 `0/6` 正式通過（`any_primary_formal_pass=False`），停於 R05 結案與 R06 審查關卡。

## R06-Incremental-TAIEX-v1.1（ADR-036 / ADR-037 / ADR-038 結案）

正式結案 R05 後核准執行零外部下載本地 `TAIEX` 跨斷面純增量比較（`FAMILY_SIZE = 4`：`R6-V1`、`R6-S1`、`R6-R1`、`R6-R2`）。乾淨暫存 clone 通過 `206 passed`、30 檔重跑一致、獨立稽核 `PASS`。主確認家族 `0/4`（對照層 `0/12`），除息窗敏感度證明表面改善源自未除息 `0050` 與 `TAIEX` 之除息錯位。已於 ADR-038 正式結案，暫不啟動 `R06-B`。

## R07A-Endogenous-Reset-v1.1（ADR-038 / ADR-039 / ADR-040 結案）

核准執行零外部下載內生模型重設與純未來 H20 `0050` `BULL / FLAT / BEAR` 三態基準（`scripts/r07_endogenous.py`、`tests/test_r07_endogenous.py`，`216 passed`、`check_e10` 全過、雙次重跑 6 檔逐位元一致、獨立無匯入稽核覆核 `PASS`）。`CRE_LONG_6F` 經濟域主確認家族（`FAMILY_SIZE = 4`）正式通過數為 **`0/4`**（對照層亦 `0/12`）。詳見 [r07-handoff.md](r07-handoff.md)，已於 `ADR-040` 正式結案（`r07b_authorized = False`）。

## R06B-Orthogonal-Taiwan-Internals-v1.1（ADR-040 / ADR-041 / ADR-042 結案）

核准全數推薦方案（`R6B-Q1A..R6B-Q4A`）完成兩階段隔離驗證：階段一（`scripts/r06b_fetch.py`）封存 `77` 筆外部原檔（`192.1 MiB`）於 `../owner/research-archives/r06b-v1.0/SHA256SUMS`，通過 `34` 日 TWSE `BFI82U`（`0 TWD` 誤差）、`116` 月到期日、`242` 日 2024 `pcRatio`（`0` 口誤差）與 `2,364` 日合成遠期 Black-76 IV 收斂對帳；階段二（`scripts/r06b_external.py`、`tests/test_r06b_external.py`）通過 Ruff、`222 passed`、`check_e10`、雙次重跑逐位元一致（`.output/r06b-freeze/`）、R07A `0.000e+00` 基準等價及獨立無匯入稽核 **`PASS`**。`CRE_LONG_6F` 經濟域主確認 **`0/4`**（對照 `0/12`；R04–R06B 累計 `0/25`）：觸發 **`directional_kill_switch_triggered = True`** 與 **`volatility_external_search_closed = True`**。詳見 [r06b-handoff.md](r06b-handoff.md)，已於 [ADR-042](../decisions/ADR-042.md) 正式結案並永久終止單一 `0050` 方向預測搜尋。

## R07B-VolTarget-Economic-v1.1（ADR-042 / ADR-043 · 已完成觸發硬停損待結案）

核准全數推薦方案（`R7B-Q1A..R7B-Q4A`）完成 100% 離線經濟驗證（`scripts/r07b_voltarget.py`、`tests/test_r07b_voltarget.py`，`6,660` 筆預測等價誤差 `4.9996e-13`，Ruff、`235 passed`、`check_e10`、雙重播 7 檔逐位元一致封存於 `.output/r07b-freeze/`、獨立無匯入稽核 **`PASS`**）。於 `TW_BOARDLOT_5M`（`5M × 1,000` 股原生整張、保守台灣法定 `0.1425%` 佣金 ＋ `10 bps` 滑價 ＋ `0.1%` 賣稅、連續 6 年 `1,458` 日）主確認家族 **`0 / 4`** 通過（累計 R04–R07B **`0 / 29`**），觸發 **`r07b_economic_kill_switch_triggered = True`**（45 組敏感度高原全 `< +0.05`；`B1_NO_REINV` 靜態 91% 曝險全面勝出；`Model-v0` 於法定費率下 6 年虧損 `−4.47%`）。詳見 [r07b-handoff.md](r07b-handoff.md)。

## 10. R08-OOS · 2024 年底凍結模型之 2025–2026 實證樣本外檢驗（ADR-044，2026-12-11）

依 Owner 核准 **`OOS-A` + `MOD-A` + `WIN-A` + `CAP-A`**，自 TWSE（`STOCK_DAY` / `FMTQIK` / `etfDiv`）與 FinMind 抓取、交叉驗證並封存 `2025-01-02 .. 2026-12-11`（`466` 交易日、`57/57 SHA256SUMS OK`，精確處理 2025-06-18 `1 拆 4` 分割與 5 日停牌及 4 筆除權息），對完全凍結於 `2024-12-31 18:00` 之免費內生模型執行一次性 100% 離線樣本外檢驗（`245 passed`、`check_e10` 全過、7 檔雙重播逐位元一致封存於 `.output/r08-oos-freeze/`、獨立無匯入稽核 Checks 2–6 及工作區 Check 1 **`PASS`**）：
- **Track V（`H=20` 波動）**：外樣本強烈成立（2026 `QLIKE_HAR_CC +1.0744`、`VMX +0.8631`、`OHLC_EXP +0.9365`；2 年合併 `n=445` 四模型 95% CI 全正，`OHLC_EXP` IC `+0.456`、`2.42×`）。
- **Track R（三態方向）與 `Model-v0`**：`REGIME_SOFTMAX` 於 `2025–2026` 實際 `109` 個 `BEAR` 區間預測 **`BEAR = 0 / 445`**（`2026 MBSS −0.0214`）；`Model-v0` 2026 大虧 `−15.87%`（兩年 `−15.27%`、摩擦 `144.9 萬`）。
- **經濟波動目標（`5M`/`1M` × `base`/`double`/`extra_delay`）**：`OOS_2026`（`5M base`, `228d`）`VT_VMX`（`ΔSharpe +0.237`, `p_lw = 0.399`, `MaxDD 20.93%` vs `B1 27.26%`）雖砍低回撤，但 `OOS_2025` 因急跌 V 轉大敗 `−0.310`；兩年合併 `OOS_2025_2026` 回落至 `VT_VMX ΔSharpe +0.039`（`p_lw = 0.883`、`2×` 翻負 `−0.0091`、`MaxDD 25.79%` 遜靜態 `23.40%`），且無參數 `VT_RV20` 不遜於模型。`2025–2026` 標記為已消耗樣本外診斷，不重訓調參、不升級 `Model-v0`、不開正式 `E09` holdout。詳見 [r08-oos-handoff.md](r08-oos-handoff.md)。

- **最終結案（`ADR-045`）**：Owner 已核准依建議正式結案（[ADR-045.md](../decisions/ADR-045.md)）並授權本地 Git commit；單一 `0050` 主動擇時研究正式收尾，正式 `E09` holdout 完整保留未消耗。
