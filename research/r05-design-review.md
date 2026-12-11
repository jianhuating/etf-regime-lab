# R05 實驗設計獨立對抗式審查與修訂紀錄

- **審查日期**：2026-12-09（台北）
- **審查對象**：[r05-design-proposal.md](r05-design-proposal.md)（`v1.0-draft` → 修訂為 `v1.1-draft`）
- **審查角色**：唯讀對抗式稽核子代理（`Independent R05 Design Auditor`）+ 主控代理數據覆核

---

## 1. 審查裁定摘要

- **對 `v1.0-draft` 初審裁定**：`REVISE_REQUIRED`（發現 **3 項 Critical**、**2 項 Moderate**、**4 項 Minor**）。
- **對 `v1.1-draft` 複核結果**：全數 Critical、Moderate 與 Minor 項目均已落實修訂並完成本地實測數值驗證，提案進入 **`READY_FOR_OWNER_IMPLEMENTATION_GATE`**。
- **不變項確認**：尚未建立 `scripts/r05_*.py`、未執行任何 R05 模型訓練、未修改 `config/r04a/dataset-admission-matrix.csv`、未更動受保護主線與正式 E09 holdout。

---

## 2. 稽核發現與 `v1.1-draft` 修訂追蹤表

| 編號 | 嚴重度 | 稽核發現摘要 | `v1.1-draft` 修訂處置 |
| --- | :---: | --- | --- |
| **C1** | **CRITICAL** | L2 羅吉斯回歸僅寫 $\lambda=1.0$，未明訂目標為「加總 NLL」或「平均 NLL」，且未鎖定截距 $b$ 不懲罰（擴張折樣本 830→2,050 時正則強度差異高達千倍）。 | §3.1 明確鎖定截距 $b$ 不懲罰、加總 NLL 尺度 $\frac{1}{N}\sum\text{NLL}_i + \frac{\lambda}{2N}\|w\|_2^2$（$\lambda=1.0$，對齊 `scripts/m3b_model.py`）。 |
| **C2** | **CRITICAL** | `LR_MULTI` 同時納入高度共線且右偏之 `[RV5, RV20, RV60, RVN20, M20]`，未定義 Newton-Raphson 起始值、阻尼線搜尋、Hessian jitter、收斂條件及 `ddof=0` 零標準差防護。 | §3.1 明確規定 `ddof=0` 與 `scale > 1e-12` 防護、數值穩定 logit/sigmoid、起始點 $(w_0=0, b_0=\text{logit}(\bar{y}))$、Armijo 回溯線搜尋、jitter `1e-12`、`max_iter=100`、`||g||_inf <= 1e-10` 與 fail-closed。 |
| **C3** | **CRITICAL** | Track D2 採 `observation_end = date[i+20] 13:30` 時驗證窗數應多於 Stage B（`1,338` vs `1,332`、`891` vs `887`），`v1.0-draft` 誤沿用 Stage B 數字；且未核對訓練折零半變異數及 `qlike_loss` 在 `0 < y < 1e-12` 之單調性。 | 實測全數訓練與驗證折確認 `CRE_LONG_6F = 1,338`、`LEGACY_CORE_4F = 891`，且所有訓練與驗證折 `zero_semivar = 0`（最小值 `1.032e-06`）；§2 鎖定 D2 除息範圍僅至 `date[i+20]`；§3.2 改採單調下限 `y_eff = max(y, 1e-12)`。 |
| **M1** | **MODERATE** | §4 未將 `PRIMARY_CONFIRMATORY`（`CRE_LONG_6F` × 經濟域 × 主區塊）與 `PRICE_CONTROL`／`CONTINUITY_CONTROL` 分層隔離。 | §4.2 明訂分層標籤與隔離規則，對照組通過不計入 R05 正式通過判定。 |
| **M2** | **MODERATE** | 二元 Brier Score（`[0,1]`）與 Bootstrap 池化口徑、`T3-X-ER` 稅前股息口徑、`ECE` 10 箱／Mann-Whitney ROC-AUC、`fit_nnls` 正數縮放及 `SM_MULTI` 雙重基準對照未鎖定。 | §3.1、§3.2、§4.2 全數補齊鎖定（含 `DB0` 裁切、NNLS $\times 10^4$ 正數縮放還原、`SM_MULTI vs SB_RVN20` 及 `SM_MULTI vs SB0` 並報）。 |
| **Minor 1–4** | **MINOR** | 右偏 `RV` 備註；$B=2,000$ 尾端變異；外部斷裂相對連結；`S03` `T3`/`T3-X` 區分；預期產物檔名清單。 | 已調高 `B = 5,000`、修正路徑說明、補充右偏與 `S03` 備註並列出 5 份預期輸出產物。 |

---

## 3. 獨立性揭露

- 本次提案稽核由唯讀子代理（`Independent R05 Design Auditor`）於 `antigravity-r04-temporal` 工作區內執行，未存取外部路徑、未修改檔案且未執行模型訓練。
- `CRE_LONG_6F` D1 發生率（`n=1,428`, 304/21.3%）、D2 窗數（`n=1,338`）與訓練／驗證全折 `zero_semivar = 0`（最小值 `1.032e-06`）均由本會話實際唯讀查詢確認，無任何推測數值。
