# R05 實驗設計草案（v1.1-draft · 獨立審查修訂版）

- **日期**：2026-12-09（台北）
- **版本歷程**：`v1.0-draft` → 經唯讀對抗式稽核（[r05-design-review.md](r05-design-review.md)）指出 3 項 Critical 與 2 項 Moderate 缺口 → 全數修訂為本版 **`v1.1-draft`**（待 Owner 核准後進入 R05 實作）。
- **前置核准**：[ADR-034](../decisions/ADR-034.md)（R04 正式結案；授權交付 R05 設計草案與獨立提案審查）
- **證據層級**：`evidence_tier = CRE_DEVELOPMENT_ONLY` · `strict_pit_certified = False` · 新增 Strict PIT = `0`
- **不變項**：原 `config/r04a/dataset-admission-matrix.csv` 不變；`Model-v0`（`m4b-baseline`）與 `P2 = AUDIT_ONLY` 不變；`r06_authorized = False`；`e09_holdout_untouched = True`；受保護主線 `31b525a` 不變。

---

## 1. 研究問題與承接脈絡

R04 Stage B（[ADR-033](../decisions/ADR-033.md)）證實低自由度純價格線性動能對 20 日報酬無外樣本預測能力（`P-R1..P-R4` MSE skill 全負），而波動／風險模型（`VB20` 與多尺度 NNLS `VMX`）呈現實質排序能力（`IC = 0.475–0.519`、三分位風險比 `1.93x–2.63x`）與正向 QLIKE 點估（`+0.1078`、`+0.0237`），惟未通過嚴格 Bonferroni 區間下界門檻。

依專案 `R01–R10` 研究路線（`../R01-R10-ROADMAP.md`），**R05** 聚焦**純價格下行與尾部風險目標**，檢驗因果價格波動與下側特徵能否穩定預測：
1. **軌道 D1**：5 日可執行經濟下行事件 `T3-X-ER`（既有 Prediction Contract v2.0 契約事件）；
2. **軌道 D2**：20 日持有期連續下側半變異數 `economic_open_semivar`。

---

## 2. 資料基線、決策時鐘與因果防洩漏規則

- **資料集與折次**：
  - 主評估集：**`CRE_LONG_6F`**（`0050-cre-long-2015-2024`，`2015-05-04..2024-12-31`，2,364 日；2015-05 起擴張訓練，2019–2024 六個年度驗證折）。
  - 連續性對照集：**`LEGACY_CORE_4F`**（`0050-m3b-v1`，`2018-01-02..2024-12-31`，1,705 日；2018 起擴張訓練，2021–2024 四個年度驗證折）。
- **決策時鐘與暖身**：固定 **`DC1`（18:00 Asia/Taipei）**；強制共享 `WARMUP_L = 60`（索引 `idx >= 60`，嚴禁向 `2015-05-04` 之前回借）。
- **折界清除與成熟判定（依軌道精確觀察終點）**：
  - **軌道 D1**：`observation_end_ts = date[i + 5] 13:30+08:00`，窗內除息事件僅納入 `entry_date < ex_date <= date[i + 5]`。
  - **軌道 D2**：`observation_end_ts = date[i + 20] 13:30+08:00`，窗內除息事件僅納入 `entry_date < ex_date <= date[i + 20]`（不納入 `date[i + 21]`）。
  - 訓練折強制要求 `observation_end_date < val_begin`（驗證折要求 `observation_end_date < val_end`），且經濟域額外通過 `economic_label_mature(observation_end_ts, event_avails, DC1(last_train_session))`。
- **純 `P0/P1` 特徵白名單（嚴格禁用 `volume`、股息特徵、`P2`）**：
  - $M_{20}(i) = \frac{P_i}{P_{i-20}} - 1$
  - $RV_L(i) = \frac{1}{L}\sum_{k=0}^{L-1} r_{i-k}^2$，$L \in \{5, 20, 60\}$，其中 $r_s = \frac{P_s}{P_{s-1}} - 1$
  - $RV^-_{20}(i) = \frac{1}{20}\sum_{k=0}^{19} \min(r_{i-k}, 0)^2$（20 日實現下側半變異數；與 $RV_{20}$ 同以 $\le i$ 收盤價計算）
  - *右偏特徵設計備註*：為與軌道 D2 `SM_*` 保持對稱並嚴守低自由度比較家族上限，本輪刻意採用線性原始 `RV`（不額外增設 `log(RV)` 變換以免事後膨脹家族）。

---

## 3. 雙軌目標與低自由度模型規格

### 3.1 軌道 D1 — H5 可執行下行事件（`T3-X-ER` 主目標、`T3-X` 純價格對照）

- **目標定義（依 Prediction Contract v2.0 A4 與 `scripts/r03a_windows.py`）**：
  - 於 $i+1$ 開盤進場（$O_{i+1}$），持有五個交易日收盤（$j = i+1, \dots, i+5$），當五日含應收稅前現金股息（`gross_cash`，不扣成本／稅、不再投資）經濟財富最低相對值 $\le -2\%$ 時為 `1`，否則為 `0`：
    $$y^{\text{D1}}_i = \mathbb{I}\!\left(\min_{k=0..4}\left[\frac{C_{i+1+k} + \sum_{s=i+2}^{i+1+k} \text{cash}_s}{O_{i+1}} - 1\right] \le -0.02\right)$$
  - 進場當日（$k=0$）無股息權利（`entry_date < ex_date <= date[i+5]`）；`T3-X` 純價格對照則令 $\text{cash}_s \equiv 0$。
  - **已核對描述性基準發生率**：`CRE_LONG_6F` 合計 `n = 1,428`、事件 `304` 筆（21.3%，各折 5.5%–39.0%）；`LEGACY_CORE_4F` 合計 `n = 951`、事件 `230` 筆（24.2%，各折 11.1%–39.0%）。（註：早期 `S03` 使用 close-anchored `T3` 與 open-anchored `T3-X` 兩口徑，不可未經區分直接混比發生率。）
- **候選模型與確定性優化規格**：
  - `DB0`：擴張訓練集事件發生率 $\bar{y}_{\text{train}}$，裁切至 $[10^{-6}, 1 - 10^{-6}]$。
  - **L2 正則羅吉斯回歸**（純 Python 決定性求解）：
    - 特徵標準化：僅使用當前訓練折計算均值 $\mu_j$ 與母體標準差 $\sigma_j$（`ddof=0`），零標準差防護 `scale_j = sigma_j if sigma_j > 1e-12 else 1.0`，再以相同 $(\mu_j, \text{scale}_j)$ 轉換驗證折。
    - 最小化目標函數（**截距 $b$ 不懲罰**，且 $\lambda = 1.0$ 套用於**加總 NLL 尺度**，即平均 NLL 搭 $\frac{\lambda}{2N}\|w\|_2^2$，與本庫 `scripts/m3b_model.py` 口徑一致）：
      $$J(w, b) = \frac{1}{N}\sum_{i=1}^N \left[\max(\eta_i, 0) - y_i\eta_i + \ln\left(1 + e^{-|\eta_i|}\right)\right] + \frac{\lambda}{2N}\|w\|_2^2, \quad \eta_i = w^T z_i + b,\ \lambda = 1.0$$
    - 求解器：起始值 $w_0 = 0,\ b_0 = \ln\frac{p_0}{1-p_0}$（$p_0 = \text{clip}(\bar{y}_{\text{train}}, 10^{-6}, 1-10^{-6})$），採**阻尼 Newton-Raphson + Armijo 回溯線搜尋**（必要時對 Hessian 對角加極小 jitter `1e-12`），停止準則 `max_iter = 100` 且梯度無窮範數 $\|g\|_\infty \le 10^{-10}$（未收斂則顯式 `RuntimeError` fail-closed）；預測機率裁切至 $[10^{-6}, 1 - 10^{-6}]$。
    - 模型組合：`LR_RV20`（`[RV20]`）、`LR_RVN20`（`[RVN20]`）、`LR_MULTI`（`[RV5, RV20, RV60, RVN20, M20]`）。
- **損失與診斷指標**：
  - 二元 Brier Score：$\text{BS} = \frac{1}{N}\sum_{i=1}^N (\hat{p}_i - y_i)^2 \in [0, 1]$；相對 Brier Skill Score：`BSS = 1 - BS_cand / BS_ctrl`（門檻 $\ge 0.02$），Bootstrap 重抽採全折池化比值 `1 - sum(BS_cand*) / sum(BS_ctrl*)`。
  - 補充診斷：Log-Loss、Mann-Whitney 平均秩 tie-aware ROC-AUC、Spearman IC、$[0,1]$ 等寬 10 箱預期校準誤差（ECE）。

### 3.2 軌道 D2 — H20 連續下側半變異數（`economic_open_semivar` 主目標、`open_semivar` 純價格對照）

- **目標定義**：
  - 延續 R04 Stage B 開盤持有 20 日口徑（$j = i+1$ 為 $C_{i+1}/O_{i+1}-1$ 無當日股息；$j = i+2 \dots i+20$ 為 $(C_j + \text{cash}_j)/C_{j-1}-1$，`open_semivar` 令 $\text{cash}_j \equiv 0$）：
    $$y^{\text{D2}}_i = \frac{1}{20}\sum_{j=i+1}^{i+20} \min(r_j, 0)^2$$
  - **已核對觀察窗數與零值檢查（`observation_end = date[i + 20] 13:30`）**：
    - `CRE_LONG_6F` 驗證合計 **`n = 1,338`** 窗（各折 `222, 225, 224, 226, 219, 222`），訓練與驗證全數窗內 `zero_semivar = 0`（最小值 `1.032e-06`）。
    - `LEGACY_CORE_4F` 驗證合計 **`n = 891`** 窗（各折 `224, 226, 219, 222`），訓練與驗證全數窗內 `zero_semivar = 0`（最小值 `1.032e-06`）。
  - QLIKE 單調保護：定義 $y_{\text{eff}} = \max(y, 10^{-12})$（`TARGET_FLOOR = 1e-12`），`v_eff = max(v_hat, 1e-8)`（`PRED_FLOOR = 1e-8`），確保合成極端測試亦具嚴格單調性且對真實樣本（全數 $\ge 1.032\times 10^{-6}$）零擾動。
- **候選模型（預測下限 `PRED_FLOOR = 1e-8`）**：
  - `SB0`：擴張訓練集平均半變異數 $\max(\bar{y}_{\text{train}}, 10^{-8})$。
  - `SB_RVN20`：20 日下側半變異數持續性基準 $\max(RV^-_{20}(i), 10^{-8})$。
  - `SM_RVN20`：精確全域解 $2^p$ NNLS on `[1, RVN20]`（求解前將斜率特徵正數縮放 $\times 10^4$ 以改善常態方程條件數，並依線性不變性精確還原係數）。
  - `SM_MULTI`：精確全域解 $2^p$ NNLS on `[1, RV5, RV20, RV60, RVN20]`（$2^5 = 32$ 子集，同採 $\times 10^4$ 正數縮放還原，非負係數自動抑制共線性）。
- **損失與診斷指標**：平均配對 QLIKE 改善（`mean(qlike_ctrl - qlike_cand)`，門檻 $\ge 0.01$）；另保存校準比、高／低三分位實際下行風險比，以及診斷表並報 `SM_MULTI vs SB_RVN20` 與 `SM_MULTI vs SB0`（避免劣質基準假性勝出）。

---

## 4. 六項確認比較家族、分層控制與統計門檻（`Family Size = 6`）

### 4.1 主確認家族（`PRIMARY_CONFIRMATORY` · `CRE_LONG_6F` × 經濟域 × 主區塊長度）

| 比較 ID | 軌道與目標 | 候選模型 vs 對照模型 | 評估指標 | 點估門檻 | 主區塊／敏感度 |
| --- | --- | --- | --- | ---: | :---: |
| `R5-D1` | D1 · H5 `T3-X-ER` | `LR_RV20` vs `DB0` | 相對 Brier Skill Score | $\ge 0.02$ | `20`（`10 / 40`） |
| `R5-D2` | D1 · H5 `T3-X-ER` | `LR_RVN20` vs `LR_RV20` | 相對 Brier Skill Score | $\ge 0.02$ | `20`（`10 / 40`） |
| `R5-D3` | D1 · H5 `T3-X-ER` | `LR_MULTI` vs `LR_RV20` | 相對 Brier Skill Score | $\ge 0.02$ | `20`（`10 / 40`） |
| `R5-S1` | D2 · H20 `economic_open_semivar` | `SB_RVN20` vs `SB0` | 平均配對 QLIKE 改善 | $\ge 0.01$ | `60`（`40 / 80`） |
| `R5-S2` | D2 · H20 `economic_open_semivar` | `SM_RVN20` vs `SB_RVN20` | 平均配對 QLIKE 改善 | $\ge 0.01$ | `60`（`40 / 80`） |
| `R5-S3` | D2 · H20 `economic_open_semivar` | `SM_MULTI` vs `SM_RVN20` | 平均配對 QLIKE 改善 | $\ge 0.01$ | `60`（`40 / 80`） |

### 4.2 對照分層隔離與統計推論準則

- **分層隔離**：僅上述 `PRIMARY_CONFIRMATORY` 6 項計入 R05 正式通過判定（`any_primary_formal_pass`）；純價格對照（`T3-X`、`open_semivar`，標記 `PRICE_CONTROL`）與四折對照（`LEGACY_CORE_4F`，標記 `CONTINUITY_CONTROL`）分開報告，**不得**因對照組通過而宣稱 R05 正式通過。
- **折內環狀區塊重抽**：`seed = 20261209`、**`B = 5,000`**（提升 6 項 Bonferroni 雙側 `99.167%` 尾端 `0.00417` 分位之 Monte Carlo 穩定度；同時報告 95% 雙側區間）。
- **正式通過條件（須 4 項全數成立）**：點估 $\ge$ 門檻、Bonferroni 99.167% 下界 $> 0$、至少 75% 驗證折為正（`>= 5/6` 或 `>= 3/4`）、所有 leave-one-fold-out（LOFO）最小估計值 $> 0$。另單獨報告 `bonf_low >= threshold`。
- **預期輸出產物（核准實作後產出，每列皆帶 `evidence_tier=CRE_DEVELOPMENT_ONLY`、`strict_pit_certified=False`）**：
  1. `r05-primary-comparisons.csv`
  2. `r05-fold-breakdown.csv`
  3. `r05-decision-diagnostics.csv`
  4. `r05-predictions.csv.gz`
  5. `r05-summary.json`（含 `r06_authorized=false`、`e09_holdout_untouched=true`、`frozen_dataset_admission_matrix_sha256`）
- **嚴格限制與失敗條件**：若全數未達門檻（`0/6`），誠實判定 R05 未建立可部署下行訊號，保留 `Model-v0`、不推進曝險映射。禁止於本階段執行策略回測、部位最佳化或讀取正式 E09 holdout。
