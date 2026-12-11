# R07A 內生模型重設與 H20 三態基準交付報告（ADR-039）

- **日期**：2026-12-11（台北）
- **規格依據**：[ADR-039](../decisions/ADR-039.md) · [ADR-038](../decisions/ADR-038.md) · [r07-design-proposal.md](r07-design-proposal.md)（`v1.1-draft`）· [r07-design-review.md](r07-design-review.md)
- **Owner 裁定鎖定**：`R7-Q1A`（固定 `±2%` 經濟總報酬三態帶）、`R7-Q2A`（維持 `ADR-032 CRE-5` 零修改，`R7-V2` 主候選採純盤中 `QLIKE_HAR_RS_DECAY`）、`R7-Q3A`（固定半衰期 `H_decay = 504` 交易日）、`R7-Q4A`（拆分純預測力 `R07A` 與後續經濟帳本 `R07B`）
- **證據層級**：`evidence_tier = CRE_DEVELOPMENT_ONLY` · `strict_pit_certified = False` · 新增 Strict PIT = `0`
- **不變項**：原 `config/r04a/dataset-admission-matrix.csv`（SHA-256 `9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066`）未變動；凍結之 `scripts/r04_cre.py`、`scripts/r04_stage_b.py`、`scripts/r05_downside.py`、`scripts/r06_incremental.py` 未變動；`Model-v0`（`m4b-baseline`）與 `P2 = AUDIT_ONLY` 不變；`r06b_authorized = False`；`r07b_authorized = False`；`e09_holdout_untouched = True`；受保護主線 `31b525a` 未變動。

---

## 1. 實作、雙次重跑確定性與獨立無匯入稽核摘要

- **程式與單元測試**：[scripts/r07_endogenous.py](../scripts/r07_endogenous.py)、[tests/test_r07_endogenous.py](../tests/test_r07_endogenous.py)（6 項單元測試：QLIKE-GLM 與 Softmax 有限差分梯度／Hessian／KKT、`|\eta|>500` Armijo 退回與預測防護、Rogers-Satchell 除息免疫與零未來洩漏、因果切點與內折缺類退回 vs 外折失敗封閉、`VMX` 等價與多類零分母／平手處理）。
- **回歸與程式碼檢查**：
  - `.venv/bin/ruff check scripts/ tests/` 與 format 檢查全數通過（`68 files already formatted`）。
  - `.venv/bin/pytest -q`：**`216 passed in 3.07s`**。
  - `UV_OFFLINE=1 ./scripts/check_e10`：`M1A`、`M1B`、`M2`、`M3A`、`M3B`、`M4A`、`M4B`、`E09`、`M5`、`E10` 全數通過。
- **雙次重跑與產物封存（`.output/r07-freeze/R07-REPLAY-SHA256SUMS`）**：
  - 兩次獨立重跑 `.output/r07-replay-a` 與 `.output/r07-replay-b` 執行 `diff -qr` 回傳 `0`（6 檔逐位元一致，`.csv.gz` 均設 `mtime=0`）：
    - `r07-decision-diagnostics.csv`: `256c50fa6ec0241551d354ad9b1b1f09306aebdff1dc46c7dc92f70f264775ca`
    - `r07-fold-breakdown.csv`: `0aad78140e0077e466977b5a07727d23d593be5a555a8fb16b983e3bc508fe90`
    - `r07-primary-comparisons.csv`: `57daf4c849b59967f2afa0f63923bae8f71861cdc826dc3472f700945a30179e`
    - `r07-summary.json`: `0b7f815066a4cb28a0c49d649830b08aaa43c68b7109e344e7fd5232fccd89c9`
    - `r07-track-r-predictions.csv.gz`: `1a09fd02e6457270dc304422fa0de3e83af374b9d42095fb16bb06d3686d11fb`
    - `r07-track-v-predictions.csv.gz`: `fd935e2e8e43f322811a195945e98659e3253a7c8072d9925dbe6496e9cf6056`
- **獨立無匯入結果審查（`R07 Implementation & Result Auditor`）**：
  - 初審抓出 `1 Moderate`（`M1`：`run()` 漏呼叫前置 `verify_sha256sums`）與 `2 Minor`（`m1` `DIAG-D1-LOG` 缺 `block=10/40` 敏感度、`m2` `mean_fold_ic` 於捨入後取平均），立即修補、雙次重跑重封存並通過覆核，最終裁定 **`PASS`（`0 Critical`、`0 Moderate`、`0 Open Actionable Minor`）**。
  - 無匯入獨立重算確認：`35,504` 筆 Track V 與 `17,752` 筆 Track R 預測、`80` 列折明細、`16` 列主／對照比較（含 `B=5,000` 區塊 `60/40/80` 重抽）、`48` 列診斷、`10` 項補充消融、`5×2` 除息敏感度切分、Softmax KKT 零和全數吻合；`VB0`/`VMX` 與凍結 R04 Stage B（`4,438` 列）最大誤差 `<= 1.000e-12`，`DB0`/`LR_RV20_RAW` 與凍結 R05（`2,379` 列）最大誤差 `<= 3.106e-09`。

---

## 2. 主確認家族結果（`PRIMARY_CONFIRMATORY` · `CRE_LONG_6F` × 經濟域 · `B = 5,000`）

主驗證集 `CRE_LONG_6F`（`2015-05-04–2024-12-31`，6 折 `2019–2024`，`n = 1,332`）之 `T_REGIME_H20`（`±2%`）實際類別分布為 **BULL `614`（46.1%）／FLAT `389`（29.2%）／BEAR `329`（24.7%）**。四項正交純邊際主確認比較結果如下（`FAMILY_SIZE = 4`，Bonferroni `98.75%` 雙尾信賴區間，主區塊 `60` 日）：

| 比較 ID | 軌道／目標 | 候選 vs 對照 | 指標 | 點估計 | 門檻 | Bonferroni 98.75% CI | 正折數 | 最小 LOFO | 正式通過 |
| --- | --- | --- | --- | ---: | ---: | --- | :---: | ---: | :---: |
| `R7-V1` | V · H20 `economic_open_risk` | `QLIKE_HAR_CC` vs `VMX` | QLIKE 改善 | −0.007874 | ≥ 0.01 | [−0.071816, +0.044438] | 4/6 | −0.022757 | **False** |
| `R7-V2` | V · H20 `economic_open_risk` | `QLIKE_HAR_RS_DECAY` vs `QLIKE_HAR_CC` | QLIKE 改善 | −0.024328 | ≥ 0.01 | [−0.081697, +0.023187] | 3/6 | −0.043402 | **False** |
| `R7-R1` | R · H20 `T_REGIME_H20` (`±2%`) | `REGIME_SOFTMAX_EXP` vs `RB_FREQ` | 多類 Brier Skill | −0.005851 | ≥ 0.02 | [−0.017957, +0.007184] | 1/6 | −0.008632 | **False** |
| `R7-R2` | R · H20 `T_REGIME_H20` (`±2%`) | `REGIME_SOFTMAX_DECAY` vs `RB_FREQ_DECAY` | 多類 Brier Skill | −0.013306 | ≥ 0.02 | [−0.027058, +0.000932] | 1/6 | −0.016548 | **False** |

- **主確認家族通過數**：**`0 / 4`**（`any_primary_formal_pass = False`）。
- **對照層全面一致**：`PRICE_CONTROL`、`CONTINUITY_CONTROL` 與 `CONTINUITY_PRICE_CONTROL` 共 12 項比較同樣為 **`0 / 12`** 通過（`any_control_formal_pass = False`）。

### 關鍵模型決策與折內診斷（`CRE_LONG_6F` × 經濟域，`n = 1,332`）

**軌道 V（H20 波動風險）**：

| 模型 | Mean QLIKE | Pooled IC | Within-Fold Mean IC | Cal Ratio | Tertile Ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| `VB0`（擴張均值） | 0.442439 | +0.0530 | 0.0000 | 1.5174 | 1.2051× |
| `VMX`（R04 多尺度 NNLS） | **0.324570** | +0.4754 | −0.0892 | 1.3009 | 1.9263× |
| `QLIKE_HAR_CC` | 0.332444 | +0.4444 | −0.0255 | 1.3194 | 1.7651× |
| `QLIKE_HAR_CC_DECAY`（消融） | 0.332017 | +0.4159 | −0.0284 | **1.2682** | 1.7644× |
| `QLIKE_HAR_RS_DECAY` | 0.356772 | +0.3507 | +0.0081 | 1.3266 | 1.5747× |
| `QLIKE_HAR_RS_EXP`（消融） | 0.365136 | +0.4591 | +0.0190 | 1.4793 | 1.7866× |
| `QLIKE_HAR_OHLC_DECAY`（消融） | 0.358798 | +0.3686 | **+0.0270** | 1.3305 | 1.5989× |

**軌道 R（H20 `BULL / FLAT / BEAR` 三態分類）**：

| 模型 | Mean MBS | Mean NLL | Balanced Acc | Macro F1 | Macro OVR-ECE | 預測類別次數 (BULL / FLAT / BEAR) |
| --- | ---: | ---: | ---: | ---: | ---: | :---: |
| `RB_FREQ`（擴張先驗） | **0.662406** | **1.092882** | 0.2771 | 0.2128 | **0.0536** | 1,111 / 221 / **0** |
| `RB_FREQ_DECAY`（衰減先驗） | 0.675223 | 1.112250 | 0.2771 | 0.2128 | 0.1365 | 1,111 / 221 / **0** |
| `REGIME_SOFTMAX_EXP` | 0.666282 | 1.098364 | 0.3029 | 0.2361 | 0.0559 | 1,120 / 212 / **0** |
| `REGIME_SOFTMAX_DECAY` | 0.684208 | 1.124323 | 0.2791 | 0.2250 | 0.1134 | 1,041 / 291 / **0** |

---

## 3. 診斷拆解與四項核心實證發現

1. **`R7-V1`（QLIKE-GLM vs `VMX`）—— 2021–2024 連贏四折，惟 2020 COVID 單折受內折高收縮拖累**：
   - `QLIKE_HAR_CC` 逐折表現為 `[−0.0020, −0.1510, +0.0019, +0.0323, +0.0060, +0.0669]`（`4/6` 折勝出，2024 單年領先達 `+0.0669`），在 `PRICE_CONTROL` 甚至正勝 `VMX`（`+0.009576`、`4/6` 折正），且折內 `mean_fold_ic` 由 `−0.0892` 改善至 `−0.0255`。
   - 整體點估為負（`−0.007874`）完全由 **Fold 2（2020 COVID 崩跌，`−0.1510`）** 主導：因 2015–2019 處於低波動期，淨化內折 CV 在 Fold 1–2 選出最大懲罰 `alpha = 4.0`，壓抑了對 2020 年 3 月波動突升的反應速度（Fold 2 `cal_ratio = 2.4738` vs `VMX` `1.8186`）。
   - 相對均值基準 `VB0`，`DIAG-V-CC-VS-VB0` 達 **`+0.109995`**（`6/6` 折全正、Bonferroni 98.75% CI `[+0.020473, +0.239008]`、min LOFO `+0.067409`），與 `VMX vs VB0`（`+0.117869`、`6/6` 折正）共同再次印證：**20 日波動持續性是純內生 `0050` 資料中唯一穩健成立的預測結構**。

2. **`R7-V2`（純盤中 Rogers-Satchell + 指數衰減）—— 揭示 2022–2024 `0050` 隔夜跳空風險主導現象**：
   - 事前假設「排除隔夜跳空、改用純盤中 `RS` 可降噪」在 **2019–2021 前三折確實成立**（`[+0.0230, +0.0700, +0.0053]`），且成功將所有含 `RS` 模型之**折內 `mean_fold_ic` 翻正**（`+0.0081` 至 `+0.0270`）。
   - 然而在 **2022–2024 後三折大幅落後**（`[−0.0693, −0.0614, −0.1149]`），主因在於台積電權重飆升與美股 AI／聯準會隔夜衝擊使 `0050` 總波動中**隔夜跳空變異數占比大增**，純盤中 `RS` 遺漏隔夜變異而低估風險（消融 `DIAG-V-RS-EXP-VS-CC = −0.032692` 直接證實）。
   - 補充消融 `DIAG-V-OHLC-DECAY-VS-RS-DECAY`（加入未還原除息之 `OG20`）總計 `−0.002026`，於 20 日除息窗（`n=240`）虧損 `−0.018792`、非除息日（`n=1,092`）僅微增 `+0.001659`（60 日非除息日 `+0.004380`），完全印證提案審查 `M1` 判斷：未還原除息的 `OG20` 在除息窗內確實會污染預測。
   - 單獨檢驗指數衰減之 `DIAG-V-CC-DECAY-VS-CC = +0.000427`（`4/6` 折正），雖將總校準比從 `1.3194` 改善至 `1.2682`，但對 QLIKE 的邊際貢獻極小。

3. **`R7-R1` & `R7-R2`（H20 `BULL / FLAT / BEAR` 三態分類）—— 窮盡純內生 OHLC 方向預測之明確負向結論**：
   - 在已完全排除過去標籤重疊、使用 5 大不重疊經濟構念（`TREND_120`、`DD_60`、`LOG_RS20_HALF`、`VOL_RATIO_5_60`、`INTRADAY_20`）、全域凸多類 Softmax 與淨化 CV（`0` 次退回）的條件下，內折 CV 在 **6/6 折全數退縮至最大懲罰 `alpha = 1.0`**，兩個模型於 1,332 個驗證日中**預測 `BEAR` 的次數皆為 `0` 次**（實際 `BEAR = 329` 次），且機率校準與 NLL 全數遜於歷史頻率基準（`R7-R1 = −0.005851`、`R7-R2 = −0.013306`）。
   - 更值得注意的是，`DIAG-R-DECAY-FREQ-VS-FREQ = −0.019349`（`1/6` 折正，Bonferroni 98.75% CI `[−0.030985, −0.008150]` 嚴格為負）：因 `0050` 多空年度高度輪替（2021 多 → 2022 空 → 2023–24 多），**對類別先驗施以指數衰減反而會產生嚴重追高殺低反鞭效應**。
   - 波動率縮放中性帶補充診斷 `DIAG-VOLBAND`（`±0.5*sqrt(20*RV60)`，BULL 559 / FLAT 496 / BEAR 277）給出一致結論：`VOLBAND-R7-R1 = +0.004829`（`3/6` 折正，Bonf `[−0.005771, +0.016168]`）、`VOLBAND-R7-R2 = −0.001005`、`VOLBAND-DECAY-VS-FREQ = −0.017333`（`0/6` 折正），確認負向結論並非 `±2%` 門檻的人為結果。

4. **`DIAG-D1-LOG`（H5 `T3-X-ER` 對數化診斷）—— 直接驗證盲點 #2，仍未達確認門檻**：
   - 僅將 R05 原始 `RV20` 替換為 `LOG_RV20`（`DIAG_D1_LOG_RV20`），即把 `CRE_LONG_6F`（`n=1,428`）之 Brier Skill 由 R05 的 `−0.0058` 翻正為 **`+0.017098` vs `DB0`**（`4/6` 折正，`ECE` 從 `0.0496` 大幅降至 `0.0313`；相對原始 `LR_RV20_RAW` 改善 `+0.022813`、`4/6` 折正），證實先前 R05 D1 校準崩壞確有部分源於右偏變異數未對數化。
   - `DIAG_D1_LOG_RS`（`LOG_RS20 + DD_60`）更將池化 `ROC-AUC` 推升至 **`0.6031`**（`5/6` 折正，`+0.009163` vs `DB0`），惟 `block = 10/20/40` 之 Bonferroni 98.75% 下界全數小於 0（`−0.0113` 至 `−0.0326`），且折內 `mean_fold_ic` 僅 `+0.0027`（依然以跨年波動區分為主）。

---

## 4. 綜合研判與下一關卡（Owner Decision Gate）

歷經 **R04 Stage B（`0/7`）、R05（`0/6`）、R06 Core（`0/4`）與 R07A（`0/4`）共 21 項預先登錄主確認比較（`0/21`）**，我們已用最嚴謹且無未來洩漏的方式窮盡純內生 `0050` OHLC 與本地大盤收盤資訊，得出兩項高度確定之科學結論：

1. **純內生 `0050` OHLC 無法預測未來 20 日 `BULL / FLAT / BEAR` 方向機率**（包含線性動能、下行羅吉斯、以及修正所有盲點後的 5 構念多類 Softmax，在 1,332 個驗證日內皆無法有效預測空頭狀態）。
2. **多尺度 20 日波動狀態持續性（`VMX` / `QLIKE_HAR_CC` vs `VB0`，`6/6` 折全勝、Bonferroni 98.75% 下界 `> +0.02`）是目前唯一具強實證支持之內生訊號**。

因此維持 **`Model-v0`（`m4b-baseline`）不升級、原准入矩陣不動、`E09` 正式 holdout 維持鎖定空白**，並於此關卡提出三條清晰後續路徑供 Owner 裁定：

1. **`R07-CLOSE-A`｜結案 R07A，啟動選項 B（`R06-B` Stage A 正交台股外部因子稽核）**（*若仍優先驗證「能否預測 `0050` 多／盤／空方向」*）：
   - 依先前「先 A → 後 B，設停損轉 C」路線，僅針對與 `0050` 價格真正正交之兩類台股市場內部資料——**TWSE `BFI82U` 三大法人買賣超**（籌碼流向，約 15:15–15:30 發布）與 **TAIFEX `TVIX`／外資期貨未平倉**（前瞻衍生品風險定價）——先執行免費來源授權條款、歷史完整度與 `DC1` 時點之 **Stage A 稽核**（未核准前不寫入訓練流程）。
   - **明確停損條款**：若正交籌碼／衍生品於嚴格純增量檢定下仍無法提升 `T_REGIME_H20` 多空預測力，即正式轉入選項 C 結案。
2. **`R07-CLOSE-B`｜結案 R07A，轉向 `R07B`（純波動狀態曝險管理經濟驗證）**（*務實風險管理路線*）：
   - 接受「純內生價格無法預測多空方向，但能可靠辨識高低波動狀態」的實證現實，不再強求預測 `BEAR` 方向，改以已獲 `6/6` 折全勝支持之 `VMX`／`QLIKE_HAR_CC` 風險引擎設計低自由度**波動目標曝險縮放規則**（例如高波動降倉、常態滿倉），於整股含 0.1% 賣稅與 `2×` 摩擦之 `0050`／現金帳本上檢驗是否能實質壓低最大回撤並超越 B1／B4 基準。
3. **`R07-CLOSE-C`｜正式結案並終止單一 `0050` 訊號搜尋（選項 C）**：
   - 保留完整可重現之 R04–R07A 負向與波動研究紀錄與研究儀表板，不消耗正式 `E09` holdout、不擴張外部資料維運成本；未來若有需要，另案依 `FR-01` 設計多檔 ETF 橫斷面面板以突破單一 ETF 6 年樣本檢定力上限。
