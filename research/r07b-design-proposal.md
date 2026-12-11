# R07B 實驗設計提案：務實波動目標曝險管理經濟驗證（`v1.1-draft`）

- **日期**：2026-12-11（台北）
- **授權依據**：[ADR-042](../decisions/ADR-042.md)（Owner 裁定 `R06B-CLOSE-A`）· [ADR-041](../decisions/ADR-041.md) · [ADR-032](../decisions/ADR-032.md) · [ADR-014](../decisions/ADR-014.md) · [ADR-016](../decisions/ADR-016.md) · [ADR-017](../decisions/ADR-017.md)
- **審計修訂紀錄**：已通過獨立唯讀對抗式審查（[r07b-design-review.md](r07b-design-review.md)），全數修訂 **5 Critical（`C1–C5`）、6 Moderate（`M1–M6`）、4 Minor（`m1–m4`）** 缺口
- **狀態**：`v1.1-draft`（待 Owner 裁定 `R7B-Q1..R7B-Q4`；未獲核准前不撰寫 `scripts/r07b_*.py` 或執行任何策略回測）
- **證據層級**：`CRE_DEVELOPMENT_ONLY` · `strict_pit_certified = False` · 新增 Strict PIT = `0` · **零新增外部下載**（100% `UV_OFFLINE=1`）

---

## 1. 研究定位、既有程式碼稽核發現與不變項

### 1.1 研究定位：僅驗證已實證之波動風險引擎的經濟轉化

歷經 R04–R06B 共五輪、25 項預先登錄主確認比較（`0 / 25`），本專案對單一 `0050` 已確立兩項高度確定之實證事實：
1. **方向預測已永久終止（`ADR-041` 硬停損生效）**：內生 OHLC、本地 `TAIEX`、現貨三大法人籌碼（`BFI82U`）與台指選擇權（`TXO`）皆無法預測未來 20 日 `BULL / FLAT / BEAR` 方向（所有方向模型於 1,332 個驗證日中預測 `BEAR = 0 / 329`）。`R07B` **絕不預測多空方向**。
2. **20 日波動風險持續性為唯一強實證資產**：免費純內生 `VMX`（`+0.1179`）與 `QLIKE_HAR_CC`（`+0.1100`）雙雙 `6/6` 折勝過 `VB0`（Bonferroni 98.75% CI 嚴格 `> +0.0205`）；R06-B 既封存之 `TXO` 13:45 合成遠期價平 IV 更將 `VMX+IV_SQ` 折內 `mean_fold_ic` 推升至 **`+0.1665`（`6/6` 折全正、三分位風險比 `2.53×`）**、`QLIKE_HAR_CC+IV` 達全專案最低 QLIKE `0.2790`。

**R07B 核心經濟問題**：在真實且歷史合規之台灣 `0050` 開盤交易（含 `0.1%` 賣出證交稅、保守全額法定手續費、`1×`/`2×` 滑價與額外 1 日成交延遲）下，將上述已凍結波動風險引擎接入**零樣本內調參的未槓桿倒數波動曝險縮放規則**（Barroso & Santa-Clara 2015；Harvey et al. 2018），是否能提供**超越買進持有（`B1`）與同曝險靜態被動組合（`B4`）**之真實風險調整超額價值（Sharpe 提升）與超額回撤防禦力？

### 1.2 程式碼與台灣市場規則實查揭露之四項工程前提

1. **台灣 `09:00` 開盤撮合之整張合規邊界（`C1` 修訂）**：依 `config/r04a/historical-market-rule-registry.csv`，TWSE 盤中零股遲至 `2020-10-26` 上線且首盤撮合為 `09:10` 獨立委託簿（此前僅 `14:30` 盤後零股），故 `2019–2024` 期間唯有 **`1,000` 股原生整張（`整張`）** 在 `09:00` 集合競價開盤成交 100% 歷史合規。以 **`starting_cash = 5,000,000 TWD`** 執行整張交易時，1 張 `0050`（`75–195 TWD`）僅佔 NAV `1.5%–3.9%`（遠小於 `10%` 遲滯帶）且每筆手續費皆大於 20 元低消；故 `v1.1-draft` 翻轉推薦以 **`5,000,000 TWD` × `1,000` 股原生整張為主口徑（`R7B-Q3A`）**，並同步附 **`1,000,000 TWD` × `1` 股風格化整股開盤代理（stylized whole-share open proxy，非歷史 09:00 零股撮合）** 與 **`100,000 TWD` `M4B` 延續對照**。
2. **既有 `m4b_ledger.py` 僅支援 `0%`／`100%` 全進全出**：`m4b_ledger.py` 禁止加碼或部分減碼，故 `R07B` 須撰寫獨立且附完整零誤差獨立對帳器（`reconcile_r07b_ledger`）之目標權重帳本，絕不改動凍結之 `m4b*.py`。
3. **既有 `m1a_ledger.py`／`m4b_ledger.py` 未將除息應收計入 `NAV`**：未計應收股息會使除息日帳面假性暴跌約 2.5%、發放日假性跳升 2.5%，污染日報酬波動度與最大回撤。`R07B` 將除息日至發放日之應收股息獨立記錄於 `dividend_receivable`（計入經濟 `NAV`，同時嚴禁於發放日前動用買股）。
4. **凍結預測檔每年 12 月缺 ~21 交易日**：`.output/r06b-freeze/`（`1,332` 日）因 `H = 20` 標籤截斷不包含每年 12 月。`R07B` 沿用各折嚴格訓練於 `exit_date < {year}-01-01` 之凍結參數，覆蓋 **`CRE_LONG_6F` 完整 6 個日曆年精確 `1,458` 交易日（`242+245+244+246+239+242`）** 與 `LEGACY_CORE_4F` 精確 `971` 交易日，並強制驗證重疊 `1,332` 日與凍結預測誤差 `<= 1e-12`。

### 1.3 嚴格不變項與前置完整性檢核

- 執行前強制呼叫 `verify_frozen_admission_matrix()`（`config/r04a/dataset-admission-matrix.csv` SHA-256 `9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066` 未變）與 `verify_sha256sums()`（涵蓋 `CORE_DIR`、`PRIOR_R03A`、`PRIOR_R04A`；僅於 `R7B-Q1A` 時額外檢核 `../owner/research-archives/r06b-v1.0/`）。
- 凍結之 `scripts/r04_*.py`、`r05_downside.py`、`r06_incremental.py`、`r07_endogenous.py`、`r06b_external.py`、`m4b*.py`、`Model-v0`（`m4b-baseline`）、`P2 = AUDIT_ONLY`、受保護主線 `31b525a` 及正式 `E09` holdout 均零變動；`evidence_tier = CRE_DEVELOPMENT_ONLY`、`strict_pit_certified = False`、新增 Strict PIT = `0`、AST 零網路匯入。

---

## 2. 風險引擎、反靜態稀釋基準與主確認家族

### 2.1 反靜態稀釋對照架構

在 `2019–2024` 強多頭 `0050` 環境，僅靠靜態抱現金即可輕易拉低最大回撤、卻也會因現金拖累落後總報酬。因此 `R07B` 設下四道反假象對照：
1. **主評估指標 `ΔSharpe = Sharpe(cand) - Sharpe(B1)`（`r_f = 0%`）**：在 `r_f = 0%` 下，任何常數權重靜態組合 `w * r_B1(t)` 的 Sharpe 均**數學上嚴格等於 `Sharpe(B1)`**（`ΔSharpe = 0`，計入成本後略負）。唯有高波動降倉所換取之風險調整收益超過台灣賣稅與滑價，始得 `ΔSharpe > 0`。
2. **理論同曝險零成本靜態底線 `B4_STATIC_MATCHED`**：以候選於 6 年驗證期實際平均股票曝險 `w_bar = mean_t(risk_market_value_t / nav_t)` 建構零交易成本每日重平衡序列 `nav_static(0) = starting_cash`，`nav_static(t) = nav_static(t-1) * (1 + w_bar * r_B1(t))`。候選之 6 年 `MaxDD` 必須**低於 `B1` 至少 3.0 個百分點，且不高於 `MaxDD(B4_STATIC_MATCHED)`**。
3. **無模型波動縮放基線 `VT_RV20` 與配對增量檢定**：以未擬合之 20 日實質波動 `sigma_hat(t) = sqrt(252 * RV20_t)` 套用相同縮放規則，並事前登錄配對檢定 **`DIAG-VS-RV20`**（各候選 vs `VT_RV20`）、**`DIAG-IV-VS-FREE`**（`VT_QLIKE_CC_IV vs VT_QLIKE_CC`、`VT_VMX_IV vs VT_VMX`）與 **`DIAG-VS-MODEL-V0`**（各候選 vs `Model-v0`），清楚拆解經濟增益來源。
4. **傳統對照組**：`B1`（買進持有，採對稱股息再投資，另報不自動再投 `m4b` 原始 `B1`）、`Model-v0`（`m4b-baseline` 5 日 `±2%` 二元規則，於 `2018-12-28` 位移起算）、以及逐折控制下之 `B4_EXP_CAUSAL` 與 `B4_RISK_CAUSAL`（於 Fold 1 明確標註 `in_sample_train_weight`，Fold 2–6 採先驗 OOS 擴張權重；`Model-v0` 與 `VT_RV20` 全折嚴格 OOS）。

### 2.2 主確認家族（`R7B-Q1A` 推薦 `FAMILY_SIZE = 4`；`R7B-Q1B` 可選 `FAMILY_SIZE = 2`）

所有主確認比較於 **`CRE_LONG_6F` 連續 6 年經濟主帳本（`2019-01-02..2024-12-31`，`1,458` 交易日）× `base (1×)`** 評估：

| 比較 ID | 候選策略 | 底層凍結風險引擎 | 資料依賴 | 治理定位與說明 |
| --- | --- | --- | --- | --- |
| **`R7B-V1`** | `VT_VMX` | R04 多尺度 NNLS（`RV5/20/60`） | 純免費內生 `0050` | 免費零維護主線（`free_endogenous`） |
| **`R7B-V2`** | `VT_QLIKE_CC` | R07A QLIKE-GLM（`LOG_RV5/20/60`） | 純免費內生 `0050` | 免費零維護主線（`free_endogenous`） |
| **`R7B-V3`** | `VT_QLIKE_CC_IV` | R06-B QLIKE-GLM（含 `LOG_TXO_ATM_IV`） | 重用既封存 `r06b-v1.0` | 零新下載既封存對照（`txo_sealed_reuse`） |
| **`R7B-V4`** | `VT_VMX_IV` | R06-B NNLS（含 `TXO_ATM_IV_DAILY_VAR`） | 重用既封存 `r06b-v1.0` | 零新下載既封存對照（`txo_sealed_reuse`） |

- **`ADR-041`／`ADR-042` 治理護欄（`M5` 修訂）**：`R7B-V3/V4` 零新增外部下載，僅量化既有封存 `TXO` 預測在交易帳本上之經濟轉化價值；摘要輸出強制標記 **`free_endogenous_pass`**（`V1` 或 `V2` 通過）與 **`txo_only_pass`**（僅 `V3` 或 `V4` 通過），若屬 `txo_only_pass`，須同時核對 `DIAG-IV-VS-FREE > 0` 並另行請 Owner 審查 `TXO` 維運成本，絕不自動升級。
- **`R7B-Q1B`（`FAMILY_SIZE = 2`）**：完全排除 `R7B-V3/V4`，零讀取 `../owner/research-archives/r06b-v1.0/`，Bonferroni 雙尾水準改為 `97.50%`（`p_lw < 0.025`），預測等價對帳對象為 `.output/r07-freeze/`（3 免費模型 `VB0`/`VMX`/`QLIKE_HAR_CC`）。

---

## 3. 錨點因果日頻預測延伸、縮放規則與跨引擎校準揭露

### 3.1 錨點索引折別因果不變量（`C2` 修訂）

- 6 個驗證折 `k = 1..6`（對應年度 `Y = 2019..2024`）之訓練成熟切點為 `train_cutoff(k) = local_at(last_trading_day(Y - 1), "18:00")`（與凍結 `scripts/r07_endogenous.py::_build_fold_masks_with_cutoff` 完全一致；全部 18 件 `2015–2024` 股息 `T3 <= ex_date - 2 交易日 17:58`）。
- **硬性不變量**：於任一決策錨點日 `t` 之 `DC1(t) = local_at(t, "18:00")`，所使用之折別參數與目標波動一律為：
  $$k(t) = \max\left\{k \in \{1..6\} : \text{train\_cutoff}(k) \le \text{DC1}(t)\right\}$$
  絕不依執行日 `s` 查表！因此在 `delay = 1` 與 `extra_delay (delay = 2)` 下皆 100% 零未來洩漏（例如 `t = 2018-12-28` 產生首筆 Fold 1 決策：`delay = 1` 於 `2019-01-02` 開盤建倉、`delay = 2` 於 `2019-01-03` 開盤建倉；`t = 2019-12-30` 仍屬 Fold 1、`t = 2019-12-31` 始切入 Fold 2）。
- **預測等價閘門（`m2`）**：`R7B-Q1A` 須機械驗證全部 `1,332 × 5` 筆重疊預測與 `.output/r06b-freeze/r06b-artifacts/r06b-track-v-predictions.csv.gz` 最大絕對誤差 `<= 1e-12`；`R7B-Q1B` 驗證 `1,332 × 3` 筆與 `.output/r07-freeze/r07-artifacts/r07-track-v-predictions.csv.gz` 誤差 `<= 1e-12`。

### 3.2 無自由參數波動目標、現金感知遲滯帶與 FIFO 延遲管線（`C3`、`M2` 修訂）

於決策錨點日 `t`（`DC1 18:00`），令折別為 `k = k(t)`：
1. **預測與因果目標年化波動（零人工常數）**：
   $$\hat{\sigma}_t = \sqrt{252 \cdot \max(\hat{v}_t,\ 10^{-8})}, \qquad \sigma_{\text{target}}(k) = \sqrt{252 \cdot \overline{y}_{\text{train}, k}}$$
   其中 $\overline{y}_{\text{train}, k}$ 即該折訓練期 `VB0` 均值；未槓桿原始目標權重：
   $$w_{\text{raw}}(t) = \min\!\left(1.0,\ \frac{\sigma_{\text{target}}(k)}{\hat{\sigma}_t}\right) \in (0, 1]$$
2. **日終權重與可動用現金感知遲滯帶（`delta_w = 0.10`，`C3` 修訂）**：
   - 令經濟淨值 `nav(t) = cash(t) + dividend_receivable(t) + shares(t) * close(t)`，實際股票權重 `w_actual(t) = shares(t) * close(t) / nav(t)`，可動用現金上限權重 `w_max_achievable(t) = (shares(t) * close(t) + cash(t)) / nav(t)`，一單位買入估值門檻 `min_buy_cash(t) = lot_size * close(t) * (1 + slippage) + fee(lot_size * close(t) * (1 + slippage), fee_mult)`。
   - **對稱股息再投資觸發（`M2` 修訂）**：若 `w_raw == 1.0` 且當日實收股息 `dividend_paid(t) > 0`（或前日尚未投入之股息現金），且 `cash(t) >= min_buy_cash(t)`，則與 `B1` 採完全相同規則觸發股息買進（維持平穩期與 `B1` 100% 對稱，消除人為現金拖累）。
   - **一般波動縮放遲滯判定**：
     - **初始建倉**（驗證期首筆有效錨點 `shares == 0` 且 `w_raw > 0`）：直接觸發目標 `w_raw`。
     - **賣出減碼**：當 `w_actual - w_raw >= delta_w`（且 `shares >= lot_size`）時觸發目標 `w_raw`。
     - **買進加碼**：令 `w_eff = min(w_raw, w_max_achievable)`；僅當 `w_eff - w_actual >= delta_w` **且** `cash(t) >= min_buy_cash(t)` 時觸發目標 `w_raw`（徹底消除 `dividend_receivable` 或整張門檻造成之每日 0 股空轉幽靈買單）。
3. **無飢餓 `delay`-open FIFO 訊號管線（`C3` 修訂）**：
   - 每個可交易開盤日 `s`（`open_available == True`）讀取精確位於 `delay` 個可交易開盤前之因果決策訊號 `w_delayed`（`delay = 1` 取 `DC1(s-1)`；`extra_delay` `delay = 2` 取 `DC1(s-2)`，遇停牌跳過無開盤日），並以該 `w_delayed` 對照已於 `DC1(s-1) < open(s)` 觀測到之 `w_actual(s-1)`、`cash(s-1)` 執行上述遲滯判定。
   - 效果：零飢餓、零幽靈鎖定，危機連續急跌（`t: 0.88`、`t+1: 0.45`）時 `0.88` 精準於 `t+2` 執行、`0.45` 精準於 `t+3` 執行，絕不發生雙重延遲至 `t+4`。

### 3.3 事前揭露之跨引擎校準物理特性（`M3` 修訂）

不修改任何凍結風險模型，並於事前誠實揭露三個已知物理特徵（取自凍結 `.output/r06b-freeze/` 結構診斷）：
1. **`QLIKE_HAR_CC`（`R7B-V2`）於 Fold 2（2020 COVID）反應遲緩**：因 2015–2019 低波動期淨化內折 CV 選出最大懲罰 `alpha = 4.0`，2020 年預測波動升幅有限（`min w_raw = 0.866`，僅 `6.25%` 天數 `<= 0.90`），屬該模型真實行為而非帳本瑕疵。
2. **QLIKE 一階條件與算術均值差異**：QLIKE-GLM 滿足 `E[y / v_hat] = 1`（幾何／調和尺度），與 NNLS 算術均值尺度略有差異；另 `VB0` 受 2020 COVID 拉升，使 `sigma_target(k)` 由 `14.26%`（2020）升至 `17.26%`（2023）。
3. **`VT_RV20` 基準尺度與除息尖峰**：原始 P0 `RV20` 無向均值收縮且受未還原除息日跌幅影響（20 日變異數假性放大），致 `VT_RV20` 平均曝險（約 `85%`）顯著低於 4 個擬合模型（約 `92%–94%`）；故診斷層必附 `VT_RV20` 除息清潔版分解對照。

---

## 4. 全精確整股／整張開盤帳本（`Decimal`）、台灣法定費稅與獨立對帳

### 4.1 交易日 `s` 會計執行順序與精確費稅公式（`M1` 修訂）

全帳本以 Python `Decimal` 精確運算（零浮點誤差）：
1. **手續費與證交稅鎖定公式**：
   - 台灣保守全額法定費率（`fee_mode = "tw_statutory"`，`fee_mult in {0, 1, 2}`）：
     $$\text{fee}(N, m) = \begin{cases} 0, & m = 0 \text{ (tax\_only)} \\ m \cdot \max\!\left(20,\ \left\lfloor N \times 0.001425 \right\rfloor\right), & m \in \{1, 2\} \end{cases}$$
     （無假設券商電子折扣；`double (2×)` 同時倍乘法定費率與 20 元低消；`tax_only` 強制歸零不觸發低消）。
   - `M4B` 延續對照費率（`fee_mode = "m4b_flat20"`）：`fee(N, m) = Decimal(20) * m`。
   - 台灣 ETF 賣出證交稅（全情境不加倍）：`sell_tax = (qty * fill_price) * Decimal("0.001")`（與 `m4b_ledger.py` 100% 一致；註記相對台股元位無條件捨去每筆誤差 `< 1 TWD`）。
2. **單日會計事件序**：
   - **(a) 開盤前公司行動與除息計提**：若 `s` 為 `ex_date`，依開盤前原有持股計算 `entitlement = shares * cash_per_share`，計入 `dividend_receivable`，並排程於 `effective_pay_session = min{d in sessions : d >= payment_date}` 入帳（若 `payment_date > sessions[-1]` 則留於 `dividend_receivable_end`）；若 `s == effective_pay_session` 且 `before_open == True` 則由 `dividend_receivable` 轉入 `cash`（若 `ex_date == payment_date` 必先計提後入帳）。
   - **(b) 開盤整單位成交（`open(s)`）**：計算 `open_nav = cash + dividend_receivable + shares * open(s)`，目標單位數 `target_units = floor(w_target * open_nav / (lot_size * open(s)))`，目標股數 `target_shares = target_units * lot_size`。
     - **買進（`target_shares > shares`）**：僅可動用 `cash`（嚴禁預支 `dividend_receivable`），成交價 `fill_price = open(s) * (1 + slippage * slip_mult)`，以精確二分搜尋求最大可負擔整單位買量 `buy_units <= (target_shares - shares) // lot_size`，滿足 `cost(buy_units) <= cash` 且（未達目標時）`cost(buy_units + 1) > cash`。
     - **賣出（`target_shares < shares`）**：賣出 `sell_qty = shares - target_shares`（必為 `lot_size` 倍數），成交價 `fill_price = open(s) * (1 - slippage * slip_mult)`，扣除 `fee` 與 `sell_tax`，嚴格檢查 `cash >= 0` 與 `shares >= 0`。
   - **(c) 收盤評價與盤後股息入帳**：`mark = close(s)`，入帳 `before_open == False` 之到期股息至 `cash`，`nav(s) = cash + dividend_receivable + shares * mark`。
3. **獨立零誤差對帳器**：`reconcile_r07b_ledger(daily, fills, bars, actions, config)` 獨立重演全部現金流、持股、應收股息、手續費、滑價、賣稅、最大可買單位上界與每日 `NAV`，任何 `!= 0` 偏差立即 fail-closed。

### 4.2 主帳本與強制對照口徑比較（`C1`、`M2` 修訂）

| 項目 | 方案 A 推薦主口徑（`R7B-Q3A` 原生整張） | 必報對照一（風格化整股開盤代理） | 必報對照二（`M4B` 延續性對照） |
| --- | --- | --- | --- |
| 初始資金 `starting_cash` | **`5,000,000 TWD`** | `1,000,000 TWD` | `100,000 TWD`（同 `m3b/historical.json`） |
| 交易單位 `lot_size` | **`1,000` 股（台灣原生整張）** | `1` 股（明確標註風格化開盤代理） | `1` 股（風格化開盤代理） |
| `09:00` 開盤規則歷史合規 | **100% 合規（2019–2024 全段）** | 代理假設（非歷史 09:00 零股撮合） | 延續 `ADR-016` 代理假設 |
| 手續費口徑（`base 1×`） | `max(20, floor(N * 0.001425))` | `max(20, floor(N * 0.001425))` | 固定 `20 TWD / 筆` |
| 單邊滑價 ／ 賣出證交稅 | `10 bps` ／ `10 bps`（來回 ~`58.5 bps`） | `10 bps` ／ `10 bps` | `10 bps` ／ `10 bps` |
| `double (2×)` 摩擦 | `2×` 手續費 ＋ `2×` 滑價 ＋ `1×` 賣稅（~`107 bps`） | 同左 | `40 TWD` ＋ `20 bps` ＋ `10 bps` |
| 帳本區間 | **6 年連續複利（`1,458` 交易日）** | 6 年連續複利（`1,458` 交易日） | 6×1 年（`1,458` 日）與 `LEGACY_CORE_4F` 4×1 年（`971` 日）重置 |
| 情境對照 `B1` 配對 | `base` vs `B1(base)`、`double` vs `B1(double)`（另報 vs `B1(base)`）、`extra_delay` vs **`B1(base)`** | 同左 | 同左；另附 `cash-basis` 股息與不自動再投 `B1` 對照 |

---

## 5. 精確指標定義、非分層＋Ledoit–Wolf 學生化重抽與 6 項門檻

### 5.1 完整指標公式表（`M4` 修訂）

令驗證區間 `T = 1,458` 個交易日之日報酬為 $r_t = \text{nav}_t / \text{nav}_{t-1} - 1$（$\text{nav}_0 = \text{starting\_cash}$）：

| 指標 | 精確定義 |
| --- | --- |
| 年化 Sharpe（`r_f = 0%`） | $\text{Sharpe} = \sqrt{252} \cdot \bar{r} / s_r$，其中 $s_r = \sqrt{\frac{1}{T-1}\sum_{t=1}^T (r_t - \bar{r})^2}$（`ddof = 1`） |
| 幾何年化報酬 `CAGR` | $(\text{nav}_T / \text{nav}_0)^{252 / T} - 1$ |
| 最大回撤 `MaxDD` | $\max_{1 \le t \le T}\left(1 - \text{nav}_t / \max_{0 \le u \le t} \text{nav}_u\right)$（初始峰值為 $\text{nav}_0 = \text{starting\_cash}$） |
| `Calmar` ／ `Ulcer Index` | $\text{CAGR} / \text{MaxDD}$（$\text{MaxDD}=0$ 時為 `null`）；$\text{UI} = \sqrt{\frac{1}{T}\sum_{t=1}^T dd_t^2}$ |
| 波動配對超額 `VolMatchedAlpha` | $252 \cdot \left(\bar{r}_{\text{cand}} - \frac{s_{\text{cand}}}{s_{B1}} \bar{r}_{B1}\right)$（於正／負報酬年度均保持單調方向一致，與 `ΔSharpe` 同號於 $s>0$） |
| 曝險配對靜態超額 `ExpMatchedAlpha` | $\text{CAGR}(\text{cand}) - \text{CAGR}(\text{B4\_STATIC\_MATCHED})$ |
| 年化單邊週轉率 | $\frac{0.5 \cdot \sum_{\text{fills}} q_i p_i}{\text{mean}(\text{nav})} \cdot \frac{252}{T}$（另並報 `m4b` 原始雙邊總週轉 $\sum q_i p_i / \text{mean}(\text{nav})$） |

### 5.2 主統計推論：非分層全序列環狀區塊重抽 ＋ Ledoit–Wolf (2008) 學生化檢定（`C5` 修訂）

- **主重抽分布（非分層，捕捉跨年體制變異）**：在連續 6 年配對日報酬 `(r_cand(t), r_B1(t))`（`T = 1,458`）上，以 **`B = 5,000`**、**`seed = 20261209`**、主區塊 **`block = 60`** 交易日（敏感度 **`20`、`40`、`80`** 日）進行**非分層環狀區塊重抽**，輸出雙尾 `95%` CI 與 Bonferroni 校正 CI（`FAMILY_SIZE = 4` → `98.75%`；`FAMILY_SIZE = 2` → `97.50%`）。
- **精確 Ledoit–Wolf (2008) 學生化檢定**：對 4 維矩向量 $v_t = (r_{c,t}, r_{b,t}, r_{c,t}^2, r_{b,t}^2)^\top$ 計算區塊 HAC 共變異矩陣 $\hat{\Psi}$ 與 4 維 Delta 法梯度 $\nabla f(\hat{\mu})$，得原樣本標準誤 $\text{SE}(\hat{\Delta})$ 與每次區塊重抽之學生化統計量 $d^{*(b)} = |\hat{\Delta}^{*(b)} - \hat{\Delta}| / \text{SE}^{*(b)}$，計算雙尾 Ledoit–Wolf p 值：
  $$p_{\text{LW}} = \frac{1 + \sum_{b=1}^{B} \mathbb{I}(d^{*(b)} \ge |\hat{\Delta}| / \text{SE}(\hat{\Delta}))}{B + 1}$$
- 折分層區塊重抽僅保留於診斷表作為對照，絕不作為主通過門檻。

### 5.3 六項聯立正式通過門檻（`R7B-Q4A` 推薦）與硬停損條款（`C4`、`C5` 修訂）

任一主確認候選須於 `CRE_LONG_6F` 連續 6 年主帳本（`1,458` 日）**同時滿足全部 6 項條件**始判 `formal_pass = True`：
1. **風險調整點估達標（`base 1×`）**：`ΔSharpe = Sharpe(cand) - Sharpe(B1) >= +0.05`。
2. **嚴格多重檢定顯著（`base 1×`）**：非分層環狀區塊重抽 Bonferroni 雙尾 CI（`98.75%`／`97.50%`）下界 **`> 0`**（於主區塊 `60` 與敏感度 `40`、`80` 日皆成立），**且** Ledoit–Wolf (2008) 學生化雙尾 **`p_lw < 0.05 / FAMILY_SIZE`**（`0.0125`／`0.025`）。
3. **跨年活躍穩健與留一折不依賴單年（`C4` 修訂）**：
   - 定義「活躍年」為至少執行 1 次波動降倉交易（`target_weight < 1.0`）之日曆年，須滿足 `n_active_years >= 3`；
   - 剔除任一年度（`2019..2024`）之留一折最小改善 **`min_lofo_ΔSharpe > 0`**；
   - 於所有活躍年中，至少 **`ceil(0.75 * n_active_years)`** 年滿足 `ΔSharpe_k > 0`（等價 `VolMatchedAlpha_k > 0`）；
   - 非活躍平穩年滿足 `|ΔSharpe_k| <= 0.01`（對稱股息平手確認）；且全 6 年無災難劣化年（`min_k VolMatchedAlpha_k >= -0.03`）。
4. **超越靜態現金稀釋之實質回撤壓縮（`base 1×`）**：`MaxDD(B1) - MaxDD(cand) >= 0.03` **且** `MaxDD(cand) <= MaxDD(B4_STATIC_MATCHED)`。
5. **雙倍摩擦存活（`double 2×`）**：`ΔSharpe(double vs B1_double) > 0` **且** `MaxDD(double) < MaxDD(B1_double)`。
6. **延遲成交存活（`extra_delay`）**：`ΔSharpe(extra_delay vs B1_base) > 0`。

**硬停損結案條款**：`r07b_economic_kill_switch_triggered = not any(c.formal_pass for c in primary_confirmatory)`。若 **`0 / 4`（或 `0 / 2`）**全數未過，立即正式結案單一 `0050` 波動管理經濟開發並轉入選項 C，嚴禁事後挑選敏感度高原參數、套用券商折扣翻案、引入槓桿或消耗正式 `E09` holdout。

### 5.4 事前登錄之非確認敏感度高原（純防過擬合診斷，嚴禁挑選翻案）

- 遲滯帶：`delta_w in {0.05, 0.10, 0.15, 0.20}`；
- 目標乘數與中位數目標：`c in {0.80, 0.90, 1.00, 1.10}` ＋ 因果訓練期中位數波動 `median_train(sqrt(252 * y))`；
- 縮放函數對照：Moreira & Muir (2017) 倒數變異數縮放 `w_raw = min(1.0, (sigma_target / sigma_hat)^2)`；
- 現金利率敏感度：`r_f = 1.0%` 年化閒置現金收益（對照 `r_f = 0%` 保守主基準）；
- 股息會計與 `VT_RV20` 拆解：`cash-basis` 無應收股息對照、不自動再投 `B1` 對照、及除息清潔版 `VT_RV20` 對照。

---

## 6. 輸出產物清單、單元測試與獨立無匯入稽核計畫（核准後執行）

### 6.1 輸出產物清單（`M6` 修訂，嚴格相對路徑與確定性 gzip）

雙次 `UV_OFFLINE=1` 獨立重跑（`.output/r07b-replay-a` 與 `r07b-replay-b`，`diff -qr` 逐位元一致後封存至 `.output/r07b-freeze/R07B-REPLAY-SHA256SUMS`）產出 7 份固定產物（`.csv.gz` 統一 `mtime=0, compresslevel=2`；`r07b-summary.json` 嚴禁寫入任何 `/Users/` 絕對路徑，僅記相對封存識別碼與 `SHA256SUMS` 雜湊，每列表格均帶 `evidence_tier = CRE_DEVELOPMENT_ONLY` 與 `strict_pit_certified = False`）：
1. `r07b-primary-comparisons.csv`（主確認家族 6 項條件明細、非分層與 Ledoit–Wolf 檢定、`min_lofo`、`formal_pass`）
2. `r07b-annual-breakdown.csv`（2019–2024 逐年 `ΔSharpe_k`、`VolMatchedAlpha_k`、`ExpMatchedAlpha_k`、`ΔAnnRet_k`、`ΔMaxDD_k`、`n_vol_trades_k`、`mean_exposure_k`）
3. `r07b-strategy-summary.csv`（全策略 × 四摩擦情境 × 三口徑：原生整張 5M、風格化 1M、M4B 100k 逐折重置）
4. `r07b-sensitivity-plateau.csv`（§5.4 全部非確認高原與 `DIAG-IV-VS-FREE`/`DIAG-VS-RV20`/`DIAG-VS-MODEL-V0`）
5. `r07b-daily-ledger.csv.gz`（主帳本全策略逐日現金、持股、應收股息、NAV、權重、目標）
6. `r07b-fills.csv.gz`（全部成交明細：單價、手續費、滑價、賣稅、延遲日數）
7. `r07b-summary.json`（完整驗證雜湊、雙硬停損與 `free_endogenous_pass`/`txo_only_pass` 旗標、無絕對路徑）

### 6.2 單元測試（`>= 12` 項，`m4` 修訂）與獨立無匯入稽核

- 新增 `scripts/r07b_voltarget.py`（AST 驗證零網路匯入）與 `tests/test_r07b_voltarget.py`（至少 12 項必測單元測試：(1) AST 零網路閉包；(2) 手算 `Decimal` 買賣＋`max(20, floor(0.1425%))`＋`0.1%` 賣稅；(3) `tax_only` 零低消與 `double (2×)` 精確倍乘捨入；(4) 除息應收計提不假跳空且發放日前禁動用；(5) `ex_date == payment_date` 先計提後入帳與非交易日順延；(6) 跨年 `extra_delay` 錨點因果不變量 `train_cutoff(fold(t)) <= DC1(t)`；(7) `dividend_receivable`／整張不可負擔買單零觸發非死循環；(8) `extra_delay` FIFO 危機升級 `t+3` 執行不拖至 `t+4`；(9) 平穩年對稱股息 `ΔSharpe == 0.0` 精確平手；(10) `B4_STATIC_MATCHED` Sharpe 尺度不變性；(11) Ledoit–Wolf 4 動差 HAC SE 驗證；(12) `1,000` 股整張 `reconcile_r07b_ledger` 篡改偵測）。
- 通過 Ruff、全套 `pytest`、`UV_OFFLINE=1 ./scripts/check_e10`、雙次重跑逐位元一致，並由全新唯讀無匯入審計子代理獨立覆算取得 **`PASS`** 後始交付 `research/r07b-handoff.md` 與更新儀表板。

---

## 7. 待 Owner 裁定之四項具體問題（R07B 實作核准關卡）

1. **`R7B-Q1`｜主確認家族範圍（`FAMILY_SIZE`）**：
   - **方案 A（推薦）**：**`FAMILY_SIZE = 4`**（免費純內生 `VT_VMX`、`VT_QLIKE_CC` ＋ 零新下載重用既封存 `TXO` `VT_QLIKE_CC_IV`、`VT_VMX_IV`；Bonferroni `98.75%` CI ＋ Ledoit–Wolf `p_lw < 0.0125`，並鎖定 `free_endogenous_pass`/`txo_only_pass` 旗標與 `DIAG-IV-VS-FREE`/`DIAG-VS-RV20`/`DIAG-VS-MODEL-V0`）。
   - **方案 B**：純免費內生極簡組 **`FAMILY_SIZE = 2`**（僅 `VT_VMX`、`VT_QLIKE_CC`；Bonferroni `97.50%` CI、`p_lw < 0.025`，完全零讀取 `r06b-v1.0`）。
2. **`R7B-Q2`｜波動縮放規則與遲滯設定**：
   - **方案 A（推薦）**：零人工常數因果 `VB0` 目標 `sigma_target(k)` ＋ 倒數波動連續縮放 `min(1, sigma_target / sigma_hat)` ＋ 現金感知 `10%` 遲滯帶（`delta_w = 0.10`）＋ 對稱股息再投資 ＋ FIFO 延遲管線。
   - **方案 B**：離散雙態防禦開關（`sigma_hat / sigma_target > 1.25` 降至 `50%`、`< 1.05` 恢復 `100%`；`50%` 態漂移遲滯帶 `0.10`，初始狀態由 `2018-12-28` 決定）。
3. **`R7B-Q3`｜主帳本資金、交易單位與台灣費率口徑（`C1` 審計翻轉推薦）**：
   - **方案 A（推薦，`C1` 審計修訂）**：**`5,000,000 TWD` × `1,000` 股台灣原生整張**（`2019–2024` `09:00` 開盤集合競價 100% 歷史合規，1 張佔 1.5%–3.9% NAV）＋ 全額法定手續費 `max(20, floor(N * 0.001425))` ＋ `10 bps` 滑價 ＋ `0.1%` 賣稅 ＋ 6 年連續複利（`1,458` 日）＋ 應計股息；同步必報 `1,000,000 TWD` × `1` 股風格化開盤代理與 `100,000 TWD` `M4B` 逐折重置對照。
   - **方案 B**：以 `1,000,000 TWD` × `1` 股風格化開盤代理（明確標註非歷史 09:00 零股撮合）為主口徑，並將 `5,000,000 TWD` 原生整張同向存活列為強制附帶條件。
   - **方案 C**：純沿用 `M4B` 歷史口徑（`100,000 TWD`、固定 `20 TWD` 手續費、逐折 1 年重置）為主口徑，將法定費率與 6 年連續複利降為補充診斷。
4. **`R7B-Q4`｜主確認成功門檻定位（`C4`、`C5`、`M6` 修訂）**：
   - **方案 A（推薦）**：6 項聯立嚴格門檻（`ΔSharpe >= +0.05`、非分層 Bonf CI `> 0` 且 Ledoit–Wolf `p_lw < 0.05/FAMILY_SIZE`、活躍年穩健＋`min_lofo > 0`＋無災難年、`MaxDD` 壓低 `>= 3 pp` 且 `<= B4_STATIC_MATCHED`、`double 2×` 與 `extra_delay` 存活）＋ 零漏洞硬停損（`0/4` 即結案選項 C）。
   - **方案 B**：防禦保命定位（允許 `ΔSharpe >= 0`、非分層 Bonf CI 下界 `> -0.05`、`min_lofo >= -0.05`，但要求 `MaxDD` 比 `B1` 低 `>= 5 pp` 且 `Calmar > Calmar(B4_STATIC_MATCHED)`，並維持 `double 2×` 與 `extra_delay` 存活門檻）。
