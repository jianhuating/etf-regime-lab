# R06 增量資訊來源稽核與實驗設計草案（v1.1-draft · 獨立審查修訂版）

- **日期**：2026-12-09（台北）
- **版本歷程**：`v1.0-draft` → 經唯讀對抗式稽核（[r06-design-review.md](r06-design-review.md)）指出 **2 項 Critical**、**2 項 Moderate** 與 **3 項 Minor** 缺口 → 全數修訂為本版 **`v1.1-draft`**（待 Owner 裁定 **R06 實作核准關卡**；目前尚未撰寫 `scripts/r06_*.py`、未下載任何外部資料、未執行 R06 模型）。
- **前置依據**：[ADR-032](../decisions/ADR-032.md) · [ADR-033](../decisions/ADR-033.md) · [ADR-034](../decisions/ADR-034.md) · [ADR-035](../decisions/ADR-035.md) · [ADR-036](../decisions/ADR-036.md)
- **證據層級與不變項**：`evidence_tier = CRE_DEVELOPMENT_ONLY` · `strict_pit_certified = False` · `new_strict_pit_observations = 0`；原 `config/r04a/dataset-admission-matrix.csv` 不變（SHA-256 `9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066`）、`Model-v0`（`m4b-baseline`）與 `P2 = AUDIT_ONLY` 不變、受保護主線 `31b525a` 不變、正式 E09 holdout 維持空白。

---

## 1. 研究背景與核心假說

R04 Stage B（`0/7` 正式通過，[r04-stage-b-handoff.md](r04-stage-b-handoff.md)）與 R05（`0/6` 正式通過，[r05-handoff.md](r05-handoff.md)）已從實證上窮盡 `0050` 單一資產純 `P0/P1` 價格特徵的線性與下行預測訊號：
- **報酬**：H20 線性動能 `RM5/RM20/RM60/RMX` 對 `RB1`（擴大視窗均值）全數負 MSE skill（`−0.0012` 至 `−0.0119`）。
- **波動／風險**：多尺度 NNLS `VMX` 對 `VM20`（`+0.023686`、`5/6` 折正、Bonferroni 下界 `−0.007359`）與下行半變異數 `SM_MULTI` 對 `SM_RVN20`／`SB0`（`+0.029038`／`+0.069972`、`5/6` 折正、Bonferroni 下界 `−0.005877`／`−0.009251`）呈現穩健方向性排序（`IC = 0.294–0.519`），但單靠 `0050` 自身過去價格仍略差臨門一腳，無法跨過嚴格 Bonferroni 檢定。

**R06 核心假說**：在不增加高維參數（`<= 3` 個低自由度因果構念）、不違背 **Free-first／個人非商業條款**且不重下載 `0050` OHLCV 的前提下，納入與 `0050` 同在 **DC1（18:00 Asia/Taipei）** 前已定盤之**大盤相對與跨斷面結構資訊（`TAIEX` 加權指數日收盤）**，能否為已存在純價格基準（`VMX`、`SM_MULTI`、`RB1`）帶來跨越嚴格統計門檻的**純增量預測資訊**？

---

## 2. Stage A · Free-First 增量資訊來源資格稽核表

依 [ADR-036](../decisions/ADR-036.md) 授權之 `R06-1A`，針對無需付費授權之本地封存資料、TWSE 官方口徑與免費公開外部來源進行逐一查核：

| 候選來源／欄位 | 來源路徑／公開端點 | 覆蓋期間與實測完整度（對齊 `2015-05-04..2024-12-31` 共 2,364 日） | DC1（18:00 Taipei）因果性與時段口徑 | Free-first／條款與授權稽核 | 處置 |
| --- | --- | --- | --- | --- | --- |
| **1. 本地已封存 `TAIEX` 日收盤（大盤加權股價指數）** | `2015-05-04..2017-12-29`（659 日）：`../owner/benchmark/r03a-v1.0/raw-snapshots/calendar-201505..201712.1.raw`（TWSE `FMTQIK` 欄位 `發行量加權股價指數`，已列於 `r03a-v1.0/SHA256SUMS`）<br>`2018-01-02..2024-12-31`（1,705 日）：`../owner/data/0050-m3b-v1/calendar.json`（`stock_id='TAIEX'`, `close`，已列於 `0050-m3b-v1/SHA256SUMS` `90e993...`） | **2,364 / 2,364 日完全重疊**（缺漏 `0`、多餘 `0`、全為正值；接縫 `2017-12-29` 收盤 `10642.86` 與 `2018-01-02` `close - spread = 10710.73 - 67.87 = 10642.86` **差距 `0.0`**；日對數報酬落於 `[−0.0872, +0.0617]`）。註：2018–2024 承繼既有供應商彙編口徑（同 `0050-m3b-v1`） | TWSE 13:30 集中市場收盤定價（領先 DC1 **4.5 小時**）；純價格指數無除息前瞻或盤後交易雜訊 | **零外部下載**；完全來自已簽章本地封存檔案，符合個人非商業研究範圍 | **ADMITTED（R06 主候選，zero-download）** |
| **2. 本地大盤成交股數／金額／筆數與指數漲跌點** | 同上兩處本地檔案（`Trading_Volume`、`Trading_money`、`Trading_turnover`、`spread`） | `0050-m3b-v1/calendar.json` 於 **2018-09 全月共 19 個交易日（`2018-09-03..2018-09-28`）全數為 `0`**；且 TWSE `FMTQIK` 口徑包含普通、盤後定價與零股成交 | 雖於盤後可得，但本地存在 19 日系統性缺零且 2015–2017 與 2018–2024 盤後／零股彙總定義未調和 | 本地即缺漏且時段混合 | **REJECTED**（禁止作為 R06 特徵） |
| **3. `0050` 個股成交量（TWSE `STOCK_DAY` ／ `0050-m3b-v1` `volume`）** | `../owner/benchmark/r03a-v1.0/` 與 `../owner/data/0050-m3b-v1/bars.csv`；TWSE 官網 `STOCK_DAY` 備註 | 依 TWSE 官方說明，`STOCK_DAY` 日成交量同時彙總普通交易、盤中／盤後零股、盤後定價交易（14:30）及鉅額交易，並未於同表提供分離欄位；`0050-m3b-v1` 既有供應商 `volume` 亦未通過時段口徑調和 | `volume` 無法在歷史資料上一致剝離 2020-10-26 盤中零股變革前後及盤後定價時段之結構斷裂 | 延續 [ADR-032](../decisions/ADR-032.md) `CRE-4` 隔離決定 | **EXCLUDED**（維持排除） |
| **4. 本地 `00632R`（元大台灣 50 反 1）日價格** | `../owner/data/00632R-m4b-v1/` | 僅覆蓋 2018–2024 視窗，缺少 2015–2017 訓練期，無法支援 `CRE_LONG_6F` | 且為同一底層指數的反向衍生 ETF，非獨立市場來源 | 本地既有但不完整 | **REJECTED** |
| **5. FRED 免費公開總經／波動序列（`VIXCLS`、`T10Y2Y`）** | St. Louis Fed FRED API（`VIXCLS`、`T10Y2Y`） | 涵蓋 2015–2024（需另處理美／台假日錯日對齊） | **因果時序風險**：`VIXCLS` 雖對應美股 16:00 EST，但 FRED 常於美東隔日 01:00–08:30 EST（**台北當日 14:00–21:30**）始發布批次更新，接近或晚於 **DC1 18:00 Taipei** | **條款明確禁止**：FRED 最新使用條款明文禁止使用 FRED 資料或 API **開發或訓練統計／機器學習模型**，且 `VIXCLS` 受 CBOE 第三方版權限制 | **REJECTED**（條款與發布時窗均不合規） |
| **6. TWSE 公開三大法人買賣超（`BFI82U` 大盤／`T86` 個股）** | TWSE `/rwd/zh/fund/BFI82U`（大盤合計）、`/rwd/zh/fund/T86`（個股彙總） | 公開歷史可回溯，但需額外執行 **約 2,364 次 HTTP 抓取**與限速重試，且 `T86` 於 2017–2018 年間曾調整欄位結構 | 大盤表 `BFI82U` 約台北 **15:15–15:30** 發布、個股 `T86` 約 **16:00–16:30** 發布，均穩定早於 DC1（18:00） | TWSE 公開網站條款允許非商業個人／學術延遲研究（嚴禁商業轉發） | **DEFERRED（可選擴充軌道 `R06-B`）**：本輪核心 R06 優先用盡免抓取本地 `TAIEX`，僅當 Owner 另行核准有界抓取時始作為備援步驟 |

**Stage A 結論**：在不重下載 `0050` OHLCV 且嚴守 Free-first 與 DC1 的前提下，**本地已封存 `TAIEX` 日收盤（2,364 日，13:30 台北收盤，接縫差距 `0.0`）** 是唯一同時具備零額外網路成本、完整覆蓋 `2015-05-04..2024-12-31`、無條款障礙且 `100%` 通過 DC1 因果檢核之增量資訊源。

---

## 3. 驗證基線、低自由度特徵與模型規格（鎖定 `<= 3` 增量構念）

### 3.1 資料基線、執行前完整性閘門（`verify_taiex_panel`）與折次計畫

- **執行前 `verify_taiex_panel()` 強制閘門**（彌補 close-only 序列無法套用 OHLC `check_cre3_price_and_stitch` 之缺口，採 fail-closed）：
  1. 執行 `verify_sha256sums(PRIOR_R03A)` 與 `verify_sha256sums(CORE_DIR)` 驗證所有 `calendar-*.1.raw` 與 `calendar.json` 檔案雜湊。
  2. 確認拼接之 `2,364` 日 `TAIEX` 日期集合與 `0050-cre-long-2015-2024` 完全相等（`set(taiex_dates) == set(cre_dates)`、`len == 2364`）、無缺失／無重複，且每筆 `close` 為有限正數（`math.isfinite(c) and c > 0`）。
  3. 確認 `2017-12-29`（`FMTQIK`）與 `2018-01-02`（`calendar.json`）接縫：`abs((c_20180102 - spread_20180102) - c_20171229) <= 1e-6`，且接縫日簡單報酬絕對值 `<= 0.10`。
  4. 於 `r06-summary.json` 明確標註 2018–2024 `TAIEX` 承繼 `0050-m3b-v1` 既有供應商彙編口徑（`evidence_tier = CRE_DEVELOPMENT_ONLY`）。
- **評估視窗與折次（與 R04 Stage B／R05 完全一致）**：
  - 主評估集：**`CRE_LONG_6F`**（`0050-cre-long-2015-2024` + 同日對齊 `TAIEX`；2015-05-04 起擴張訓練，2019–2024 六個年度驗證折）。
  - 連續性對照集：**`LEGACY_CORE_4F`**（`0050-m3b-v1` + `calendar.json` `TAIEX`；2018-01-02 起訓練，2021–2024 四個年度驗證折，內部純採 `calendar.json` 同源資料作為跨時期與去接縫穩健性對照）。
- **DC1 與暖身**：決策時鐘固定 `DC1`（18:00 Asia/Taipei）；暖身 `WARMUP_L = 60`（索引 `idx >= 60`，共 2,304 個可用錨點日，無前向回借）；折界清除與經濟域成熟度檢定完全沿用 `scripts/r04_stage_b.py`（軌道 X1／X3：`exit_date = dates[i + 21]`、`observation_end_ts = exit_date 09:00+08:00`，`n = 1,332`）與 `scripts/r05_downside.py`（軌道 X2：`obs_end_date = dates[i + 20]`、`observation_end_ts = obs_end_date 13:30+08:00`，`n = 1,338`）。
- **契約隔離原則**：不修改凍結之 `scripts/r04_cre.py`、`scripts/r04_stage_b.py`、`scripts/r05_downside.py` 或 `config/r04a/dataset-admission-matrix.csv`。R06 白名單為既有 `0050` `P0/P1` 價格特徵（`M5/M20/M60/RV5/RV20/RV60/RVN20`）＋下述 3 項 `TAIEX` 收盤衍生構念；`volume`、股息預測特徵與 `P2` 維持嚴格禁止。

### 3.2 三項低自由度因果增量構念（全由 `<= i` 收盤價推導）

令 $P_s = C^{(0050)}_s$、$I_s = C^{(\text{TAIEX})}_s$，且日簡單價格報酬率延續 R04／R05 統一口徑：
$$r^{(0050)}_s = \frac{P_s}{P_{s-1}} - 1, \qquad r^{(\text{TAIEX})}_s = \frac{I_s}{I_{s-1}} - 1$$

1. **大盤 20 日實現變異數（`MKT_RV20`）**：
   $$\text{MKT\_RV}_{20}(i) = \frac{1}{20}\sum_{k=0}^{19} \left(r^{(\text{TAIEX})}_{i-k}\right)^2$$
   - 於 **NNLS 模型（軌道 X1／X2）** 直接以日變異數尺度 `MKT_RV20` 輸入（與 `RV20` 同為 $\sim 10^{-4}$ 非負量綱）；於 **Ridge 模型（軌道 X3）** 採對數壓縮尺度 $\text{LOG\_MKT\_RV}_{20}(i) = \frac{1}{2}\ln(\text{MKT\_RV}_{20}(i) + 10^{-12})$ 緩解右偏槓桿。

2. **ETF–大盤 20 日追蹤離散度／特質變異數（`DISP20`）**：
   $$\text{DISP}_{20}(i) = \frac{1}{20}\sum_{k=0}^{19} \left(r^{(0050)}_{i-k} - r^{(\text{TAIEX})}_{i-k}\right)^2$$
   - 於 **NNLS 模型（軌道 X1／X2）** 輸入 `DISP20`；於 **Ridge 模型（軌道 X3）** 採 $\text{LOG\_DISP}_{20}(i) = \frac{1}{2}\ln(\text{DISP}_{20}(i) + 10^{-12})$。

3. **0050 相對大盤 20 日強弱價差（`RS20`）及其單側弱勢壓力項（`RS20_NEG_SQ`）**：
   $$\text{RS}_{20}(i) = \left(\frac{P_i}{P_{i-20}} - 1\right) - \left(\frac{I_i}{I_{i-20}} - 1\right) = M^{(0050)}_{20}(i) - M^{(\text{TAIEX})}_{20}(i)$$
   - 於 **Ridge 報酬模型（軌道 X3）** 直接輸入有號價差 `RS20(i)`；於非負限制 **NNLS 模型（軌道 X1／X2）** 採用同構念導出之非負弱勢壓力項 $\text{RS20\_NEG\_SQ}(i) = \frac{1}{20}\max(-\text{RS}_{20}(i), 0)^2$（與 `RV20`/`MKT_RV20` 同屬日變異數尺度，且經 `1e4` 縮放後條件數一致），無需新增第 4 個獨立變數。

> **除息非對稱性揭露（M1 處置）**：受 `CRE-4` 與 `P2 = AUDIT_ONLY` 規範限制，`P_s` 為未除息調整之 `P0/P1` 收盤價（每年 1 月、7 月兩次除息日機械下調約 1.5%–3.5%），而 `TAIEX` 為 6–8 月逐步反映成分股除息之純價格指數，使跨日窗口含有 `0050` 除息日之 `RS20`／`DISP20` 帶有非經濟現金流落差。該價格已於 `DC1(t)` 前實現故無前瞻洩漏，本設計另於補充診斷新增**除息窗敏感度分析**（分開報導過去 20 日含 vs 不含 `0050` 除息日錨點之特徵與誤差差異）。

### 3.3 固定確定性模型與求解規格（禁止事後調參）

1. **軌道 X1 — H20 持有期實現變異數（`economic_open_risk` 主／`open_risk` 價格對照，`n = 1,332`）**：
   - 基準：`VB0`（訓練均值）、`VMX`（`[1, RV5, RV20, RV60]` 精確 $2^4$ NNLS，R06 單元測試強制驗證無縮放 `fit_nnls` 與 $\times 10^4$ 縮放還原 `fit_nnls_scaled` 於 `VMX` 上數值等價）。
   - 候選 `VMX+TAIEX_3F`：於 `[1, RV5, RV20, RV60, MKT_RV20, DISP20, RS20_NEG_SQ]`（$p = 7$、$2^7 = 128$ 子集）執行精確全域 $2^p$ active-set NNLS（$\times 10^4$ 斜率縮放還原，`max_p = 8`，`PRED_FLOOR = 1e-8`，`qlike_loss_monotonic`）。

2. **軌道 X2 — H20 下側半變異數（`economic_open_semivar` 主／`open_semivar` 價格對照，`n = 1,338`）**：
   - 基準：`SB0`（訓練均值）、`SM_MULTI`（`[1, RV5, RV20, RV60, RVN20]` $\times 10^4$ 縮放精確 $2^5$ NNLS）。
   - 候選 `SM_MULTI+TAIEX_3F`：於 `[1, RV5, RV20, RV60, RVN20, MKT_RV20, DISP20, RS20_NEG_SQ]`（$p = 8$、$2^8 = 256$ 子集）執行精確全域 $2^p$ active-set NNLS（$\times 10^4$ 斜率縮放還原）。

3. **軌道 X3 — H20 經濟含息超額報酬（`T2-X-ER` 主／`T2-X` 價格對照，`n = 1,332`）**：
   - 基準：`RB1`（擴大訓練折均值 $\bar{y}_{\text{train}}$）；非確認補充對照增列同規格 Ridge 收縮之純價格 `RET_M20`（`[M20]`）以區隔「大盤相對訊號」與「單純 `M20` 嶺收縮」效果。
   - **比例尺度 L2 嶺回歸 `fit_ridge_l2`**：為使各擴張訓練折樣本數 $N \in [640, 2050]$ 下保有尺度無關之一致收縮比率 $\frac{1}{1+\alpha}$，採用平均 MSE 搭固定比例懲罰 $\alpha$（等價於總平方誤差加 $\lambda = \alpha N$）：
     $$J_{\text{Ridge}}(w, b) = \frac{1}{N}\sum_{i=1}^N \left(y_i - b - z_i^T w\right)^2 + \alpha \|w\|_2^2$$
     其中 $z_i$ 為該擬合折內獨立計算（`ddof=0`，`std > 1e-12 else 1.0`）之標準化特徵，截距不懲罰故 $\hat{b} = \bar{y}_{\text{fit}}$，斜率封閉解 $\hat{w} = \left(\frac{1}{N}Z^T Z + \alpha I_d\right)^{-1}\left(\frac{1}{N}Z^T(y - \bar{y})\right)$（對正交標準化特徵之收縮為 $\frac{1}{1+\alpha}$：$\alpha \in \{4.0, 1.0, 0.25, 0.05\}$ 分別對應 **80%、50%、20%、4.8%** 強力收縮至溫和收縮）。
   - **嚴格淨化擴張 5 區塊／4 內驗證折 CV（零內洩漏規格）**：
     1. 僅於當前**已通過外折成熟門檻之 `train_idxs`**（依時間嚴格遞增排序，長度 $n_{\text{outer}}$）上，依決定性切點 `cuts = [(k * n_outer) // 5 for k in range(6)]` 切分為 5 個連續不重疊區塊 `B0, B1, B2, B3, B4`。
     2. 建立 4 個擴張內折 $k \in \{1, 2, 3, 4\}$：令 `inner_val_k = Bk`、`inner_val_begin = targets[Bk[0]]["anchor_date"]`；計算內折交易日截止時點 `inner_sessions = [d for d in dates if train_start <= d < inner_val_begin]`、`inner_cutoff = local_at(inner_sessions[-1], "18:00")`；令 `inner_train_k` 僅保留同時滿足 `idx < Bk[0]`、`targets[idx]["exit_date"] < inner_val_begin`，且當 `domain == "economic"` 時通過 `economic_label_mature(targets[idx]["observation_end_ts"], targets[idx]["event_avails"], inner_cutoff)` 之樣本。
     3. **內折獨立標準化與均值**：於每個 `inner_train_k` 內部獨立重算 $(\mu^{(k)}, \text{scale}^{(k)}, \bar{y}^{(k)})$ 並擬合 `fit_ridge_l2(..., alpha)`，再以此轉換並預測 `inner_val_k`（完全禁止沿用外折統計量）。
     4. **退回防護與平手規則**：若任一內折滿足 `len(inner_train_k) < 60 or len(inner_val_k) < 20`，決定性退回固定 $\alpha = 1.0$；否則遍歷降冪排序候選 $\alpha \in [4.0, 1.0, 0.25, 0.05]$，取跨 4 內折總平方誤差最低者（嚴格小於 `<` 更新，平手時優先選擇**較大 $\alpha$／較強收縮**），最後以外折完整 `train_idxs` 獨立重算 $(\mu, \text{scale}, \bar{y})$ 並以選出之 $\alpha^*$ 擬合預測外折驗證集。
   - **候選模型**：`RET_RS20`（`[RS20]`，$d=1$）、`RET_TAIEX_3F`（`[RS20, LOG_MKT_RV20, LOG_DISP20]`，$d=3$）。

---

## 4. 四項純增量確認比較家族、統計門檻與嚴格隔離準則

### 4.1 主確認家族（`FAMILY_SIZE = 4`，`PRIMARY_CONFIRMATORY` · `CRE_LONG_6F` × 經濟域 × 主區塊 `60`）

為杜絕 `VMX` 或 `SM_MULTI` 既有純價格優勢在 `TAIEX` 零邊際貢獻時造成假性歸因通過（C1 修訂），主確認家族嚴格僅保留 **4 項純增量邊際比較**（雙側 Bonferroni `1 - 0.05/4 = 98.75%` 信賴區間，分位 `0.00625 / 0.99375`）：

| 比較 ID | 軌道與目標 | 候選模型 vs 純基準／現行最強模型 | 評估指標 | 點估門檻 | 主區塊／敏感度 |
| --- | --- | --- | --- | ---: | :---: |
| `R6-V1` | X1 · H20 `economic_open_risk`（`n=1,332`） | `VMX+TAIEX_3F` vs `VMX` | 平均配對 QLIKE 改善 | $\ge 0.01$ | `60`（`40 / 80`） |
| `R6-S1` | X2 · H20 `economic_open_semivar`（`n=1,338`） | `SM_MULTI+TAIEX_3F` vs `SM_MULTI` | 平均配對 QLIKE 改善 | $\ge 0.01$ | `60`（`40 / 80`） |
| `R6-R1` | X3 · H20 `T2-X-ER`（`n=1,332`） | `RET_RS20` vs `RB1` | 相對 `return_mse_skill` | $\ge 0.02$ | `60`（`40 / 80`） |
| `R6-R2` | X3 · H20 `T2-X-ER`（`n=1,332`） | `RET_TAIEX_3F` vs `RB1` | 相對 `return_mse_skill` | $\ge 0.02$ | `60`（`40 / 80`） |

> **補充非確認對照（`SUPPLEMENTARY_DIAGNOSTIC`，不計入 `any_primary_formal_pass`）**：固定輸出 `DIAG-V-VS-MEAN`（`VMX+TAIEX_3F` vs `VB0` 與 `VMX` vs `VB0`）、`DIAG-S-VS-MEAN`（`SM_MULTI+TAIEX_3F` vs `SB0` 與 `SM_MULTI` vs `SB0`）及 `DIAG-R-M20`（`RET_M20` vs `RB1` 與 `RET_RS20` vs `RET_M20`）。

### 4.2 推論協議、對照隔離、產物清單與失敗停損門檻

- **重抽與池化指標口徑**：`seed = 20261209`、`B = 5,000` 次折內環狀區塊重抽（主區塊 `60`、敏感度 `40 / 80`），採 `r05_downside.circular_block_bootstrap_r05` $O(1)$ 前綴和加速結構。`return_mse_skill` 採跨折池化平方誤差比值 `1 - sum(cand_sq*) / sum(ctrl_sq*)`（對齊 `r04_stage_b.circular_block_bootstrap`）；`qlike_gain` 採 `(sum(ctrl_qlike*) - sum(cand_qlike*)) / total_n`；同時報告 95% 雙側區間與 Bonferroni `98.75%` 區間。
- **四項全成立正式通過準則**：(1) 點估 $\ge$ 門檻；(2) Bonferroni `98.75%` 下界 $> 0$；(3) 至少 `75%` 驗證折為正（`>= 5/6` 或 `>= 3/4`）；(4) 全部 leave-one-fold-out 最小估計值 $> 0$。另單獨報導 `bonf_low >= threshold`。
- **嚴格分層隔離**：僅 `CRE_LONG_6F` × `economic` × 主區塊 `60` 上述 4 項計入 `any_primary_formal_pass`。純價格對照標記為 `PRICE_CONTROL`；`LEGACY_CORE_4F` 標記為 `CONTINUITY_CONTROL` / `CONTINUITY_PRICE_CONTROL`，兩者皆不計入 R06 正式通過。
- **核准實作後預期輸出產物（5 檔，全數帶 `evidence_tier=CRE_DEVELOPMENT_ONLY`、`strict_pit_certified=False`）**：
  1. `r06-primary-comparisons.csv`（含 4 主確認與各對照層 `bonf9875_low`、`bonf9875_high` 及門檻判定）
  2. `r06-fold-breakdown.csv`（含每折驗證指標及各折選出之 Ridge $\alpha^*$）
  3. `r06-decision-diagnostics.csv`（含 Spearman IC、三分位報酬差／風險比、校準比、`TAIEX` NNLS 非零權重頻次）
  4. `r06-predictions.csv.gz`（全折逐日預測、實際值與單筆損失）
  5. `r06-summary.json`（含 `verify_taiex_panel` 雜湊與接縫證明、`SUPPLEMENTARY_DIAGNOSTIC` 雙基準與 `RET_M20` 對照、除息窗敏感度診斷、`any_primary_formal_pass`、`frozen_dataset_admission_matrix_sha256` 與 `e09_holdout_untouched=true`）
- **負向結果與擴充關卡**：若 `0/4` 正式通過，誠實結論本地已封存 `TAIEX` 結構構念未突破既有純價格上限並維持 `Model-v0`。屆時僅可由 Owner 裁定是否啟動有界外部抓取（**`R06-B`**：TWSE `BFI82U` 大盤三大法人買賣超），或直接總結進入後續研究結論／`Model-v0` 處置關卡。嚴禁於本階段執行策略回測、槓桿最佳化或接觸正式 E09 holdout。
