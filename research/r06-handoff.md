# R06 增量資訊研究（本地 TAIEX 跨斷面結構）交付報告（ADR-037）

- **日期**：2026-12-10（台北）
- **規格依據**：[ADR-037](../decisions/ADR-037.md) · [r06-design-proposal.md](r06-design-proposal.md)（`v1.1-draft`）· [r06-design-review.md](r06-design-review.md)
- **證據層級**：`evidence_tier = CRE_DEVELOPMENT_ONLY` · `strict_pit_certified = False` · 新增 Strict PIT = `0`
- **不變項**：原 `config/r04a/dataset-admission-matrix.csv`（SHA-256 `9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066`）未變動；凍結之 `scripts/r04_cre.py`、`scripts/r04_stage_b.py`、`scripts/r05_downside.py` 未變動；`Model-v0` 與 `P2 = AUDIT_ONLY` 不變；`r06b_authorized = False`；`e09_holdout_untouched = True`；受保護主線 `31b525a` 未變動。

---

## 1. 實作、乾淨 Clone 重現與獨立稽核摘要

- **程式與測試**：[scripts/r06_incremental.py](../scripts/r06_incremental.py)、[tests/test_r06_incremental.py](../tests/test_r06_incremental.py)
- **候選封存包**：`.output/r06-freeze/r06-overlay.tar.gz`（52 檔，SHA-256 `6feff424af52fb35c04b03a9c7e9269a058260855a0c3b19aa64c484da38c919`；`OVERLAY-SHA256SUMS` SHA-256 `c4da1bd973ffe84edb590532123a7876db22ee4079afcd8f9ca7ba9682937485`）
- **乾淨暫存 Clone 離線驗證（`CLEAN_CLONE_R06_VERIFICATION=PASS`）**：
  - 於 `31b525a` 基底 + 52 檔 overlay 乾淨離線重建：Ruff lint／format 通過、`206 passed in 3.01s`（含 6 項 R06 執行前閘門／淨化 CV／NNLS 等價／界線測試）、`M1A`–`E10` 全數通過。
  - R06 兩次獨立重跑（5 檔 `r06-*`）`DIFF_EXIT=0` 逐位元一致（`R06-REPLAY-SHA256SUMS` `60cc03f0...91e`），且既有 R05（5 檔）、Stage B（5 檔）、CRE（5 檔）與 Stage A（10 檔）共 **30 檔重跑全數 `OK`**。
- **獨立無匯入結果審查（`R06 Implementation & Result Auditor`）**：裁定 **`PASS`**（0 bugs、0 leakage paths）。無匯入獨立 Python 腳本重算全部 `44,440` 筆明細預測（`X1`/`X2` QLIKE 最大絕對差 `3.454e-07` 源自 12 位小數四捨五入、`X3` SE `4.354e-11`）、`80` 列折明細（`fold_estimate` `<= 4.880e-09`）、`16` 列比較＋`48` 次獨立區塊重抽（`bonf9875` CI 與門檻判定 `16/16` 完全一致）、`40` 列診斷與 `6` 項補充比較（無異議）。

---

## 2. 主確認家族結果（`PRIMARY_CONFIRMATORY` · `CRE_LONG_6F` × 經濟域 · `B = 5,000`）

`verify_taiex_panel()` 實測確認 2015-05-04..2017-12-29 `FMTQIK`（659 日）與 2018-01-02..2024-12-31 `calendar.json` `TAIEX`（1,705 日）共 `2,364/2,364` 日缺漏 `0`、接縫差距 `0.0`。純增量四項比較結果如下：

| 比較 ID | 軌道／目標／樣本數 | 候選 vs 對照 | 點估計 | 門檻 | Bonferroni 98.75% CI | 正折數 | 最小 LOFO | 正式通過 |
| --- | --- | --- | ---: | ---: | --- | :---: | ---: | :---: |
| `R6-V1` | X1 · H20 `economic_open_risk` (`n=1,332`) | `VMX+TAIEX_3F` vs `VMX` | +0.006460 | ≥ 0.01 | [−0.017053, +0.032232] | 4/6 | +0.001981 | **False** |
| `R6-S1` | X2 · H20 `economic_open_semivar` (`n=1,338`) | `SM_MULTI+TAIEX_3F` vs `SM_MULTI` | +0.038702 | ≥ 0.01 | [−0.017466, +0.109342] | 4/6 | +0.012924 | **False** |
| `R6-R1` | X3 · H20 `T2-X-ER` (`n=1,332`) | `RET_RS20` vs `RB1` | −0.000524 | ≥ 0.02 | [−0.004774, +0.003555] | 2/6 | −0.001012 | **False** |
| `R6-R2` | X3 · H20 `T2-X-ER` (`n=1,332`) | `RET_TAIEX_3F` vs `RB1` | −0.004512 | ≥ 0.02 | [−0.021724, +0.011623] | 4/6 | −0.008823 | **False** |

- **主確認家族通過數**：**`0 / 4`**（`any_primary_formal_pass = False`）。
- **對照層全面一致**：所有 `PRICE_CONTROL`、`CONTINUITY_CONTROL` 與 `CONTINUITY_PRICE_CONTROL` 共 12 項比較同樣 **`0 / 12`** 通過（`any_control_formal_pass = False`）。

---

## 3. 診斷拆解與關鍵實證發現

1. **`C1` 假性歸因驗證（為何絕不能以 `vs VB0/SB0` 作為主確認比較）**：
   - 在補充對照 `SUPPLEMENTARY_DIAGNOSTIC` 中，`SM_MULTI+TAIEX_3F vs SB0`（`DIAG-S-TAIEX-VS-MEAN`）達 `+0.108674` 且 Bonferroni 98.75% CI `[+0.001754, +0.261466]`（`5/6` 折正）看似過零；然 `SM_MULTI` 本身已領先 `SB0` 達 `+0.069972`（`5/6` 折正），而真正檢驗 `TAIEX` 邊際貢獻之 **`R6-S1`（`SM_MULTI+TAIEX_3F vs SM_MULTI`）僅 `4/6` 折正且 98.75% 下界為 `−0.017466`**。先前的 `C1` 修訂成功防止把 `0050` 純價格基礎錯歸因給 `TAIEX`。
2. **除息窗敏感度關鍵機制揭露（`M1` 實證驗證）**：
   - 雖然 `VMX+TAIEX_3F`（`DISP20` 6/6 折非零、`MKT_RV20` 5/6 折非零）與 `SM_MULTI+TAIEX_3F`（`DISP20` 6/6 折非零）在排序與三分位分層上呈現改善（X1 `IC`: `0.4754 → 0.4810`、風險比 `1.926x → 2.112x`；X2 `IC`: `0.2936 → 0.3442`、風險比 `1.480x → 2.100x`），但事前登錄之**除息窗敏感度分析**揭露了真實來源：
     - **`R6-V1`**：含 20 日內 `0050` 除息窗（`n=240`）平均 `DISP20` 跳升 **3.07×**（`3.775e-05` vs `1.230e-05`），貢獻 QLIKE 改善 `+0.088652`；而在**非除息一般交易日（`n=1,092`）Q-LIKE 改善卻為負值 `−0.011604`**。
     - **`R6-S1`**：除息窗（`n=240`）貢獻 `+0.173868`；在**非除息一般交易日（`n=1,098`）改善縮水至 `+0.009158`**（低於 `0.01` 門檻）。
   - 這證明 `TAIEX` 日收盤搭配未除息 `P0/P1` `0050` 所得之增量主要捕捉每年兩次除息造成的非經濟價差擾動，而非一般市場條件下之穩健跨斷面預測訊號。
3. **軌道 X3（H20 超額報酬）淨化擴張 Ridge 仍為負技能**：
   - 擴張 5 區塊／4 內折淨化 CV 未觸發任何小樣本退回（`used_fallback = False`），並一致選出重度收縮（`RET_M20` 6/6 折選 `alpha=4.0`、`RET_RS20` 5/6 折選 `4.0`、`RET_TAIEX_3F` 選 `4.0`／`1.0`）。惟三者相對擴大均值 `RB1` 之 MSE skill 均為負（`−0.000524` 至 `−0.004512`、`IC` `-0.125` 至 `-0.266`），確定 `TAIEX` 相對強弱亦無 20 日超額報酬預測力。

---

## 4. 結論與下一階段關卡（Owner Decision Gate）

R04–R06 三輪實證（含純價格多期目標、下行事件／半變異數與零下載本地大盤 `TAIEX` 跨斷面資訊）在 `CRE_DEVELOPMENT_ONLY`（`CRE_LONG_6F`，2015–2024）與嚴格 Bonferroni 檢定下，主確認家族分別為 **`0/7`、`0/6`、`0/4`**，應繼續凍結 **`Model-v0`（`m4b-baseline`）**，維持原准入矩陣與正式 E09 holdout 空白。

接下來僅剩兩條明確且低風險的後續路徑供 Owner 裁定：

1. **`R06-CLOSE-A`｜正式結案 R06 Core 並評估有界外部研究 `R06-B`（TWSE `BFI82U` 三大法人買賣超）**：若仍欲在升級決策前窮盡最後一類正交免費公開籌碼資訊，另行設計並獨立審查僅抓取 TWSE `BFI82U` 大盤三大法人買賣超（台北 15:15–15:30 發布 `<= DC1`）之有限試驗，核准後方執行 HTTP 抓取。
2. **`R06-CLOSE-B`｜正式結案 R06 並結束 CRE 訊號搜尋階段（推薦）**：在自由度受控、零未來洩漏與嚴格保守檢定下，單純 `0050` 價格、下行目標與大盤跨斷面收盤已充分實證無足夠外樣本確認性訊號可超越 `Model-v0`；不建議為追逐過擬合而無止盡擴張外部籌碼抓取，建議先結案 R06 並直接進行 **整體 `R01–R06` 研究總結與 `Model-v0`／`E09` 處置審查**。
