# R06 實驗設計獨立對抗式審查與修訂紀錄

- **審查日期**：2026-12-09（台北）
- **審查對象**：[r06-design-proposal.md](r06-design-proposal.md)（`v1.0-draft` → 修訂為 `v1.1-draft`）
- **審查角色**：唯讀對抗式稽核子代理（`Independent R06 Design Auditor`）+ 主控代理數據覆核

---

## 1. 審查裁定摘要

- **對 `v1.0-draft` 初審裁定**：`REVISE_REQUIRED`（發現 **2 項 Critical**、**2 項 Moderate**、**3 項 Minor**）。
- **對 `v1.1-draft` 修訂結果**：全數 Critical、Moderate 與 Minor 缺口均已於 `v1.1-draft` 落實修正，提案進入 **`READY_FOR_OWNER_IMPLEMENTATION_GATE`**。
- **不變項確認**：未建立 `scripts/r06_*.py` 或 `tests/test_r06_*.py`、未執行任何外部網路抓取或 R06 模型訓練、未修改 `config/r04a/dataset-admission-matrix.csv`（SHA-256 `9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066`）、未更動受保護主線 `31b525a` 與正式 E09 holdout。

---

## 2. 稽核發現與 `v1.1-draft` 修訂追蹤表

| 編號 | 嚴重度 | 稽核發現摘要 | `v1.1-draft` 修訂處置 |
| --- | :---: | --- | --- |
| **C1** | **CRITICAL** | `R6-V2`（`VMX+TAIEX_3F` vs `VB0`）與 `R6-S2`（`SM_MULTI+TAIEX_3F` vs `SB0`）列為主確認 `any_primary_formal_pass` 成員，使既有無 `TAIEX` 的 `VMX`／`SM_MULTI` 價格強勢可能獨立通過均值基準而導致**假性 `TAIEX` 歸因通過**，且將 `FAMILY_SIZE` 從 4 膨脹至 6。 | §4.1 採納建議修正：主確認家族嚴格緊縮為 **4 項純增量邊際比較**（`R6-V1`、`R6-S1`、`R6-R1`、`R6-R2`，`FAMILY_SIZE = 4`、Bonferroni `98.75%` CI）；將 `vs VB0`／`vs SB0` 移入 `SUPPLEMENTARY_DIAGNOSTIC`。 |
| **C2** | **CRITICAL** | 軌道 X3 `fit_ridge_l2` 內折交叉驗證存在 5 項規格缺口：(1) 「4 個時間遞增連續折」未明確為 5 區塊擴張 4 驗證折；(2) 外折先標準化會將 `inner_val` 統計量洩漏進 `inner_train` 且破壞 $\hat{b}=\bar{y}_{\text{inner\_train}}$；(3) 未鎖定 `inner_cutoff = local_at(inner_sessions[-1], "18:00")` 與 `domain == "economic"` 判斷；(4) 小樣本退回條件與平手規則未定；(5) `ddof=0` 下 $\text{diag}(Z^T Z) = N$ 而非 $N/20$，固定 $\lambda \in \{25..1600\}$ 無法達成 3%–95% 收縮。 | §3.3 第 3 項全面重寫：(1) 鎖定擴張 5 區塊 `B0..B4`／4 內驗證折與精確切點；(2) 每內折獨立計算 $(\mu^{(k)}, \text{scale}^{(k)}, \bar{y}^{(k)})$；(3) 嚴格比照 `r04_stage_b` 計算 `inner_cutoff` 與 `economic_label_mature`；(4) 鎖定 `len(tr) < 60 or len(va) < 20` 退回 $\alpha=1.0$ 與平手優先較大 $\alpha$；(5) 改用尺度無關比例懲罰 $\alpha \in [4.0, 1.0, 0.25, 0.05]$（對應 80%–4.8% 收縮）。 |
| **M1** | **MODERATE** | `RS20` 與 `DISP20` 混搭未除息調整之 `0050`（`P0/P1`）與逐步除息之 `TAIEX` 價格指數，未揭露每年 1 月／7 月 `0050` 除息日引起的非經濟跳動。 | §3.2 明確揭露 `CRE-4`／`P2 = AUDIT_ONLY` 所致除息非對稱性與因果有效性（`<= DC1` 已實現），並於補充診斷新增**除息窗敏感度分析**（含 vs 不含 20 日內 `0050` 除息窗）。 |
| **M2** | **MODERATE** | 缺 close-only `TAIEX` 正式執行前完整性閘門（無法直接套用 OHLC `check_cre3_price_and_stitch`），且需明確揭示 2018–2024 `TAIEX` 承繼供應商口徑。 | §3.1 增訂 fail-closed `verify_taiex_panel()` 閘門：雙重 `verify_sha256sums`（`r03a-v1.0` 與 `0050-m3b-v1` 經實測均含對應檔案雜湊）、`2,364` 日日期全等檢驗、正數檢查、`2017-12-29`/`2018-01-02` 接縫檢驗與供應商口徑標註。 |
| **m1–m3** | **MINOR** | `m1`：補充 5 檔輸出產物與欄位規範；`m2`：`VMX` 無縮放／$\times 10^4$ 縮放等價單元測試與增列 Ridge `[M20]` 對照；`m3`：修正 `LEG_CORE_4F` 筆誤並明確 `return_mse_skill` 池化重抽口徑。 | §3.1、§3.3、§4.1、§4.2 全數補齊修正（含 `r06-*` 5 檔產物清單、`DIAG-R-M20` 與 `$O(1)$` 前綴和池化比值重抽）。 |

---

## 3. 獨立性揭露

- 唯讀子代理（`Independent R06 Design Auditor`）僅存取 `antigravity-r04-temporal` 工作區內檔案，未讀取外部 `../owner/` 路徑、未修改任何檔案、未執行 R06 程式碼。
- 主控代理已完成本機 `../owner/` 封存清點與 `SHA256SUMS` 查核：`TAIEX`（2015-05-04..2017-12-29 `FMTQIK` 接縫 2018-01-02..2024-12-31 `calendar.json` `TAIEX`）共 `2,364` 日與 `0050-cre-long-2015-2024` 缺漏 `0`、多餘 `0`、接縫差距 `0.0`，且全數納入對應 `SHA256SUMS` 清單。
