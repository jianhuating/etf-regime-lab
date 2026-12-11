# R07 實驗設計獨立對抗式審查與修訂紀錄

- **審查日期**：2026-12-11（台北）
- **審查對象**：[r07-design-proposal.md](r07-design-proposal.md)（`v1.0-draft` → 修訂為 `v1.1-draft`）
- **審查角色**：唯讀對抗式稽核子代理（`Independent R07 Design Auditor`）

---

## 1. 審查裁定摘要

- **對 `v1.0-draft` 初審裁定**：`REVISE_REQUIRED`（發現 **4 項 Critical**、**3 項 Moderate**、**3 項 Minor**）。
- **對 `v1.1-draft` 修訂結果**：全數 4 項 Critical、3 項 Moderate 與 3 項 Minor 缺口均已於 `v1.1-draft` 落實修正，提案進入 **`READY_FOR_OWNER_IMPLEMENTATION_GATE`**。
- **不變項確認**：尚未建立 `scripts/r07_*.py` 或 `tests/test_r07_*.py`、未執行任何外部網路抓取或 R07 模型訓練、未修改 `config/r04a/dataset-admission-matrix.csv`（SHA-256 `9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066`）、凍結之 `scripts/r04_cre.py`／`r04_stage_b.py`／`r05_downside.py`／`r06_incremental.py` 不變、`Model-v0` 不變、`r06b_authorized = False`、`e09_holdout_untouched = True`、受保護主線 `31b525a` 未更動。

---

## 2. 稽核發現與 `v1.1-draft` 修訂追蹤表

| 編號 | 嚴重度 | 稽核發現摘要 | `v1.1-draft` 修訂處置 |
| --- | :---: | --- | --- |
| **C1** | **CRITICAL** | 主確認比較存在歸因混淆（同 R06 `C1`）：(1) `R7-V2`（`QLIKE_HAR_OHLC_DECAY vs VMX`）同時變動損失函數、OHLC 特徵與衰減，會重複計入 `R7-V1` 增益；(2) `R7-R2`（`REGIME_SOFTMAX_DECAY vs RB_FREQ`）將 5 項特徵與先驗衰減混在一起，在強 L2 收縮與年度基底率漂移（`BULL` 20.9%–69.7%）下可能因純先驗衰減而假性通過。 | §4.1 改為完全正交之 4 項純邊際比較：`R7-V2` 改為 **`QLIKE_HAR_RS_DECAY vs QLIKE_HAR_CC`**、`R7-R2` 改為 **`REGIME_SOFTMAX_DECAY vs RB_FREQ_DECAY`**；原組合對照（`vs VMX`、`vs VB0`、`vs RB_FREQ`、`RB_FREQ_DECAY vs RB_FREQ`）全數移入 §4.2 `SUPPLEMENTARY_DIAGNOSTIC`。 |
| **C2** | **CRITICAL** | `ECONOMIC_SHADOW_DIAGNOSTIC` 與 `scripts/m4b_ledger.py` 不相容（M4B 帳本與對帳器僅支援 0%/100% 二元切換，無法執行 `FLAT = 50%` 部位再平衡），且未鎖定 50% 漂移死區、整股捨去／負現金防護、未入帳應收股息、使用哪個 Track V 模型、$q_{75,\text{train}}$ 定義（實際 `y` vs 擬合 $\hat{v}$）、3 日滯後狀態機、首日狀態、全曆 1,458 日 vs 1,332 日及 `B4`/`Model-v0` 暖身對齊。 | §5 將 **`R7-Q4` 預設方案改為 A（嚴格拆分 R07A 純預測驗證與 R07B 後續經濟模擬）**；並增訂完整 §4.3 規格，鎖定若 Owner 改選 B 須新建整股目標權重帳本＋獨立對帳器、透明列報全數 4 個 Track V 模型與全項會計／狀態機規則。 |
| **C3** | **CRITICAL** | `QLIKE-GLM` 於目標評估內截斷 $\eta \in [-30, 10]$ 會破壞全域嚴格凸性與解析梯度一致性（超過 +10 可能虛假接受發散步、低於 -30 造成零斜率目標與非零解析梯度衝突而使 Armijo 失敗），且未鎖定 Armijo 常數、ULP 容忍、備援 jitter 觸發與內折 `qlike_loss_monotonic` 評估。 | §3.3 移除目標內 $\eta$ 截斷，改於 Armijo 試算中當 $|\eta_j| > 500$ 或非有限值時回傳 `math.inf` 強制拒絕折半步長；補齊精確梯度／Hessian、奇異時 `1e-8` 備援 jitter、Armijo $c_1=10^{-4}$／ULP 容忍、驗證端 $|\eta| > 500$ fail-closed 與內折 `qlike_loss_monotonic` 規格。 |
| **C4** | **CRITICAL** | `WARMUP_R = 120` 使首折 `inner_train_1` 僅 `132`（`CRE_LONG_6F`）／`97`（`LEGACY_CORE_4F`）筆，且凍結數據實測顯示 `0050` 存在連續 107 個交易日無 `BEAR`（2023-09-06..2024-03-19），若內折與外折皆採缺類報錯將導致外折當機；同時未鎖定 `inner_cutoff_idx`（嚴禁借用外折 `cutoff_idx`）、5 區塊切點與統一機率裁切歸一化。 | §3.2 與 §3.4 明確分層：外折缺類維持 fail-closed `ValueError`，內折將 `min_class_count < 3` 與 `len(tr) < 60 or len(va) < 20` 併列為決定性退回 $\alpha=0.25$（記錄 `used_fallback` 與 `fallback_reason`）；鎖定 `fit_cutoff_idx < fit_val_begin`、5 區塊切點及統一 `[1e-6, 1-1e-6]` 裁切歸一化。 |
| **M1** | **MODERATE** | 未還原 `P0/P1` 下隔夜除息將使 `og_s` 暴增 25×–40×，使 `OG20` 重演 R06 `DISP20` 除息假象；缺少純盤中 Rogers-Satchell 無 `OG20` 消融模型；且 20 日除息窗檢核未涵蓋 `RV60`/`DD_60` 之 60 日殘留影響。 | §3.1、§3.3 與 `R7-Q2` 將 100% 免疫隔夜除息之純盤中 **`QLIKE_HAR_RS_DECAY`** 升級為 `R7-V2` 推薦主候選，將 `QLIKE_HAR_OHLC_DECAY`（含 `OG20`）改列補充消融並記錄各折 `OG20` 斜率；§4.2 同步擴充為 **20 日與 60 日雙重除息窗敏感度**。 |
| **M2** | **MODERATE** | `DIAG-D1-LOG-OHLC` 缺目標時鐘／窗數／求解器鎖定及純 `ln(RV20)` 控制組；波動縮放中性帶缺不等式方向與重擬合確認；軌道 R 缺平手規則、零分母（`RB_FREQ` 不預測少數類）與 OVR-ECE 定義。 | §3.4 與 §4.2 全面補齊：增列 `DIAG-D1-LOG-RV20` 與 `DIAG-D1-LOG-RS`（沿用 `r05_downside.compute_d1_targets` 與 `fit_logistic_l2(..., lam=1.0)`）；鎖定波動縮放帶嚴格不等式與重擬合規則；鎖定 `m3b_model.classify`、`precision=None`/`f1=0.0` 與 `r05_downside.ece_10bin` OVR-ECE。 |
| **M3** | **MODERATE** | 缺少預期輸出檔名、軌道 V 標量與軌道 R 三類機率分離結構、求解器稽核欄位及驗收測試清單。 | 新增 §4.4 鎖定 6 份 `r07-*` 產物（分離 `r07-track-v-predictions.csv.gz` 與 `r07-track-r-predictions.csv.gz`）、$N_{\text{eff}}$／迭代次數／$\|g\|_\infty$／權重紀錄、`gzip mtime=0`、雙次重跑 `DIFF_EXIT=0` 與 6 類必備單元測試。 |
| **m1–m3** | **MINOR** | `m1`：Softmax 零和子空間有效 Hessian 特徵值為 $1/3$（收縮比約 `75%/43%/13%/2.9%`）；`m2`：明確 `MBSS` 池化比值重抽與 `VMX` 等價實作；`m3`：補充實測三態驗證分布與首折 `inner_train_1 < 252` 證據強化 `R7-Q1`/`R7-Q3`。 | §3.3、§3.4 與 §5 全數補齊修訂。 |

---

## 3. 獨立性揭露與本機凍結實測核對

- 唯讀子代理（`Independent R07 Design Auditor`）僅存取 `antigravity-r04-temporal` 工作區內檔案，未讀取外部 `../owner/` 路徑、未修改任何檔案、未執行 R07 程式碼。
- 所有驗證類別分布（`CRE_LONG_6F` `n=1,332`：BULL 614 / FLAT 389 / BEAR 329；`LEGACY_CORE_4F` `n=887`：BULL 327 / FLAT 309 / BEAR 251；最長連 107 日缺 `BEAR`）與 `WARMUP_R = 120` 訓練容量均由工作區內凍結之 `.output/r04-stage-b-freeze/` 及 `.output/r04-amendment-freeze/` 產物直接唯讀核算確認。
