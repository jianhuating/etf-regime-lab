# R06-B 正交台股外部因子（TWSE BFI82U・TAIFEX TX/TXO）實驗設計草案（v1.1-draft · 獨立審查修訂版）

- **日期**：2026-12-11（台北）
- **版本歷程**：`v1.0-draft` → 經唯讀對抗式審查（[r06b-design-review.md](r06b-design-review.md)）指出 **6 Critical、5 Moderate、4 Minor** 缺口 → 全數修訂為本版 **`v1.1-draft`**（**`READY_FOR_OWNER_ACQUISITION_AND_IMPLEMENTATION_GATE`**；目前尚未抓取外部資料、未撰寫 `scripts/r06b_*.py`）
- **前置依據**：[ADR-040](../decisions/ADR-040.md) · [ADR-032](../decisions/ADR-032.md) · [r06b-stage-a-audit.md](r06b-stage-a-audit.md) · [r07-handoff.md](r07-handoff.md) · [r07-design-proposal.md](r07-design-proposal.md)
- **證據層級與不變項**：`evidence_tier = CRE_DEVELOPMENT_ONLY` · `strict_pit_certified = False` · `new_strict_pit_observations = 0`；原 `config/r04a/dataset-admission-matrix.csv`（SHA-256 `9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066`）、凍結之 `scripts/r04_*.py`／`r05_downside.py`／`r06_incremental.py`／`r07_endogenous.py`、`Model-v0`（`m4b-baseline`）、`P2 = AUDIT_ONLY`、受保護主線 `31b525a` 與正式 `E09` holdout 均維持零變動。

---

## 1. 研究動機與封口硬停損承諾

R04–R07A（共 `0/21` 主確認通過）已窮盡純內生 `0050` OHLC 與共線大盤 `TAIEX` 收盤：(1) 純內生價格無法預測未來 20 日 `BULL / FLAT / BEAR` 方向（R07A 5 構念 Softmax 預測 `BEAR = 0/1,332`，且衰減類別先驗反造成跨年反鞭 `−0.0193`）；(2) 多尺度 20 日收盤波動持續性（`VMX` `+0.1179`、`QLIKE_HAR_CC` `+0.1100`，`6/6` 折全勝 `VB0`）是唯一強實證內生訊號，而 2022–2024 隔夜跳空風險已成 `0050` 總波動要角。

**R06-B 核心假說**：引入兩類與 `0050` 過去收盤真正正交且符合免費研究原則之台股內部資訊——**(1) TWSE `BFI82U` 現貨法人籌碼不平衡** 與 **(2) TAIFEX `TX`/`TXO` 一般日盤（`13:45`）前瞻選擇權隱含波動率及避險偏態**——能否：(a) 於軌道 V 實質超越最強內生波動引擎 `VMX` 與 `QLIKE_HAR_CC`；(b) 於軌道 R 零過去重疊之 `T_REGIME_H20`（`±2%`）首度超越擴張歷史頻率 `RB_FREQ` 並具實質 `BEAR` 辨識力？

> **硬停損條款（Kill-Switch，零漏洞預先封口，`M4` 修訂）**：
> 1. **方向訊號終止條件**：`directional_kill_switch_triggered` **唯一綁定**主確認集（`CRE_LONG_6F` × `economic` × 主區塊 `60` × Owner 預鎖之 `R6B-Q2` 主時鐘）上 `R6B-R1` 與 `R6B-R2` 之正式通過結果（`not (R6B-R1.formal_pass or R6B-R2.formal_pass)`）。**嚴禁**事後改採敏感度時鐘、`REGIME_ORTHO_ALL`、`VOLBAND`、`PRICE_CONTROL` 或 `LEGACY_CORE_4F` 翻案。一旦觸發，即**正式永久結束單一 `0050` 方向預測訊號搜尋**，不得再擴張融資融券、新聞情緒或複雜 ML，後續僅得選擇選項 C（結案／多 ETF 面板 `FR-01`）或 `R07B`（純波動管理）。
> 2. **波動外部訊號終止條件**：`volatility_external_search_closed` 綁定 `not (R6B-V2.formal_pass or (R6B-V1.formal_pass and diag_qlike_iv_vs_vmx_gain > 0))`——即若前瞻 `TXO` 隱含波動未能實質擊敗免費內生 `VMX`，亦終止為波動引擎引入外部資料。

---

## 2. 決策時鐘（`C3` 修訂）與執行前完整性閘門（`C5` 修訂）

### 2.1 決策時鐘與因果邊界（`R6B-Q2`：推薦堅守 `DC1 18:00 + BFI82U t-1`）

- **TAIFEX `TX`/`TXO` 一般日盤（`08:45–13:45`）**：約 `14:00–15:00` 揭示，**100% 嚴格 `<= DC1 (18:00)`**（軌道 V 與軌道 R 衍生品模型 `REGIME_DERIV` 皆完全使用當日 `t` 資料）。
- **TWSE `BFI82U`**：官方 `14:50` 初報不含綜合帳戶與鉅額交易、`19:40` 終報更新，且外資綜合交易帳戶（`995555`）與券商錯帳／更正帳號法定申報期限延伸至 **`T+1 18:00`**。歷史檔案僅存修訂後版本。
- **推薦主規格（`R6B-Q2A`，推薦）**：**全研究堅守 `ADR-032` `DC1（台北 18:00）` 不變**，對 `BFI82U` 特徵嚴格施以 **1 交易日延遲（索引 `i - 1`）**——此時 `t-1` 日 `19:40` 終報與次日（即 `t` 日）`18:00` 法定更正期限皆已落於 `DC1(t)` 以前，達成 100% 零 `ADR-032` 例外、與 R04–R07A 100% 同鐘可比，且對 `H20` 預測視窗下的 5／20 日累積籌碼比率僅損失 1 日新鮮度。強制將「`DC2 (22:00)` 同日 `BFI82U`」列為非確認敏感度診斷。
- **備選規格（`R6B-Q2B`）**：僅在 Owner 明確核准 **軌道 R 專屬 `ADR-032` D1-A 時鐘例外**時，於軌道 R `REGIME_FLOW` 採 `DC2 (22:00)` 同日 `BFI82U`（**軌道 V 仍鎖定 `DC1 18:00`**，並呼叫 `check_cre6_clock_and_execution_proxy("DC2", ...)` 且將外／內折 `cutoff_hm` 參數化為 `"22:00"`；已確認 18 件股息皆 `<= 17:58` 故 `n = 1,332` 成熟遮罩與 `DC1` 相同）。同時強制揭露：(a) `T+1 18:00` 綜合帳戶／錯帳修訂殘餘風險；(b) 雖 `22:00` 落於 TAIFEX 夜盤時段（`15:00–05:00`），但所有特徵嚴格排除任何夜盤資料（`m3`）；(c) 與 R07A `REGIME_SOFTMAX_EXP` 之對照標註為跨時鐘比較；(d) 強制輸出 `DC1 + t-1` 敏感度診斷。

### 2.2 執行前完整性閘門 `verify_r06b_panels()`（Fail-Closed，`C5` 全面強化）

離線階段執行任何模型前必須 100% 通過下列機械檢查（任一失敗立即 `raise RuntimeError / ValueError`）：
1. **雜湊與 CRE 資格**：執行 `verify_sha256sums` 於 `CORE_DIR`、`PRIOR_R03A`、`PRIOR_R04A` 與 R06-B 私有封存目錄；執行 `verify_frozen_admission_matrix()` 與 `evaluate_subset()`（`CRE-1..CRE-7`）。
2. **嚴格日曆對齊（零缺漏、零前向填補）**：`set(bfi82u_dates) == set(tx_dates) == set(txo_dates) == set(cre_dates)`（共 `2,364` 日）。
3. **`BFI82U` 資料完整性與非零 `Foreign_Dealer_Self` 官方對帳**：
   - 無重複 `(date, name)` 鍵；所有 `buy >= 0`、`sell >= 0`；每日 `Foreign_Investor` 之 `buy + sell >= 1e9`（TWD 量綱檢查）；每日 `Foreign_Investor` 與 `Investment_Trust` 皆滿足 `buy + sell > 0`（防止缺值零填在 `+1.0` 分母下靜默變 `OFI = 0.0`）。
   - `2014-12-01` 後已拆分之 `Dealer_self` 與 `Dealer_Hedging` 完整存在；`2017-12-18` 後之 `Foreign_Dealer_Self` 嚴格不計入總合，並記錄其佔 `Foreign_Investor` 金額比率。
   - 封存 **`>= 24` 日直連 TWSE `/rwd/zh/fund/BFI82U` 官方抽樣檔**（含每年至少 2 日，**且強制包含至少 6 日 2018–2024 間 `Foreign_Dealer_Self (buy + sell) > 0` 之交易日**），驗證 `Foreign_Investor`、`Investment_Trust`、`Dealer_self`、`Dealer_Hedging` 及 `合計`（不含 `Foreign_Dealer_Self`）之買進／賣出／差額與 FinMind 誤差皆 `<= 1 TWD`。
4. **TAIFEX `TX`／`TXO` 一般日盤清洗與跨來源交叉對帳**：
   - 依 **`cp950`** 解碼（僅單元測試允許 UTF-8）、所有文字欄去空白、嚴格篩選 `契約 == "TX"` 或 `"TXO"`、依中文標頭名稱對應欄位（相容 `2017-05-15` 夜盤增欄、`2022-03-04` 漲跌欄、`2025` 到期日欄）、無重複 `(date, contract, strike, call_put)` 鍵。
   - `>= 2017-05-15` 之每筆資料必須存在 `交易時段` 欄位且過濾後 `"盤後"` 列數嚴格為 `0`；計算 `TXO` 未平倉量時排除含 `"/"` 之價差單；`TX` 與 `TXO` 結算價退回 `close` 之總日數上限 `<= 5` 日（實際日數與日期記錄於 `r06b-summary.json`）。
   - **全部 116 個月約（`201505..202412`）到期日驗證**：事前公布假日順延表（明含 `2023-01-18 → 2023-01-30`）必須與 TAIFEX CSV 內各月約實際最後存在交易日 100% 吻合。
   - **2024 官方 `pcRatio` 跨源對帳**：抽樣 2024 年 12 個交易日（每月 1 日）對帳重構之 `TXO` 總 Put OI 與 Call OI 與 TAIFEX 官網免費 `pcRatio` 報表，誤差須嚴格為 **`0` 口**。
   - **`TX` vs 本地 `TAIEX` 與 Black-76 合理性**：逐日檢查 `|F_syn / F_TX - 1|` 與 `|F_TX / TAIEX - 1|`（特別紀錄 `2018-02-06`、`2020-03-19`、`2024-08-05` 極端日偏離於 `r06b-summary.json`）；全體 `2,364` 日 `TXO_ATM_IV` 落於 `[0.04, 2.50]`、無 `NaN/Inf`、全體 `TXO` 總 Put/Call OI 皆 `> 0`。

---

## 3. 五項無量綱正交外部構念（`C1`、`C2`、`C4` 全面修訂）

暖身嚴格分軌對齊既有凍結基準（`M1` 修訂）：**軌道 V `WARMUP_V = 60`**（對齊 R04／R07A `VMX`/`QLIKE_HAR_CC`）；**軌道 R `WARMUP_R = 120`**（與凍結 R07A `RB_FREQ` 及 `REGIME_SOFTMAX_EXP` 訓練遮罩完全一致，誤差 `<= 1e-12`）。

### 3.1 現貨法人籌碼不平衡（TWSE `BFI82U`，3 構念，`C4` 淨化）

令資料索引為 $j = i - 1$（推薦 `DC1 + t-1`）或 $j = i$（備選 `DC2`）；以各法人自身台幣買賣總額正規化（無量綱 $\in [-1, +1]$，免疫 2015→2024 市值三倍通膨，零 `volume` 依賴，零除息影響）：

1. **外資短期 5 日不平衡（`FOREIGN_OFI_5`）**：
   $$\text{FOREIGN\_OFI}_5(i) = \frac{\sum_{k=0}^{4}\left(B^{(\text{for})}_{j-k} - S^{(\text{for})}_{j-k}\right)}{\sum_{k=0}^{4}\left(B^{(\text{for})}_{j-k} + S^{(\text{for})}_{j-k}\right)}$$
2. **外資中期 20 日不平衡（`FOREIGN_OFI_20`）**：
   $$\text{FOREIGN\_OFI}_{20}(i) = \frac{\sum_{k=0}^{19}\left(B^{(\text{for})}_{j-k} - S^{(\text{for})}_{j-k}\right)}{\sum_{k=0}^{19}\left(B^{(\text{for})}_{j-k} + S^{(\text{for})}_{j-k}\right)}$$
3. **純投信中期 20 日不平衡（`TRUST_OFI_20`，`C4` 修訂取代 `DOMESTIC_OFI_20`）**：
   $$\text{TRUST\_OFI}_{20}(i) = \frac{\sum_{k=0}^{19}\left(B^{(\text{trust})}_{j-k} - S^{(\text{trust})}_{j-k}\right)}{\sum_{k=0}^{19}\left(B^{(\text{trust})}_{j-k} + S^{(\text{trust})}_{j-k}\right)}$$
   *(註：不再混併反方向造市對沖之 `Dealer_Hedging`；因 `verify_r06b_panels()` 已保證每日 $B+S > 0$，分母嚴格為正無須 `+1.0` 遮蔽缺值。`DEALER_SELF_OFI_20`、`DEALER_HEDGE_OFI_20` 與舊合併項列補充診斷。)*

### 3.2 選擇權前瞻波動與避險偏態（TAIFEX `TX`＋`TXO` 一般日盤 `13:45`，2 構念，`C1`、`C2` 修訂）

1. **近月 `TXO` 合成遠期價平 Black-76 隱含波動率（`TXO_ATM_IV`）與同標的方差風險溢酬（`IV_RV_LOG_SPREAD`）**：
   - 僅取一般日盤 6 碼月契約（`^\d{6}$`，排除週選與 `/` 價差單）；依**事前公布假日順延表**計算各月約實際到期日（如 `202301 → 2023-01-30`），取距交易日日曆天數 `DTE >= 7` 之最近月約，設 $T = \text{DTE} / 365.0$（春節前單交易日如 `2018-02-12`/`2021-02-05` 保留 `DTE >= 7` 以反映長假跳空定價並於報告註記，`m1`）。
   - **合成遠期價 $F_{\text{syn}}$（`C2` 修訂，對齊 CBOE VIX／TAIFEX TVIX 且免疫 `2024-08-05` 期貨跌停鎖死）**：於同月約同時具正買賣權結算價 $C(K), P(K) > 0$ 之履約價集合中，取最小價差履約價 $K^* = \arg\min_K |C(K) - P(K)|$（平手取較低履約價），令
     $$F_{\text{syn}}(i) = K^* + C(K^*) - P(K^*)$$
     （檢核 $F_{\text{syn}}(i) > 0$ 且與當日 `TX` 結算價交叉紀錄偏離）。
   - 取 $K_{\text{put}} = \max\{K \le F_{\text{syn}} : P(K) > 0\}$ 與 $K_{\text{call}} = \min\{K \ge F_{\text{syn}} : C(K) > 0\}$（兩者內含價值皆為 `0`，當 $K_{\text{put}} = K_{\text{call}} = F_{\text{syn}}$ 時正好平均正價平買賣權；強制 fail-closed 檢查 $|K - F_{\text{syn}}| / F_{\text{syn}} \le 0.03$）。
   - 以 $r = 0$ 之 Black-76 遠期公式（台灣短率 `0.5%–1.5%` 在 $T \approx 0.08$ 下對 IV 僅造成 `~0.02` 波動點誤差，零利率資料依賴，`m1`）執行 60 步決定性二分法（$\sigma \in [10^{-4}, 5.0]$），**強制先驗檢查 `B76(1e-4) <= price <= B76(5.0)`**（否則 fail-closed 報錯），令 $\text{TXO\_ATM\_IV}(i) = \frac{1}{2}(\sigma_{\text{put}} + \sigma_{\text{call}})$：
     - **軌道 V（`QLIKE-GLM`）**：$\text{LOG\_TXO\_ATM\_IV}(i) = \ln(\text{TXO\_ATM\_IV}(i))$
     - **軌道 V（`NNLS` `VMX+IV_SQ`）**：$\text{TXO\_ATM\_IV\_DAILY\_VAR}(i) = \text{TXO\_ATM\_IV}(i)^2 / 252.0$
     - **軌道 R（同標的零除息方差風險溢酬 `IV_RV_LOG_SPREAD`，`C1` 修訂）**：先以**同月 `TX` 合約日報酬** $r^{(\text{TX})}_s = F^{(\text{TX})}_{s, m(s)} / F^{(\text{TX})}_{s-1, m(s)} - 1$（$m(s)$ 為當日選取之近月合約，絕不跨約相除！）計算 20 日實現變異數 $\text{TX\_RV}_{20}(i) = \frac{1}{20}\sum_{k=0}^{19} (r^{(\text{TX})}_{i-k})^2$，定義：
       $$\text{IV\_RV\_LOG\_SPREAD}(i) = \ln(\text{TXO\_ATM\_IV}(i)) - \frac{1}{2}\ln\left(252 \cdot \text{TX\_RV}_{20}(i) + 10^{-12}\right)$$
       *(100% 同標的 `TX`/`TXO`、0 除息跳空、0 台積電權重跨資產漂移；另以本地已封存 `TAIEX MKT_RV20` 列敏感度對照。)*
2. **全市場 `TXO` 5 日平滑 Put/Call 未平倉量對數比（`LOG_TXO_PC_OI_5`）**：
   每日彙總一般日盤全部有效 `TXO` 契約（排除含 `"/"` 價差單）之總 Put OI 與 Call OI：
   $$\text{LOG\_TXO\_PC\_OI}_5(i) = \frac{1}{5}\sum_{k=0}^{4}\ln\left(\frac{\sum \text{OI}^{(\text{Put})}_{i-k}}{\sum \text{OI}^{(\text{Call})}_{i-k}}\right)$$
   *(另依 `M3` 於補充診斷報導 2015–2024 逐年週選 OI 佔比，並跑純月選 `YYYYMM` `LOG_TXO_PC_OI_5` 消融檢核結構漂移。)*

---

## 4. 完全正交主確認家族（`FAMILY_SIZE = 4`）、鎖定常數與離線交付規格

### 4.1 固定模型與求解器常數（`m2` 鎖定，零事後調參）

全數沿用通過 R07A 獨立無匯入稽核 `PASS` 之精確求解規格（常數鎖定：`PRED_FLOOR = 1e-8`、`TARGET_FLOOR = 1e-12`、`LOG_FLOOR = 1e-12`、`PROB_CLIP = 1e-6`、`ETA_MAX_ABS = 500.0`、`NNLS_FEATURE_SCALE = 1e4`、`QLIKE_ALPHAS = (4.0, 1.0, 0.25, 0.05)`、`QLIKE_FALLBACK_ALPHA = 0.25`、`SOFTMAX_ALPHAS = (1.0, 0.25, 0.05, 0.01)`、`SOFTMAX_FALLBACK_ALPHA = 0.25`、`NEWTON_MAX_ITER = 100`、`NEWTON_TOL = 1e-10`、`CLASSES = ("FLAT", "BEAR", "BULL")`、`m3b_model.classify` 平手優先序 `FLAT > BEAR > BULL`、`precision = None / f1 = 0.0` 當預測次數為 0）：

- **軌道 V（`WARMUP_V = 60`、嚴格 `DC1 18:00`、H20 `economic_open_risk` 主／`open_risk` 價對照，`n = 1,332`）**：
  - 基準：`VB0`、`VMX`、`QLIKE_HAR_CC`（單元測試與稽核確認與凍結 R04／R07A 誤差 `<= 1e-12`）。
  - 候選：`QLIKE_HAR_CC+IV`（`[LOG_RV5, LOG_RV20, LOG_RV60, LOG_TXO_ATM_IV]`，$d=4$，淨化 5 區塊／4 內折 CV QLIKE-GLM）；`VMX+IV_SQ`（`[1, RV5, RV20, RV60, TXO_ATM_IV_DAILY_VAR]`，$p=5$，精確 $2^5=32$ 子集 $\times 10^4$ NNLS，零內折收縮延遲）。
- **軌道 R（`WARMUP_R = 120`、擴張無衰減視窗、H20 `T_REGIME_H20` `±2%` 主／`T_REGIME_H20_PRICE` 價對照，`n = 1,332`）**：
  - 基準：`RB_FREQ`（與凍結 R07A 誤差 `<= 1e-12`）。
  - 候選 1 `REGIME_FLOW`：`[FOREIGN_OFI_5, FOREIGN_OFI_20, TRUST_OFI_20]`（$d=3$，L2 多類 Softmax + 淨化 5 區塊／4 內折 CV，純現貨籌碼）。
  - 候選 2 `REGIME_DERIV`（**`M2` 正交化修訂**）：`[LOG_TXO_PC_OI_5, IV_RV_LOG_SPREAD]`（$d=2$，同求解器，**純選擇權前瞻結構且 100% 嚴格 `<= DC1 18:00`**）。
  - 補充合併模型：`REGIME_ORTHO_ALL`（`[FOREIGN_OFI_5, FOREIGN_OFI_20, TRUST_OFI_20, LOG_TXO_PC_OI_5, IV_RV_LOG_SPREAD]`，$d=5$，列 `SUPPLEMENTARY_DIAGNOSTIC`）。

### 4.2 主確認家族與四層對照隔離（`FAMILY_SIZE = 4` · `B = 5,000` · `seed = 20261209`）

| 比較 ID | 軌道與目標（`CRE_LONG_6F` × 經濟域） | 候選模型 vs 乾淨對照 | 指標與點估門檻 | 主區塊／敏感度 | 時鐘 |
| --- | --- | --- | --- | :---: | :---: |
| **`R6B-V1`** | V · H20 `economic_open_risk` (`n=1,332`) | `QLIKE_HAR_CC+IV` vs `QLIKE_HAR_CC` | QLIKE 改善 $\ge 0.01$ | `60`（`40/80`） | `DC1` |
| **`R6B-V2`** | V · H20 `economic_open_risk` (`n=1,332`) | `VMX+IV_SQ` vs `VMX` | QLIKE 改善 $\ge 0.01$ | `60`（`40/80`） | `DC1` |
| **`R6B-R1`** | R · H20 `T_REGIME_H20` (`±2%`, `n=1,332`) | `REGIME_FLOW` vs `RB_FREQ` | 多類 Brier Skill $\ge 0.02$ | `60`（`40/80`） | `R6B-Q2` 預鎖 |
| **`R6B-R2`** | R · H20 `T_REGIME_H20` (`±2%`, `n=1,332`) | `REGIME_DERIV` vs `RB_FREQ` | 多類 Brier Skill $\ge 0.02$ | `60`（`40/80`） | `DC1` |

- **正式通過四條件**：(1) 點估 $\ge$ 門檻；(2) Bonferroni `98.75%` 雙尾 CI 下界 $> 0$；(3) $\ge 75\%$ 折為正（`>= 5/6`）；(4) 全部 LOFO 最小估計值 $> 0$。
- **四層嚴格隔離（`M4` 補齊）**：僅 `CRE_LONG_6F` × `economic` × 主區塊 `60` 計入 `any_primary_formal_pass`；`CRE_LONG_6F × price`（`PRICE_CONTROL`）、`LEGACY_CORE_4F × economic`（`CONTINUITY_CONTROL`）、`LEGACY_CORE_4F × price`（`CONTINUITY_PRICE_CONTROL`）共 12 項對照嚴格隔離，不計入正式通過。
- **強制補充非確認診斷（`SUPPLEMENTARY_DIAGNOSTIC`）**：
  1. `DIAG-V-QLIKE-IV-VS-VMX`（**`M2` 優勢防呆**：檢驗 `QLIKE_HAR_CC+IV` 是否實質勝過免費 `VMX`）＋ `QLIKE_HAR_CC+IV`/`VMX+IV_SQ` vs `VB0`；每折獨立 `fold_ics`／未捨入 `mean_fold_ic`／校準比。
  2. `DIAG-R-ORTHO-ALL`（`REGIME_ORTHO_ALL` vs `RB_FREQ`、`vs REGIME_FLOW`、`vs REGIME_DERIV`、`vs REGIME_SOFTMAX_EXP`）＋ `REGIME_FLOW`/`REGIME_DERIV` vs `REGIME_SOFTMAX_EXP`。
  3. **時鐘互補敏感度**：`DC2 (22:00)` 同日 `BFI82U`（若主採 `DC1 + t-1`）或 `DC1 + t-1`（若主採 `DC2`）。
  4. **全部 4 主比較之 20／60 日除息窗敏感度**、純月選 `LOG_TXO_PC_OI_5` 消融與逐年週選 OI 佔比（`M3`）、`TAIEX MKT_RV20` VRP 敏感度、`DEALER_SELF/HEDGE_OFI_20` 診斷、`T_REGIME_H20_VOLBAND` 波動帶檢核、以及 `bear_predicted_count`／`bear_recall`／`directional_kill_switch_triggered`／`volatility_external_search_closed`。

### 4.3 兩階段離線隔離、產物清單與必測單元測試（`M5` 補齊）

- **階段一（網路抓取封存 `scripts/r06b_fetch.py`）**：僅於 Owner 核准後執行，抓取／整理資料至指定封存夾，產出 `fetch-manifest.json` 與 `SHA256SUMS`。
- **階段二（100% 離線驗證 `scripts/r06b_external.py`）**：零網路匯入，於 `UV_OFFLINE=1` 下執行，產出 6 檔確定性產物（`.csv.gz` 均設 `mtime=0, compresslevel=2`，雙次重跑 `diff -qr` 須回傳 `0`）：
  1. `r06b-primary-comparisons.csv`（16 列主確認與三層對照）
  2. `r06b-fold-breakdown.csv`（80 列每折明細與選出 $\alpha^*$）
  3. `r06b-decision-diagnostics.csv`（折內／池化 IC、校準比、三態每類指標與 `bear_predicted_count`）
  4. `r06b-track-v-predictions.csv.gz`
  5. `r06b-track-r-predictions.csv.gz`
  6. `r06b-summary.json`（含 `verify_r06b_panels` 證據、24 日 TWSE 與 12 日 2024 `pcRatio` 對帳摘要、極端日 `F_syn vs F_TX` 紀錄、補充診斷與雙停損旗標）
- **必測單元測試（`tests/test_r06b_external.py`）**：(1) `BFI82U` 解析防重複計入 `Foreign_Dealer_Self` 與零分母／負值 fail-closed；(2) TAIFEX `cp950` 多時期標頭解析、夜盤零洩漏、價差單 `/` 排除；(3) Black-76 合成遠期價 $F_{\text{syn}}$ 與二分法精確回推（含 `B76` 區間越界與 `|K-F|/F > 0.03` fail-closed）；(4) `2023-01-18 → 2023-01-30` 假日順延與同合約 `TX_RV20` 零換倉跳空；(5) `DC1 + t-1` 零未來洩漏因果切點與與 R04／R07A `VMX`/`RB_FREQ` 數值等價；(6) 離線 `r06b_external.py` AST 零網路匯入檢查。

---

## 5. 待 Owner 裁定之四項關卡問題（`R6B-Q1` 至 `R6B-Q4`）

1. **`R6B-Q1`｜外部資料與檢定範圍**：
   - **方案 A（推薦）**：完整雙源正交組（TWSE `BFI82U` 現貨法人籌碼 ＋ TAIFEX `TX`/`TXO` 官方免費年度日盤 `.zip` 重構合成遠期 ATM IV、`TX_RV20` 與 Put/Call OI，`FAMILY_SIZE = 4`：`R6B-V1/V2`、`R6B-R1/R2`）。
   - **方案 B（極簡純籌碼 · 零 TAIFEX 檔案）**：僅抓 TWSE `BFI82U`、放棄所有 TAIFEX 資料，主確認緊縮為 **`FAMILY_SIZE = 1`**（僅 `R6B-R1`：`REGIME_FLOW vs RB_FREQ`，Bonferroni `95%` CI，省略軌道 V 與 `R6B-R2`）。
2. **`R6B-Q2`｜`BFI82U` `19:40` 終報與 `T+1 18:00` 更正之決策時鐘處理（`C3` 翻轉推薦）**：
   - **方案 A（推薦）**：全研究堅守 **`ADR-032` `DC1（台北 18:00）` 不動**，對 `BFI82U` 強制施以 **1 交易日延遲（`t-1`）**（`TX`/`TXO` 仍為同日 `t`），零時鐘例外、與 R04–R07A 100% 同鐘可比，並以 `DC2 (22:00)` 同日 `BFI82U` 作強制敏感度診斷。
   - **方案 B**：核准 **軌道 R 專屬 `ADR-032` D1-A 例外**，於軌道 R 採 **`DC2（台北 22:00）`** 同日 `BFI82U`（軌道 V 仍鎖 `DC1 18:00`），接受 `T+1 18:00` 綜合帳／錯帳殘餘風險，並以 `DC1 + t-1` 作強制敏感度診斷。
3. **`R6B-Q3`｜資料取得方式、TAIFEX 條款確認與私有封存路徑（`C6` 補強）**：
   - **方案 A（推薦 · 禮貌腳本自動取得並封存至 Owner 私有區）**：核准個人離線非商業使用邊界（零轉發、不入 git），授權腳本以禮貌限速抓取 `BFI82U`（FinMind ~10 次年度查詢 ＋ `>= 24` 日直連 TWSE 對帳）與 TAIFEX 官方 20 個年度 `.zip`（`>= 3s/req`，失敗即 fail-closed 停下回報，絕不靜默改抓 FinMind `TXO`）＋ 2024 `pcRatio` 12 日對帳，統一封存於 **`../owner/research-archives/r06b-v1.0/`** 並簽署 `SHA256SUMS`。
   - **方案 B（TAIFEX 手動下載）**：腳本僅抓取 `BFI82U`（TWSE／FinMind），20 個 TAIFEX 年度 `.zip` 由 **Owner 自行於瀏覽器下載**後放入指定封存夾，再執行純離線驗證。
   - **方案 C（100% 交易所直連，零 FinMind）**：全部 2,364 日 TWSE `BFI82U` 直連下載（~2 小時）＋ 20 個 TAIFEX 年度 `.zip`。
   - *(封存位置備註：若不欲寫入 clone 外 `../owner/research-archives/r06b-v1.0/`，請改指為本 clone gitignored `.output/r06b-archive-v1.0/`。)*
4. **`R6B-Q4`｜是否納入截斷期（`2018-06-05+`）之 FinMind 期貨三大法人未平倉診斷**：
   - **方案 A（推薦）**：**完全排除**，堅守 `CRE_LONG_6F`（`2015–2024`）一致樣本與防維度擴張紀律。
   - **方案 B**：僅列為非確認補充診斷（截斷期 `2018-06-05..2024-12-31`）。
