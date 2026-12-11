# R06-B 正交台股外部因子（TWSE BFI82U 與 TAIFEX TX/TXO）實證交付與硬停損報告（ADR-041）

- **日期**：2026-12-11（台北）
- **規格依據**：[ADR-041](../decisions/ADR-041.md) · [ADR-040](../decisions/ADR-040.md) · [r06b-stage-a-audit.md](r06b-stage-a-audit.md)（`v1.1`）· [r06b-design-proposal.md](r06b-design-proposal.md)（`v1.1-draft`）· [r06b-design-review.md](r06b-design-review.md)
- **Owner 裁定鎖定**：`R6B-Q1A`（完整雙源正交組，`FAMILY_SIZE = 4`）、`R6B-Q2A`（維持 `ADR-032 DC1 (18:00)` 不變，`BFI82U` 嚴格 `t-1` 延遲，`TX`/`TXO` 一般日盤同日 `t`）、`R6B-Q3A`（禮貌腳本取得並封存於 `../owner/research-archives/r06b-v1.0/` 簽署 `SHA256SUMS`）、`R6B-Q4A`（完全排除 `2018-06-05+` 截斷期期貨三大法人未平倉）
- **證據層級**：`evidence_tier = CRE_DEVELOPMENT_ONLY` · `strict_pit_certified = False` · 新增 Strict PIT = `0`
- **硬停損判定**：**`directional_kill_switch_triggered = True`**（單一 `0050` 方向預測搜尋依 `ADR-041` 永久終止）；**`volatility_external_search_closed = True`**
- **不變項**：原 `config/r04a/dataset-admission-matrix.csv`（SHA-256 `9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066`）未變動；凍結之 `scripts/r04_*.py`、`scripts/r05_downside.py`、`scripts/r06_incremental.py`、`scripts/r07_endogenous.py` 未變動；`Model-v0`（`m4b-baseline`）與 `P2 = AUDIT_ONLY` 不變；`r07b_authorized = False`；`e09_holdout_untouched = True`；受保護主線 `31b525a` 未變動；私有原始檔案均封存於 git 外。

---

## 1. 兩階段隔離執行、跨源對帳、確定性重播與獨立無匯入稽核

### 階段一：外部資料取得、跨源核對與簽章封存（[scripts/r06b_fetch.py](../scripts/r06b_fetch.py)）

已於 `../owner/research-archives/r06b-v1.0/` 封存 **`77` 筆檔案（原始總容量 `192.1 MiB`）** 並簽署 `SHA256SUMS` 與 `fetch-manifest.json`（零憑證寫入）：

| 資料群組 | 封存內容 | 驗證結果與跨源對帳 |
| --- | --- | --- |
| **TWSE `BFI82U`（現貨三大法人）** | `10` 年 FinMind `TaiwanStockTotalInstitutionalInvestors` JSON（`2015–2024`）＋ **`34` 日直連 TWSE `BFI82U` 官方 JSON** | `2,364 / 2,364` 交易日完整對齊（0 缺漏／0 冗餘）；含 **`24` 日 2018 後非零 `Foreign_Dealer_Self`（外資自營商）**，`34` 日與 FinMind 跨源對帳 **`max_abs_diff = 0 TWD`**；`Foreign_Dealer_Self` 佔外資成交比重僅 `0.0491%`，已嚴格隔離絕不重複計入 `Foreign_Investor`。 |
| **TAIFEX `TX`／`TXO` 官方年度日盤** | `10` 檔 `2015_fut.zip..2024_fut.zip` ＋ `10` 檔 `2015_opt.zip..2024_opt.zip`（官方 `POST futDataDown/optDataDown`，零 FinMind 降級） | 保留 **`13,782` 筆 `TX`** 與 **`1,343,212` 筆 `TXO`** 一般日盤（`一般`、`08:45–13:45`）資料，剔除 `23,155` 筆 `TX` 與 `1,126,726` 筆 `TXO` 盤後（`盤後`）與價差列；`116 / 116` 個月合約到期日（`201505..202412`）與事前假日表（`202301 → 2023-01-30` 春節順延）零誤差吻合。 |
| **TAIFEX `2024 pcRatio` 官方對帳** | `12` 檔月度 `pcratio-2024-01.csv..12.csv`（全年 `242` 交易日） | 採嚴格因果到期日排除（`prev_trading_date < raw_wed <= current_date`，零未來前視）後，**`242 / 242` 交易日**重構之 Put/Call OI 與官方 `pcRatio` 逐日誤差 **`0` 口**。週選擇權佔全市場 OI 比重由 2015 年 `14.9%` 單調成長至 2024 年 `37.9%`。 |
| **合成遠期價平 Black-76 IV** | 以 `13:45` 近月一般日盤選擇權平價重構 $F_{\text{syn}} = K^* + C(K^*) - P(K^*)$ | **`2,364 / 2,364` 交易日全數收斂**（`TX` 與 `TXO` 結算價退回皆為 `0` 日），IV 區間 **`[7.66%, 67.90%]`**，`max_strike_rel_dist = 1.93%`（`<= 3%`），`max_put_call_iv_diff = 2.88%`；極端事件日完全正常：`2018-02-06` `29.49%`、`2020-03-19` `67.90%`、`2023-01-11/12` `14.46% / 15.38%`（無春節假尖峰）、`2024-08-05` `56.90%`（`$F_{\text{syn}}$` 僅差期貨 `0.005%`，完全免疫跌停鎖死）。 |

### 階段二：100% 離線驗證、雙次重跑確定性與獨立無匯入稽核

- **程式與單元測試**：[scripts/r06b_external.py](../scripts/r06b_external.py)（AST 驗證零網路匯入）、[tests/test_r06b_external.py](../tests/test_r06b_external.py)（6 項專項單元測試涵蓋零網路 AST、`Foreign_Dealer_Self` 重複計入失敗封閉、`cp950` 日盤／價差／到期日 OI 排除、合成遠期 Black-76 反推與護欄、春節／凱米颱風因果到期、以及 `BFI82U` 嚴格 `t-1` 因果性）。
- **回歸與程式碼品質**：
  - `.venv/bin/ruff check scripts/ tests/` 與 format 檢查全過（`71 files already formatted`）。
  - `.venv/bin/pytest -q`：**`222 passed in 2.94s`**。
  - `UV_OFFLINE=1 ./scripts/check_e10`：`M1A`、`M1B`、`M2`、`M3A`、`M3B`、`M4A`、`M4B`、`E09`、`M5`、`E10` 全數通過。
- **雙次離線重跑與封存（`.output/r06b-freeze/R06B-REPLAY-SHA256SUMS`）**：
  - 兩次獨立 `UV_OFFLINE=1` 重跑（`.output/r06b-replay-a` 與 `.output/r06b-replay-b`）執行 `diff -qr` 回傳 `0`（6 檔逐位元一致，`.csv.gz` 均設 `mtime=0`）：
    - `r06b-decision-diagnostics.csv`: `aa0e885870549c9e34853b90408de08d7e4d04d17138324df9be5d58c9b5d071`
    - `r06b-fold-breakdown.csv`: `33f075d1bd96188366a3796794d62a7e4e61da18a4df78ef231b53f1f6040a75`
    - `r06b-primary-comparisons.csv`: `5175d5bae14c82bd906be6ee3cd84a826a60159042491995963a0eb8362a7082`
    - `r06b-summary.json`: `7c40c701fcc2fd48536f27a9785564585bbbe84f6568f7d224baf5189798e3d1`
    - `r06b-track-r-predictions.csv.gz`: `2ac6dbb4e707c98a73a49e972b0d95579363e9b9485e8b2960e67203f0348b09`
    - `r06b-track-v-predictions.csv.gz`: `3b8dad46146c55b4b456e40b9c24950a547d810c18ab7f2b03e61cf57ed14ee8`
- **與 R07A 凍結基準位元級一致**：重疊之 `13,314` 筆 Track V（`VB0`、`VMX`、`QLIKE_HAR_CC`）與 `8,876` 筆 Track R（`RB_FREQ`、`REGIME_SOFTMAX_EXP`）預測與診斷最大誤差 **`0.000e+00`**，`0` 筆分類差異。
- **獨立唯讀無匯入結果稽核（`R06-B Implementation & Result Auditor`）**：
  - 全程於 workspace 內以純 Python 標準庫重算（零匯入 `scripts/` 模組、零讀取 `../owner/`），最終判定 **`PASS`（`0 Critical`、`0 Moderate`、`4 Minor` 非阻斷衛生紀錄）**。
  - 驗證全部 `44,516` 筆表格列（`100% CRE_DEVELOPMENT_ONLY`、`strict_pit_certified = False`、`0` NaN/Inf）、`22,190×2` 筆逐列損失（exact rounding interval `0` 違規）、`16` 組比較（並以獨立 Politis–Romano 平穩重抽交叉覆核確認同樣 `0/4`）、`80` 列折明細（`0` 次退回、最大梯度 `8.558e-11`）、`40` 筆診斷、`9` 組補充比較、`10` 項消融、除息權重恆等式、Softmax KKT 零和與 `scripts/r06b_external.py` 完整遞移閉包零網路匯入。（4 項非阻斷 Minor 紀錄：gitignored `r06b-summary.json` 記錄絕對 `archive_dir` 路徑、承襲 R07A 之 CSV 12/10 位捨入精度、測試檔冗餘變數與 3 項已由執行期 fail-closed 涵蓋之單元邊界測試、以及 TAIFEX 逗號字串預過濾與 `DC2` 沿用 18:00 成熟遮罩——因 18 件股息 `T3 <= 17:58` 故數值完全一致。）

---

## 2. 主確認家族結果與決策診斷（`PRIMARY_CONFIRMATORY` · `CRE_LONG_6F` × 經濟域 · `B = 5,000`）

主驗證集 `CRE_LONG_6F`（`2015-05-04–2024-12-31`，6 折 `2019–2024`，`n = 1,332`，`T_REGIME_H20` 實際分布：BULL `614`／FLAT `389`／BEAR `329`）之四項完全正交純邊際主確認比較（`FAMILY_SIZE = 4`，Bonferroni `98.75%` 雙尾 CI，主區塊 `60` 日）：

| 比較 ID | 軌道／目標 | 候選 vs 對照 | 指標 | 點估計 | 門檻 | 95% CI | Bonferroni 98.75% CI | 正折數 | 最小 LOFO | 正式通過 |
| --- | --- | --- | --- | ---: | ---: | --- | --- | :---: | ---: | :---: |
| `R6B-V1` | V · H20 `economic_open_risk` | `QLIKE_HAR_CC+IV` vs `QLIKE_HAR_CC` | QLIKE 改善 | **+0.053406** | ≥ 0.01 | [−0.013931, +0.150497] | [−0.021292, +0.170916] | **5/6** | −0.009245 | **False** |
| `R6B-V2` | V · H20 `economic_open_risk` | `VMX+IV_SQ` vs `VMX` | QLIKE 改善 | **+0.035323** | ≥ 0.01 | [−0.010293, +0.097706] | [−0.016924, +0.112161] | **5/6** | −0.009163 | **False** |
| `R6B-R1` | R · H20 `T_REGIME_H20` (`±2%`) | `REGIME_FLOW`（純籌碼 `t-1`）vs `RB_FREQ` | 多類 Brier Skill | −0.015557 | ≥ 0.02 | [−0.025394, −0.005697] | **[−0.027859, −0.002648]** | 1/6 | −0.019178 | **False** |
| `R6B-R2` | R · H20 `T_REGIME_H20` (`±2%`) | `REGIME_DERIV`（純選擇權 `t`）vs `RB_FREQ` | 多類 Brier Skill | −0.005063 | ≥ 0.02 | [−0.010759, +0.001102] | [−0.012255, +0.002702] | 2/6 | −0.006633 | **False** |

- **主確認家族通過數**：**`0 / 4`**（`any_primary_formal_pass = False`）。
- **對照層全面一致**：`PRICE_CONTROL`、`CONTINUITY_CONTROL` 與 `CONTINUITY_PRICE_CONTROL` 共 12 項比較同樣 **`0 / 12`** 通過（`any_control_formal_pass = False`）；累計 **R04–R06B 共 25 項預先登錄主確認比較為 `0 / 25`**。

### 關鍵模型決策與折內診斷（`CRE_LONG_6F` × 經濟域，`n = 1,332`）

**軌道 V（H20 經濟波動風險）**：

| 模型 | Mean QLIKE | Pooled IC | Within-Fold Mean IC（逐折） | Cal Ratio | Tertile Risk Ratio |
| --- | ---: | ---: | --- | ---: | ---: |
| `VB0`（擴張均值） | 0.442439 | +0.0530 | 0.0000 | 1.5174 | 1.2051× |
| `VMX`（R04 多尺度 NNLS） | 0.324570 | +0.4754 | −0.0892（2 折負） | 1.3009 | 1.9263× |
| `QLIKE_HAR_CC`（R07A） | 0.332444 | +0.4444 | −0.0255（2 折負） | 1.3194 | 1.7651× |
| **`VMX+IV_SQ`**（加入 `TXO IV²`） | **0.289247** | +0.5280 | **+0.1665（6/6 折全正：`[+0.129, +0.122, +0.345, +0.332, +0.038, +0.033]`）** | 1.3066 | **2.5282×** |
| **`QLIKE_HAR_CC+IV`**（加入 `log TXO IV`） | **0.279039** | **+0.5339** | **+0.0968（5/6 折正）** | **1.2767** | **2.5063×** |

**軌道 R（H20 `BULL / FLAT / BEAR` 三態分類）**：

| 模型 | Mean MBS | Mean NLL | Balanced Acc | Macro F1 | Macro OVR-ECE | 預測類別次數 (BULL / FLAT / BEAR) |
| --- | ---: | ---: | ---: | ---: | ---: | :---: |
| `RB_FREQ`（擴張歷史頻率） | **0.662406** | **1.092882** | 0.2771 | 0.2128 | **0.0536** | 1,111 / 221 / **0** |
| `REGIME_SOFTMAX_EXP`（R07A 內生） | 0.666282 | 1.098364 | 0.3029 | 0.2361 | 0.0559 | 1,120 / 212 / **0** |
| `REGIME_FLOW`（純籌碼 `t-1`） | 0.672711 | 1.109129 | 0.2881 | 0.2159 | 0.0799 | 1,151 / 181 / **0** |
| `REGIME_DERIV`（純選擇權 `t`） | 0.665760 | 1.097813 | 0.2954 | 0.2211 | 0.0540 | 1,161 / 171 / **0** |
| `REGIME_ORTHO_ALL`（補充合併 `d=5`） | 0.676020 | 1.113986 | 0.2944 | 0.2253 | 0.0840 | 1,140 / 192 / **0** |

---

## 3. 兩項核心科學發現與敏感度拆解

### 發現一：方向硬停損觸發（`directional_kill_switch_triggered = True`）—— 單一 `0050` 方向預測窮盡否定

1. **正交籌碼與選擇權結構均無 H20 方向預測力**：
   - 純籌碼 `R6B-R1`（`−0.015557`、`1/6` 折正）與合併補充模型 `DIAG-R-ORTHO-ALL-VS-FREQ`（`−0.020552`、`1/6` 折正）之 Bonferroni 98.75% 上界皆**嚴格小於 0**（外樣本顯著劣化）；純選擇權 `R6B-R2`（`−0.005063`、`2/6` 折正）與 `REGIME_SOFTMAX_EXP`（R07A）亦無差異（`+0.000783`，`3/6` 折正）。
   - 所有軌道 R 模型於 **6/6 折內折 CV 全數退縮至最大懲罰 `alpha = 1.0`**，且在 1,332 個驗證日（實際發生 `329` 次空頭）中**預測 `BEAR` 次數皆為 `0` 次**。
2. **10 / 10 項軌道 R 敏感度消融全數為負**（徹底排除設計假象）：

| 敏感度消融（vs 對應 `RB_FREQ`） | 點估計 (MBSS) | 95% CI | 正折數 | 驗證意義 |
| --- | ---: | --- | :---: | --- |
| `DIAG-R-DC2-SAMEDAY-FLOW`（`DC2` 同日 `BFI82U`） | −0.015709 | [−0.0256, −0.0059] | 2/6 | 非 `t-1` 延遲造成；同日籌碼一樣顯著劣化 |
| `DIAG-R-DC2-SAMEDAY-ORTHO`（`DC2` 同日合併） | −0.020849 | [−0.0334, −0.0080] | 1/6 | 同日合併更差 |
| `DIAG-R-WARMUP60-FLOW` / `DERIV`（暖機 60 日） | −0.014474 / −0.005131 | [−0.0242, −0.0047] / [−0.0102, +0.0003] | 2/6 / 1/6 | 非 `WARMUP_R=120` 造成 |
| `DIAG-R-DERIV-MONTHLY-OI`（排除週選擇權 OI） | −0.005976 | [−0.0115, −0.00004] | 1/6 | 非週選佔比漂移造成 |
| `DIAG-R-DERIV-TAIEX-VRP`（改以 `TAIEX` 作 VRP 分母） | −0.005503 | [−0.0107, +0.00008] | 2/6 | 非 `TX_RV20` 定義造成 |
| `DIAG-R-DEALER-OFI` / `LEGACY-DOMESTIC-OFI` | −0.008872 / −0.003202 | [−0.0140, −0.0042] / [−0.0094, +0.0036] | 2/6 / 2/6 | 自營商或合併內資皆無邊際方向訊號 |
| `DIAG-VOLBAND-FLOW` / `DERIV`（波動帶三態標籤） | −0.009092 / −0.002775 | [−0.0184, −0.0006] / [−0.0086, +0.0034] | 2/6 / 2/6 | 結論不依賴固定 `±2%` 標籤門檻 |

### 發現二：前瞻 `TXO` 價平隱含波動具真實經濟訊號，惟 2024 台積電權重偏離使嚴格確認 `0/2`

1. **全專案最強波動排序與誤差突破**：
   - 加入 `13:45` `TXO` ATM IV 將經濟域 Mean QLIKE 壓至全專案新低：**`QLIKE_HAR_CC+IV = 0.279039`**、**`VMX+IV_SQ = 0.289247`**（相對免費內生 `VMX = 0.324570` 與 `VB0 = 0.442439`）。
   - **極具經濟說服力的結構證據**：`VMX+IV_SQ` 的非負最小平方法（NNLS）在 **6/6 折全數自動將歷史 `RV5`、`RV20`、`RV60` 權重清零（`0.0 / 0.0 / 0.0`）**，將 100% 動態權重（`0.4053–0.5202`）全數配給 `TXO_ATM_IV_DAILY_VAR`；並將長期困擾純內生風險模型的**折內 `mean_fold_ic` 從 `VMX` 的 `−0.0892` 暴升至 `+0.1665`（6/6 折全數嚴格為正）**、三分位風險比自 `1.93×` 升至 **`2.53×`**。
   - **跨模型基準與均值對照**：
     - `DIAG-V-QLIKE-IV-VS-VMX`（`QLIKE_HAR_CC+IV` vs `VMX`）：點估 **`+0.045531`**（`5/6` 折正：`[+0.0050, +0.2123, +0.0100, +0.0641, +0.0135, −0.0344]`），**95% CI `[+0.004074, +0.097585]` 嚴格 `> 0`**、**最小 LOFO `+0.011826 > 0`**，僅 Bonferroni 98.75% 下界 `−0.002876` 差 `0.0029` 未過嚴格多重檢定門檻。
     - 相對均值基準 `VB0`：`DIAG-V-QLIKE-IV-VS-VB0 = +0.163400`（`6/6` 折正、Bonf `[+0.022609, +0.357211]`）、`DIAG-V-VMX-IV-VS-VB0 = +0.153192`（`6/6` 折正、Bonf `[+0.022693, +0.343565]`）。
2. **100% 排除除息窗假象（與 R06 Core 相反）**：
   - 於 20 日**非除息一般交易日**（`n = 1,092`），`R6B-V1 = +0.070169`、`R6B-V2 = +0.040569`，改善幅度反較除息窗（`n = 240`：`−0.022869` / `+0.011455`）更高，證實 `TXO` 前瞻隱波訊號與除息無關。
3. **為何 2024（Fold 6）成為唯一負折並阻斷正式通過**：
   - `R6B-V1` 逐折為 `[+0.0071, +0.3633, +0.0080, +0.0319, +0.0074, −0.1013]`；`R6B-V2` 逐折為 `[+0.0249, +0.2554, +0.0098, +0.0418, +0.0069, −0.1301]`，**2019–2023 連續五年（`5/6` 折）全勝**。
   - 唯一失手的 **Fold 6（2024）** 背後具清楚經濟結構原因：2024 年台積電佔 `0050` 權重升逾 55%，單一 AI 龍頭波動放大超越加權指數（`TAIEX`）整體隱含波動，使 `TXO` 隱波相對 `0050` 實際波動偏低（Fold 6 `cal_ratio`：`VMX+IV_SQ` 達 `1.9031` vs `VMX` `1.6037`、`QLIKE_HAR_CC+IV` `1.7314` vs `QLIKE_HAR_CC` `1.4751`）。該單折負值導致剔除 2020 COVID（Fold 2）後 `min_lofo` 落至 `−0.0092`，並使 Bonferroni 98.75% 下界跨零。（有趣對照：在 `LEGACY_CORE_4F` `2021–2024` 較短訓練視窗下，`QLIKE_HAR_CC+IV` 甚至在 2024 單年也正勝 `QLIKE_HAR_CC` `+0.0072`，總計 `+0.0230`、min LOFO `+0.0109 > 0`。）
   - **紀律堅守**：儘管 `TXO` ATM IV 經濟訊號真實明確，我們嚴格遵守 `ADR-041` 事前規範，不事後調降門檻或排除 2024，確認 `R6B-V1/V2` 為 `0/2` 且 `volatility_external_search_closed = True`，維持 `Model-v0` 不升級。

---

## 4. R06-B 結案與硬停損關卡（Owner Decision Gate）

歷經 **R04 Stage B（`0/7`）、R05（`0/6`）、R06 Core（`0/4`）、R07A（`0/4`）與 R06-B（`0/4`）共 25 項預先登錄主確認比較（`0/25`）**，我們已用最高紀律窮盡驗證了單一 `0050` 的內生 OHLC、本地 `TAIEX`、現貨三大法人籌碼（`BFI82U`）與台指選擇權前瞻結構（`TX`/`TXO`）：

1. **正式結論一（永久結案）**：**單一 `0050` 未來 20 日 `BULL / FLAT / BEAR` 方向機率無法以可重現因果訊號穩定預測**（所有模型皆無法預測空頭且 10/10 敏感度消融全負）。依 `ADR-041` 硬停損條款，**永久終止單一 `0050` 方向訊號搜尋**，不再延伸 `R06-C`、融資融券、新聞情緒或更複雜 ML 模型。
2. **正式結論二（唯一可靠資產）**：**20 日波動風險狀態持續性（免費內生 `VMX`／`QLIKE_HAR_CC` 皆 `6/6` 折勝 `VB0`；加入 `TXO` 前瞻隱波更將折內 IC 推升至 `+0.1665`、`6/6` 折正、三分位風險比 `2.53×`）是跨五輪實驗中唯一獲強力實證支持之可預測結構**。

依 `ADR-041` 硬停損規範，維持 **`Model-v0` 不升級、原准入矩陣不動、`E09` 正式 holdout 維持鎖定空白**，並於此關卡僅呈現兩條合規後續路徑供 Owner 裁定：

1. **`R06B-CLOSE-A`｜結案 R06-B 並啟動 `R07B`（務實波動目標曝險管理經濟驗證）**（*推薦：將已驗證之波動風險引擎轉化為扣稅與 `2×` 摩擦下之回撤防禦價值*）
   - 正式放棄預測 `BEAR` 方向，改測試低自由度**波動目標曝險縮放規則**（高波動降倉、常態滿倉）於整股含 `0.1%` 賣稅與 `2×` 摩擦之 `0050`／現金帳本上，能否實質壓低空頭最大回撤並提升淨 Sharpe／Calmar（對照買進持有 `B1`、曝險配對 `B4` 與 `Model-v0`）。
   - **主引擎與對照配置（零新增外部資料下載）**：以 **零維護成本之純內生 `VMX`／`QLIKE_HAR_CC` 為主候選**，並重用已凍結封存之 **`QLIKE_HAR_CC+IV`／`VMX+IV_SQ`** 作為可選對照，直接量化 `TXO` 折內風險排序優勢（`IC +0.1665`）在真實交易成本後是否值回維運成本。先提交 `R07B` 設計提案與獨立審查，核准後始執行。
2. **`R06B-CLOSE-B`｜正式結案並終止單一 `0050` 研究（選項 C）**（*最簡潔收尾，零新增研究與維護成本*）
   - 依 `ADR-041` 雙硬停損條款正式結案單一 `0050` 訊號研究，完整歸檔 R04–R06B 全部可重現科學證據與活體儀表板，不消耗正式 `E09` holdout（未來若有需求，再另案依 `FR-01` 啟動多檔 ETF 橫斷面面板以突破單標的檢定力天花板）。
