# R07 實驗設計草案：內生模型重設與 0050 多／盤／空三態基準（v1.1-draft · 獨立審查修訂版）

- **日期**：2026-12-11（台北）
- **版本歷程**：`v1.0-draft` → 經唯讀對抗式稽核（[r07-design-review.md](r07-design-review.md)）指出 **4 項 Critical**、**3 項 Moderate** 與 **3 項 Minor** 缺口 → 全數修訂為本版 **`v1.1-draft`**（進入 **`READY_FOR_OWNER_IMPLEMENTATION_GATE`**；目前尚未撰寫 `scripts/r07_*.py`、未下載任何外部資料、未執行 R07 訓練或回測）。
- **前置依據**：[ADR-032](../decisions/ADR-032.md) · [ADR-033](../decisions/ADR-033.md) · [ADR-035](../decisions/ADR-035.md) · [ADR-037](../decisions/ADR-037.md) · [ADR-038](../decisions/ADR-038.md) · [r06-handoff.md](r06-handoff.md)
- **證據層級與不變項**：`evidence_tier = CRE_DEVELOPMENT_ONLY` · `strict_pit_certified = False` · `new_strict_pit_observations = 0`；原 `config/r04a/dataset-admission-matrix.csv` 不變（SHA-256 `9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066`）；凍結之 `scripts/r04_cre.py`、`scripts/r04_stage_b.py`、`scripts/r05_downside.py`、`scripts/r06_incremental.py` 不變；`Model-v0`（`m4b-baseline`）與 `P2 = AUDIT_ONLY` 不變；`r06b_authorized = False`；`e09_holdout_untouched = True`；受保護主線 `31b525a` 不變。

---

## 1. 研究動機、已定位內生盲點與核心假說

R04 Stage B（`0/7`）、R05（`0/6`）與 R06 Core（`0/4`）雖排除了單靠收盤價線性動能或共線 `TAIEX` 收盤預測短線 5–20 日報酬的方向，但唯讀檢討已凍結之 R04–R06 產物揭露了五項必須在抓取外部資料（如 `R06-B` `BFI82U`）之前先修正的**內生盲點**：

1. **已證實存在但被漏列的波動持續性**：R06 補充對照 `DIAG-V-PRICE-VS-MEAN`（純價格 `VMX` vs `VB0`）於 `CRE_LONG_6F` 經濟域達 **`+0.117869`**、Bonferroni 98.75% CI **`[+0.021289, +0.253518]`**、`6/6` 折全正、min LOFO `+0.082978`，證實 20 日風險狀態具結構性可預測性。
2. **訓練損失與評估指標錯配**：R04–R06 所有變異數／半變異數模型均以乘性 **QLIKE** 評估，卻以原始變異數尺度的**未加權 RSS（OLS/NNLS）**訓練，使危機極端值取得數百倍平方權重而扭曲斜率；R05 D1 亦直接以高度右偏原始 `RV` 輸入羅吉斯回歸導致機率飽和與 `ECE` 惡化。
3. **無衰減擴張視窗的結構漂移**：2015–2024 年間 `0050` 因成分集中度提高而出現結構性波動上移（`VMX` 校準比 `1.3009`、`SM_MULTI` `1.3422`，系統性低估風險約 30%），在非對稱 QLIKE 與跨年基底率漂移下形成拖累。
4. **已核准 `CRE-Price` OHLC 資訊大量閒置與除息雜訊**：`ADR-032` 已核准 `open/high/low/close`，但 R04–R06 僅用 `close`；閒置了統計效率更高且**100% 免疫隔夜除息跳空**的盤中區間波動估計量（Rogers-Satchell）與盤中報酬拆解。
5. **跨折池化診斷失真與三態目標缺位**：R04–R06 以 6 折合併池化計算 `Spearman IC`，造成 `VMX`（池化 `+0.4754` vs. 折內均值 `−0.0892`）與 `RM60`（池化 `−0.1291` vs. 折內均值 `+0.2466`、`6/6` 折正）的辛普森悖論；同時尚未建立**無過去標籤重疊**（修正早期 M3B `15/20` 日重疊缺陷）之 `0050` **`BULL / FLAT / BEAR`** 狀態預測基準。

**R07 核心假說**：在不增加任何外部資料下載、嚴守 `ADR-032`（`CRE-1..CRE-7` 與 `P0/P1` OHLC 白名單）且以 **4 項完全正交、無混淆之純邊際比較**（`FAMILY_SIZE = 4`）管制下：
- **假說 V**：(V1) 僅將波動模型改為對數鏈結直接最小化 QLIKE 凸優化（`QLIKE_HAR_CC` vs `VMX`，零新特徵），以及 (V2) 在此之上進一步換用**100% 免疫隔夜除息跳空**之 Rogers-Satchell 盤中區間波動與固定半衰期指數衰減視窗（`QLIKE_HAR_RS_DECAY` vs `QLIKE_HAR_CC`），能否帶來穩健的 `H20 economic_open_risk` QLIKE 改善？
- **假說 R**：在純未來開盤至開盤的 `H20` 經濟報酬三態標籤（`BULL / FLAT / BEAR`）上，結合中長線趨勢、回撤、盤中區間波動、短長波動突破比與盤中動能之低自由度 L2 多類 Softmax 回歸，在 (R1) 無衰減擴張（vs `RB_FREQ`）與 (R2) 固定指數衰減（vs `RB_FREQ_DECAY`，消除純先驗衰減混淆）下，能否顯著提升多類 Brier Skill？

---

## 2. 資料基線、決策時鐘、暖身與契約邊界

- **資料來源（零外部下載）**：完全沿用本機已簽章之 `0050-cre-long-2015-2024`（`2015-05-04..2024-12-31`，2,364 日）與 `0050-m3b-v1`（`2018-01-02..2024-12-31`，1,705 日），執行前強制呼叫 `verify_sha256sums`、`verify_frozen_admission_matrix()` 及 `evaluate_subset`（`CRE-1..CRE-7` 機械驗收，fail-closed）。
- **評估計畫與折次（與 R04–R06 一致）**：
  - 主評估集：**`CRE_LONG_6F`**（2015-05-04 起訓練，2019–2024 六個年度驗證折；`H20` 驗證樣本 `n = 1,332`）。
  - 連續性對照集：**`LEGACY_CORE_4F`**（2018-01-02 起訓練，2021–2024 四個年度驗證折；`H20` 驗證樣本 `n = 887`）。
- **決策時鐘與暖身（與精確訓練窗數）**：
  - 固定 **`DC1`（18:00 Asia/Taipei）**。
  - **軌道 V 暖身 `WARMUP_V = 60`**：與 R04 Stage B `VMX` 訓練／驗證集 100% 逐日對齊（`CRE_LONG_6F` 訓練成熟數 `[825, 1067, 1312, 1556, 1802, 2041]`、驗證 `n = 1,332`；`LEGACY_CORE_4F` 訓練 `[653, 897, 1143, 1382]`、驗證 `n = 887`）。
  - **軌道 R 暖身 `WARMUP_R = 120`**：支援 120 日中長線趨勢構念且嚴禁向 `train_start` 之前回借；實測核對之成熟訓練數為 `CRE_LONG_6F` `[765, 1007, 1252, 1496, 1742, 1981]`、`LEGACY_CORE_4F` `[593, 837, 1083, 1322]`，驗證集與軌道 V 完全相同（`n = 1,332` / `887`）。
- **折界清除與成熟判定**：沿用 `scripts/r04_stage_b.py` `_build_fold_masks` 口徑——所有 `H20` 目標採 `entry_date = dates[i + 1]`、`exit_date = dates[i + 21]`、`observation_end_ts = local_at(exit_date, "09:00")`，訓練折強制滿足 `exit_date < val_begin` 且經濟域通過 `economic_label_mature(observation_end_ts, event_avails, DC1(last_train_session))`。
- **特徵白名單（嚴守 `ADR-032 CRE-4/CRE-5`）**：**僅限未還原 `P0/P1` 之 `open, high, low, close`**。嚴禁 `volume`、`P2` 與任何股息預測特徵；`C3` 現金股息僅用於事後經濟標籤與折界成熟判定，並於補充診斷固定輸出**20 日與 60 日雙重除息窗敏感度分析**。

---

## 3. 因果特徵、指數衰減權重與確定性模型規格

### 3.1 嚴格因果 OHLC 構念（全由 $\le i$ 之 `O, H, L, C` 推導）

令 $O_s, H_s, L_s, C_s$ 為第 $s$ 日 `P0/P1` 價格（`CRE-3` 保證 $0 < L_s \le \min(O_s, C_s) \le \max(O_s, C_s) \le H_s$），$\epsilon = 10^{-12}$：

1. **收盤日平方報酬（延續 R04，供 `VMX` 與 `QLIKE_HAR_CC` 隔離對照）**：
   $$r_s = \frac{C_s}{C_{s-1}} - 1, \qquad RV_L(i) = \frac{1}{L}\sum_{k=0}^{L-1} r_{i-k}^2 \quad (L \in \{5, 20, 60\})$$
2. **Rogers-Satchell 盤中區間變異數（無飄移假設、嚴格 $\ge 0$、100% 免疫隔夜除息跳空）**：
   $$rs_s = \ln\!\left(\frac{H_s}{C_s}\right)\ln\!\left(\frac{H_s}{O_s}\right) + \ln\!\left(\frac{L_s}{C_s}\right)\ln\!\left(\frac{L_s}{O_s}\right) \ge 0, \qquad RS_L(i) = \frac{1}{L}\sum_{k=0}^{L-1} rs_{i-k} \quad (L \in \{5, 20, 60\})$$
3. **隔夜跳空平方變異數（僅納入補充消融 `QLIKE_HAR_OHLC_*`，因未還原 `P0/P1` 下隔夜除息會使單日 $og_s$ 暴增 25×–40×，經審查 `M1` 不放入主候選 `R7-V2` 以防重演 R06 除息假象）**：
   $$og_s = \left(\ln\frac{O_s}{C_{s-1}}\right)^2, \qquad OG_{20}(i) = \frac{1}{20}\sum_{k=0}^{19} og_{i-k}$$
4. **軌道 R 五項低自由度 `BULL / FLAT / BEAR` 構念（$d = 5$，`idx >= 120`）**：
   - `TREND_120(i)` $= \dfrac{C_i}{\frac{1}{120}\sum_{k=0}^{119} C_{i-k}} - 1$（中長線趨勢偏離）
   - `DD_60(i)` $= \dfrac{C_i}{\max_{k=0..59} C_{i-k}} - 1 \le 0$（60 日滾動高點回撤）
   - `LOG_RS20(i)` $= \frac{1}{2}\ln(RS_{20}(i) + \epsilon)$（對數 20 日盤中波動水準，免疫除息）
   - `VOL_RATIO_5_60(i)` $= \frac{1}{2}\ln\!\left(\dfrac{RS_5(i) + \epsilon}{RS_{60}(i) + \epsilon}\right)$（短長盤中波動突破比，免疫除息）
   - `INTRADAY_20(i)` $= \sum_{k=0}^{19}\ln\!\left(\dfrac{C_{i-k}}{O_{i-k}}\right)$（20 日累積盤中對數報酬，免疫除息）

### 3.2 因果指數衰減樣本權重（外折與內折嚴格隔離截止點，`C4` 修訂）

對**任一擬合折**（外折或 CV 內折），令 `fit_cutoff_idx` 為嚴格小於該擬合折驗證起點 `fit_val_begin` 之最後一個交易日索引（即 `fit_cutoff_idx = max(i for i, d in enumerate(dates) if train_start <= d < fit_val_begin)`；**內折嚴禁使用外折 `cutoff_idx`**）。對該擬合折內每個已成熟樣本 `idx`：
$$\tilde{\omega}_{\text{idx}} = \begin{cases} 1.0 & \text{無衰減擴張模型（unweighted）} \\ 2^{-(\text{fit\_cutoff\_idx} - \text{idx}) / H_{\text{decay}}} & \text{指數衰減模型，預鎖固定 } H_{\text{decay}} = 504 \text{ 交易日（約 2 年）} \end{cases}$$
歸一化 $\omega_{\text{idx}} = \tilde{\omega}_{\text{idx}} / \sum_{j \in \text{fit}} \tilde{\omega}_j$（$\sum \omega_j = 1$），並記錄有效樣本數 $N_{\text{eff}} = 1 / \sum_{j \in \text{fit}} \omega_j^2$。該擬合折之特徵標準化強制使用同組歸一化權重 $\mu_f = \sum \omega_j x_{j,f}$、$\sigma_f = \sqrt{\sum \omega_j (x_{j,f} - \mu_f)^2}$（`scale_f = sigma_f if sigma_f > 1e-12 else 1.0`），驗證折嚴格沿用該擬合折 $(\mu_f, \text{scale}_f)$。

### 3.3 軌道 V：直接最小化 QLIKE 之對數鏈結全域凸模型（`QLIKE-GLM`，`C3` 修訂）

- **目標**：`H20` `economic_open_risk`（主）與 `open_risk`（`PRICE_CONTROL`），`PRED_FLOOR = 1e-8`、`TARGET_FLOOR = 1e-12`、單調 `qlike_loss_monotonic`（與 R04 Stage B 完全一致，經核對真實樣本 `min(actual) = 2.374e-05 >> 1e-12`）。
- **損失、精確梯度／Hessian 與無截斷凸優化規格（純 Python 確定性求解）**：
  令 $y_{\text{eff}, j} = \max(y_j, 10^{-12})$、線性預測子 $\eta_j = b + w^T z_j$、$\hat{v}_j = e^{\eta_j}$，最小化帶比例 L2 正則之加權平均 QLIKE（**截距 $b$ 不懲罰**）：
  $$J_V(w, b) = \sum_{j=1}^N \omega_j \Big(y_{\text{eff}, j} e^{-\eta_j} + \eta_j - \ln y_{\text{eff}, j} - 1\Big) + \frac{\alpha}{2}\|w\|_2^2$$
  令 $r_j = y_{\text{eff}, j} e^{-\eta_j} > 0$，精確解析梯度與 Hessian 為：
  $$g_w = \sum_{j=1}^N \omega_j (1 - r_j) z_j + \alpha w, \qquad g_b = \sum_{j=1}^N \omega_j (1 - r_j)$$
  $$H_{ww} = \sum_{j=1}^N \omega_j r_j z_j z_j^T + \alpha I_d, \qquad H_{wb} = \sum_{j=1}^N \omega_j r_j z_j, \qquad H_{bb} = \sum_{j=1}^N \omega_j r_j$$
  - **禁止目標內截斷 $\eta$（`C3` 修正）**：為維持 $J_V$ 全域 $C^\infty$ 嚴格凸性與梯度一致性，**嚴禁在 $J_V, g, H$ 內截斷 $\eta_j$**。於 Armijo 回溯試算中，若任一樣本出現 $|\eta_j| > 500.0$ 或 `not math.isfinite(obj_try)`，直接令 `obj_try = math.inf` 強制拒絕該步長並折半縮減，徹底杜絕 `math.exp` 溢位與虛假接受。
  - **求解器收斂與防護（對齊 `scripts/r05_downside.py` L272–296）**：起始點 $w_0 = 0,\; b_0 = \ln(\max(\sum \omega_j y_{\text{eff}, j}, 10^{-8}))$；僅於 `_solve_linear_system` 奇異時對 Hessian 對角加備援 jitter `1e-8`；若牛頓步非下降方向（`slope >= 0`）改走最速下降 `-grad`；Armijo 回溯參數 $c_1 = 10^{-4}$、步長折半至 `step_size >= 1e-12`（並附 float64 近最優 ULP 容忍 `obj_try <= obj + 1e-15 * (1 + abs(obj))`）；停止準則 `max_iter = 100` 且 $\|g\|_\infty \le 10^{-10}$（未收斂即 fail-closed 拋出 `RuntimeError`）；預測時若任一驗證點 $|\eta| > 500.0$ 亦 fail-closed 報錯，否則輸出 $\max(\exp(\eta), 10^{-8})$。
  - **嚴格淨化擴張 5 區塊／4 內折 CV**：依 `cuts = [(k * n_outer) // 5 for k in range(6)]` 切分外折已成熟 `train_idxs`，4 擴張內折嚴格執行 `idx < inner_val[0]`、`exit_date < inner_val_begin`、`economic_label_mature(..., inner_cutoff)`、以 **`inner_cutoff_idx`** 計算內折歸一化權重 $\omega$ 與內折獨立加權標準化；候選 $\alpha \in [4.0, 1.0, 0.25, 0.05]$（對應約 80%、50%、20%、4.8% 收縮），降冪遍歷取 4 內折**未加權**總 `qlike_loss_monotonic`（含 `math.isfinite` 檢查）最低者，嚴格 `<` 更新（平手選較大 $\alpha$）；若任一內折 `len(inner_train_k) < 60 or len(inner_val_k) < 20`，決定性退回 $\alpha = 0.25$ 並記錄 `used_fallback = True`。
- **基準與候選模型**：
  - `VMX`：R04 原版 `[1, RV5, RV20, RV60]`（採 `r06_incremental.fit_nnls_scaled_r06` + `qlike_loss_monotonic`，單元測試強制驗證與凍結 R04 Stage B `VMX` 數值等價 $\le 10^{-12}$）。
  - **`QLIKE_HAR_CC`**：`QLIKE-GLM` on `[\ln(RV5+\epsilon), \ln(RV20+\epsilon), \ln(RV60+\epsilon)]`，**無衰減擴張**（純粹隔離損失函數與對數尺度修正，零新特徵）。
  - **`QLIKE_HAR_RS_DECAY`（推薦 `R7-V2` 主候選，`M1` 修訂）**：`QLIKE-GLM` on `[\ln(RS5+\epsilon), \ln(RS20+\epsilon), \ln(RS60+\epsilon)]`，**指數衰減 $H_{\text{decay}} = 504$**（100% 免疫隔夜除息跳空之純盤中區間波動＋衰減升級）。
  - *補充拆解模型（`SUPPLEMENTARY_DIAGNOSTIC`）*：`VB0`（擴張均值）、`QLIKE_HAR_RS_EXP`（純 RS 無衰減）、`QLIKE_HAR_CC_DECAY`（純收盤加衰減）、`QLIKE_HAR_OHLC_EXP`（RS + `LOG_OG20` 無衰減）、`QLIKE_HAR_OHLC_DECAY`（RS + `LOG_OG20` 加衰減，同步記錄各折 `LOG_OG20` 擬合斜率）。

### 3.4 軌道 R：無過去重疊之 `H20` `BULL / FLAT / BEAR` 三態預測（`C4`、`m1`、`m3` 修訂）

- **主目標定義（`T_REGIME_H20` 經濟域主目標、`T_REGIME_H20_PRICE` 純價格對照）**：
  基於純未來 `H20` 開盤至開盤總報酬 $R_{20}(i) = \text{T2-X-ER}(i)$（**零過去視窗重疊**）：
  $$y^{\text{R}}_i = \begin{cases} \text{BULL} & \text{if } R_{20}(i) > +0.02 \\ \text{BEAR} & \text{if } R_{20}(i) < -0.02 \\ \text{FLAT} & \text{if } -0.02 \le R_{20}(i) \le +0.02 \end{cases}$$
  - **類別順序與已核對驗證集分布（由本機凍結 `stage-b-predictions.csv.gz` 唯讀實測確認）**：
    - `CLASSES = ("FLAT", "BEAR", "BULL")`（沿用 `scripts/m3b_model.py`）。
    - `CRE_LONG_6F` 經濟域（`n = 1,332`）：**BULL `614`（46.1%）、FLAT `389`（29.2%）、BEAR `329`（24.7%）**；各年折分布為 2019（154/32/35）、2020（133/48/43）、2021（78/97/48）、2022（47/50/128）、2023（76/104/38）、2024（126/58/37）。
    - `LEGACY_CORE_4F` 經濟域（`n = 887`）：**BULL `327`（36.9%）、FLAT `309`（34.8%）、BEAR `251`（28.3%）**。
    - 已知單類最長空窗達 **107 個連續交易日**（2023-09-06..2024-03-19 連 107 日無 `BEAR`），此實測直接驅動下述內折缺類防護規則。
  - **補充波動縮放中性帶標籤（`T_REGIME_H20_VOLBAND`，非確認診斷，`M2` 鎖定）**：令 $b_i = 0.5\sqrt{20\cdot RV_{60}(i)}$，嚴格 $R_{20}(i) > +b_i$ 為 `BULL`、$R_{20}(i) < -b_i$ 為 `BEAR`、$[-b_i, +b_i]$ 為 `FLAT`；於此標籤上重新獨立擬合軌道 R 各模型（含完整內折 CV 與缺類退回），並揭露 $RV_{60}$ 涵蓋 60 日內除息跳空之影響。
- **確定性 L2 多類 Softmax 規格（固定參考截距 $b_0 \equiv 0$）**：
  參數為三組斜率 $w_0, w_1, w_2 \in \mathbb{R}^5$ 與兩組自由截距 $b_1, b_2 \in \mathbb{R}$（固定 $b_0 \equiv 0$ 消除位移奇異性，自由參數 $3d + 2 = 17$）：
  $$J_R(W, b_1, b_2) = -\sum_{j=1}^N \omega_j \ln p_{j, y_j} + \frac{\alpha}{2}\sum_{c=0}^2 \|w_c\|_2^2$$
  - 於 L2 最優零和子空間（$\sum_c w_c = 0$）上，三類均勻分布下 $\text{diag}(p) - pp^T$ 之有效特徵值為 $1/3 \approx 0.333$（`m1` 修訂），故候選 $\alpha \in [1.0, 0.25, 0.05, 0.01]$ 分別對應約 **75%、43%、13%、2.9%** 收縮。
  - 起始點 $w_c = 0,\; b_1 = \ln(\pi_1/\pi_0),\; b_2 = \ln(\pi_2/\pi_0)$（$\pi_c$ 經 `[1e-6, 1-1e-6]` 裁切歸一化）；同軌道 V 之阻尼 Newton-Raphson + Armijo 回溯（$c_1 = 10^{-4}$、ULP 容忍、奇異時 `1e-8` 備援 jitter、`max_iter = 100`、$\|g\|_\infty \le 10^{-10}$）；所有輸出機率（含 Softmax、內折 CV NLL、`RB_FREQ`、`RB_FREQ_DECAY`）統一裁切至 `[1e-6, 1-1e-6]` 後歸一化。
  - **外折 vs. 內折缺類分層處理（`C4` 關鍵修訂）**：
    - **外折訓練集**：若任一類樣本數為 `0`（`len(set(train_y)) < 3`），強制 fail-closed 拋出 `ValueError`。
    - **淨化擴張 5 區塊／4 內折 CV**：依 `cuts = [(k * n_outer) // 5 for k in range(6)]`、`inner_cutoff_idx` 與成熟清除建折；因 `WARMUP_R = 120` 下首折 `inner_train_1` 僅 `132`（`CRE_LONG_6F`）／`97`（`LEGACY_CORE_4F`）筆且歷史存在連 107 日缺類窗，若任一內折滿足 `len(inner_train_k) < 60 or len(inner_val_k) < 20 or min_class_count(inner_train_k) < 3`，決定性退回固定 $\alpha = 0.25$ 並於 `r07-summary.json` 記錄 `used_fallback = True` 及 `fallback_reason`。否則降冪遍歷 $\alpha \in [1.0, 0.25, 0.05, 0.01]$，取 4 內折未加權總多類 NLL 最低者（平手選較大 $\alpha$）。
- **基準與候選模型**：
  - `RB_FREQ`：外折無衰減訓練類別頻率（`R7-R1` 控制基準）。
  - `RB_FREQ_DECAY`：外折指數衰減（$H_{\text{decay}}=504$）訓練類別頻率（`R7-R2` 控制基準，`C1` 修訂）。
  - **`REGIME_SOFTMAX_EXP`**：5 項 OHLC 構念之無衰減多類 Softmax。
  - **`REGIME_SOFTMAX_DECAY`**：5 項 OHLC 構念之指數衰減（$H_{\text{decay}}=504$）多類 Softmax。
- **評估指標（`m2` 鎖定）**：多類 Brier Score $\text{MBS}_j = \sum_{c=0}^2 (p_{j,c} - \mathbb{I}(y_j=c))^2 \in [0, 2]$；跨折池化、單折、LOFO 與 $O(1)$ 前綴和區塊重抽統一採比值公式 $\text{MBSS} = 1 - \sum \text{MBS}_{\text{cand}} / \sum \text{MBS}_{\text{ctrl}}$（若分母 $\le 0$ 傳回 `0.0`），點估門檻 $\ge 0.02$。

---

## 4. 四項純邊際主確認家族、強制診斷、選配經濟規格與產物清單

### 4.1 主確認家族（`FAMILY_SIZE = 4` · `PRIMARY_CONFIRMATORY` · `CRE_LONG_6F` × 經濟域 × 主區塊 `60`，`C1` & `M1` 修訂）

四項比較均為**完全正交、零重複歸因**之純邊際檢定（`B = 5,000`、`seed = 20261209`、雙側 Bonferroni **`98.75%`** CI 分位 `0.00625 / 0.99375`、敏感度區塊 `40 / 80`）：

| 比較 ID | 軌道與目標 | 候選模型 vs 正交控制基準 | 隔離檢驗機制 | 評估指標 | 點估門檻 |
| --- | --- | --- | --- | --- | ---: |
| `R7-V1` | V · H20 `economic_open_risk`（`n=1,332`） | `QLIKE_HAR_CC` vs `VMX` | 純損失函數（QLIKE-GLM）＋對數變換（零新特徵） | 平均配對 QLIKE 改善 | $\ge 0.01$ |
| `R7-V2` | V · H20 `economic_open_risk`（`n=1,332`） | `QLIKE_HAR_RS_DECAY` vs `QLIKE_HAR_CC` | 純免疫除息 RS 盤中區間波動＋指數衰減邊際增益 | 平均配對 QLIKE 改善 | $\ge 0.01$ |
| `R7-R1` | R · H20 `T_REGIME_H20`（`n=1,332`） | `REGIME_SOFTMAX_EXP` vs `RB_FREQ` | 無衰減 5 項 OHLC 構念三態預測邊際增益 | 相對多類 Brier Skill | $\ge 0.02$ |
| `R7-R2` | R · H20 `T_REGIME_H20`（`n=1,332`） | `REGIME_SOFTMAX_DECAY` vs `RB_FREQ_DECAY` | 固定衰減先驗下 5 項 OHLC 構念純特徵邊際增益 | 相對多類 Brier Skill | $\ge 0.02$ |

- **四項全成立正式通過準則**：(1) 點估 $\ge$ 門檻；(2) Bonferroni `98.75%` 下界 $> 0$；(3) 至少 `75%` 驗證折為正（`>= 5/6` 或 `>= 3/4`）；(4) 全部 LOFO 最小估計值 $> 0$。另單獨報導 `bonf_low >= threshold`。
- **分層隔離**：僅 `CRE_LONG_6F` × `economic` × 主區塊 `60` 之上述 4 項計入 `any_primary_formal_pass`。`PRICE_CONTROL`、`CONTINUITY_CONTROL`、`CONTINUITY_PRICE_CONTROL` 與所有補充診斷一律隔離不計入正式通過。

### 4.2 強制補充診斷（`SUPPLEMENTARY_DIAGNOSTIC`，`M1` & `M2` 修訂）

1. **折內（Within-Fold）vs. 池化雙軌診斷（修正 Blind Spot #1）**：
   - 所有軌道 V 模型強制同時輸出**每折獨立 `Spearman IC`、各折平均 IC（`mean_fold_ic`）、每折校準比（`fold_cal_ratio`）**與池化指標。
   - 軌道 R 強制輸出各折與總計之 Multiclass Log-Loss、Balanced Accuracy、Macro-F1、三類個別 Precision／Recall／F1／10 箱 One-vs-Rest ECE（採 `r05_downside.ece_10bin`）與宏平均 OVR ECE；分類決策採 `m3b_model.classify`（`TIE_TOLERANCE = 1e-12`，平手優先順序 `FLAT > BEAR > BULL`），零分母規則鎖定為 `precision = None`（當 `predicted == 0`）、`f1 = 0.0`（當 `tp == 0`）。
2. **完整歸因消融＋20 日／60 日雙重除息窗敏感度**：
   - 軌道 V 補充輸出：`QLIKE_HAR_RS_DECAY vs VMX`、`QLIKE_HAR_RS_DECAY vs VB0`、`QLIKE_HAR_RS_EXP vs QLIKE_HAR_CC`（純 RS）、`QLIKE_HAR_CC_DECAY vs QLIKE_HAR_CC`（純衰減）、`QLIKE_HAR_OHLC_DECAY vs QLIKE_HAR_RS_DECAY`（`LOG_OG20` 邊際效果與各折擬合斜率）。
   - 軌道 R 補充輸出：`REGIME_SOFTMAX_DECAY vs RB_FREQ`、`RB_FREQ_DECAY vs RB_FREQ`、`REGIME_SOFTMAX_DECAY vs REGIME_SOFTMAX_EXP` 及 `T_REGIME_H20_VOLBAND` 敏感度結果。
   - 針對 Track V 與 Track R 同時報導**過去 20 日內含／不含除息日**（`range(idx-19, idx+1)`）與**過去 60 日內含／不含除息日**（`range(idx-59, idx+1)`）之雙重誤差拆解。
3. **R05 D1 對數化檢核補充診斷（`DIAG-D1-LOG-*`，`M2` 鎖定）**：
   - 完全沿用 `r05_downside.compute_d1_targets`（`H5 T3-X-ER`、`obs_end_date = dates[i + 5]`、`13:30+08:00`、`WARMUP = 60`、`CRE_LONG_6F n = 1,428`、`LEGACY_CORE_4F n = 951`、重抽 `block = 20` 敏感度 `10 / 40`）與同款 `r05_downside.fit_logistic_l2(..., lam=1.0)` 求解器，比較 **`DIAG-D1-LOG-RV20`**（`[\ln(RV20+\epsilon)]`，純對數變換隔離）與 **`DIAG-D1-LOG-RS`**（`[\ln(RS20+\epsilon), DD_60]`）相對於 `DB0` 及原 R05 `LR_RV20` 之 Brier Skill、ROC-AUC 與 ECE。

### 4.3 選配：零調參三態經濟影子診斷完整規格（僅當 Owner 於 `R7-Q4` 改選方案 B 時啟用，`C2` 修訂）

依對抗式稽核 `C2` 建議，**本版將 `R7-Q4` 預設改為方案 A（嚴格拆分 R07A 純預測力驗證與 R07B 後續經濟模擬）**，延續 R04–R06「先驗證預測力、後做組合映射」之嚴格隔離原則。若 Owner 仍希望於 R07 同步檢視零調參經濟影子表現（選 `R7-Q4-B`），強制依下述完整鎖定規格實作，禁止任何事後微調：
- **專用整股目標權重帳本（取代僅支援 0%/100% 二元切換之 `scripts/m4b_ledger.py`）**：新建整股權重模擬引擎＋獨立逐日對帳器（附手算合成單元測試）；起始資金 `TWD 100,000`、現金利率 `0%`、賣出證交稅 `0.1%`、單筆手續費 `TWD 20`、三種情境（基本 `0.1%` 滑價 `delay=1`、雙倍摩擦 `0.2%` 滑價＋`TWD 40` 手續費 `delay=1`、延遲壓力 `0.1%` 滑價 `delay=2` 開盤）；股息採 T2 發放日收盤入帳並於除息日至發放日間顯式列計應收股息於 NAV。
- **全模型透明列報與固定狀態機**：同時對所有 Track V 模型（`VMX`、`QLIKE_HAR_CC`、`QLIKE_HAR_RS_DECAY`、`QLIKE_HAR_OHLC_DECAY`）各自產出結果（禁止事後挑最佳者）；門檻 $q_{75,\text{train}}$ 鎖定為該外折成熟訓練集擬合值 $\hat{v}_{\text{train}}$ 之無加權線性第 75 百分位（`_quantile`）；原始狀態 `BULL`（`TREND_120 > 0` 且 $\hat{v}_t \le q_{75}$）→ 100% `0050`、`BEAR`（`TREND_120 <= 0` 且 $\hat{v}_t > q_{75}$）→ 0% `0050`、其餘 `FLAT` → 50% `0050`；狀態轉換採固定 3 日連續一致確認滯後（$s_t = s_{t-1} = s_{t-2}$，首日採折前因果延續狀態）；`FLAT` 期間採「狀態切換＋`|w - 0.50| >= 0.10` 漂移死區」再平衡、開盤按 `nav_open = cash + shares * open` 無條件捨去至整股並防護微額賣出導致現金轉負。
- **完整交易日曆與對照基準**：涵蓋 `2019-01-02..2024-12-31` 全 `1,458` 交易日（不截斷 12 月），同時報導「逐年重置」與「六年連續滾動」NAV、年化係數 `252`（零分母輸出 `None`），對照同日曆且排除 `idx < 120` 暖身段之 `B0`（現金）、`B1`（買進持有）、`B4`（訓練曝險配對被動基準）與 `Model-v0`（5 日 ±2% 規則 `0050`/現金）。

### 4.4 預期輸出產物、資料結構與強制驗證清單（`M3` 修訂）

核准實作後，`scripts/r07_endogenous.py` 產出下列 **6 份標準產物**（全數標註 `evidence_tier=CRE_DEVELOPMENT_ONLY`、`strict_pit_certified=False`，`.gz` 鎖定 `mtime=0, compresslevel=2`）：
1. `r07-primary-comparisons.csv`（4 項主確認比較與全對照層之點估、95% CI、Bonferroni `98.75%` CI、敏感度區塊 `40/80`、正折數、min LOFO 與門檻判定）
2. `r07-fold-breakdown.csv`（每折訓練／驗證樣本數、有效樣本數 $N_{\text{eff}}$、各折指標、選出之 $\alpha^*$、`used_fallback`、`fallback_reason`、牛頓迭代次數與最終 $\|g\|_\infty$）
3. `r07-decision-diagnostics.csv`（同時含折內均值 `mean_fold_ic`、各折 IC 序列、折內校準比、池化指標，及軌道 R 類別 Precision／Recall／F1／Balanced Accuracy／Macro-F1／OVR-ECE）
4. `r07-track-v-predictions.csv.gz`（軌道 V 標量預測、實際變異數與單筆 QLIKE 損失）
5. `r07-track-r-predictions.csv.gz`（軌道 R 三類機率 `p_flat, p_bear, p_bull`、`predicted_class`、`actual_class`、`mbs_loss`、`nll_loss`）
6. `r07-summary.json`（含 `CRE-1..CRE-7` 檢核摘要、各折擬合權重（含 `LOG_OG20` 斜率）、`SUPPLEMENTARY_DIAGNOSTIC` 完整消融與 `DIAG-D1-LOG-*`、20 日／60 日除息窗敏感度、`any_primary_formal_pass`、`frozen_dataset_admission_matrix_sha256` 與 `e09_holdout_untouched=true`）

**實作驗收必備項目**：乾淨暫存 clone 離線重建通過 Ruff + pytest（含 `QLIKE-GLM`／Softmax 有限差分梯度與 Hessian／KKT 驗證、`VMX` 與凍結 R04 Stage B 逐筆等價 $\le 10^{-12}$、未來擾動零洩漏測試、極端 $|\eta| > 500$ Armijo 拒絕測試、內折缺類退回 vs. 外折 fail-closed 測試、`CRE-1..CRE-7` 負向邊界測試）＋ `M1A–E10` 全回歸＋兩次獨立重跑逐位元一致（`DIFF_EXIT=0`）＋唯讀獨立結果稽核 `PASS`。

---

## 5. 待 Owner 裁定之四項實作前開放選項（R07 實作核准關卡）

請就下列四項設計選擇確認核准（標註「**推薦**」者為經獨立對抗式稽核修訂後之 `v1.1-draft` 預設值）：

| 裁定編號 | 開放問題 | 建議方案（`v1.1-draft` 預設） | 替代方案與取捨 |
| --- | --- | --- | --- |
| **`R7-Q1`** | `BULL / FLAT / BEAR` 標籤中性帶定義 | **A（推薦）**：固定經濟總報酬區間 `±2%`（已核對 `CRE_LONG_6F` 分布：BULL `46.1%` / FLAT `29.2%` / BEAR `24.7%`；`LEGACY_CORE_4F`：`36.9% / 34.8% / 28.3%`），經濟直覺明確且不與波動率特徵耦合；波動縮放帶列補充診斷。 | **B**：改以因果波動率縮放帶 `±0.5 × sqrt(20 * RV60)` 為主標籤（對齊原協定提案，但高波動期會把 `−3.5%` 下跌歸類為 `FLAT`，且 $RV_{60}$ 含 60 日除息跳空影響）。 |
| **`R7-Q2`** | 除息跳空處置與 `R7-V2` 主候選選擇（是否維持 `ADR-032 CRE-5` 零修改） | **A（推薦，`M1` 修訂）**：維持 `ADR-032 CRE-5` 零修改，且 `R7-V2` 主候選採**100% 免疫隔夜除息跳空**之純 Rogers-Satchell 盤中區間波動＋衰減 **`QLIKE_HAR_RS_DECAY`**（將含 `OG20` 之 `QLIKE_HAR_OHLC_DECAY` 列補充消融並附 20/60 日除息敏感度）。 | **B**：維持 `CRE-5` 不變，但將含 `OG20` 之 `QLIKE_HAR_OHLC_DECAY` 放回 `R7-V2` 主候選（須承受未還原除息日單日 `og_s` 跳升 25×–40× 風險）。<br>**C**：另行修訂 `ADR-032 CRE-5`，允許以過去已確認 `C3` 現金股息還原歷史報酬特徵（需契約修訂與額外審計）。 |
| **`R7-Q3`** | 指數衰減半衰期設計 | **A（推薦）**：預先鎖定單一固定半衰期 $H_{\text{decay}} = 504$ 交易日（約 2 年），零額外超參搜尋（已核對首折 `inner_train_1` 僅 `97–132` 日 `< 252`，內折無法可靠辨識短長半衰期）。 | **B**：將 $H_{\text{decay}} \in \{252, 504, \infty\}$ 納入內折 CV 與 $\alpha$ 聯選（增加內折自由度與首折變異）。 |
| **`R7-Q4`** | 是否於 R07 同步執行零調參三態經濟影子帳本模擬 | **A（推薦，`C2` 修訂）**：**嚴格拆分 R07A（純預測力與三態分類驗證）與 R07B（預測力過關後再另案核准經濟帳本與部位映射）**，延續 R04–R06 紀律並避免在預測力未確認前引入新整股帳本實作負擔。 | **B**：於 R07 同步依 §4.3 完整規格新建整股權重帳本與獨立對帳器，輸出四個 Track V 模型的零調參 `ECONOMIC_SHADOW_DIAGNOSTIC`（含稅、2× 摩擦與 `B1`/`B4`/`Model-v0` 對照）。 |
