# Living study notes

## 2026-12-05 — M0 scaffold
- Key insight from Deep Research: turning-point detection, portfolio mapping and execution are distinct problems. A market regime can be neutral without forcing a trade; an invalid signal is not a valid neutral signal.
- The source article suggests hypotheses, not a reproducible algorithm. Reported performance has not been independently established.
- Proposed research order: simple causal baselines → feature ablation → state policy/model → actual product execution/costs → frozen validation → paper replay.
- Reuse of prior ETF research is desirable but has not been assessed because the existing implementation was not inspected.
- No experiments run yet. Next: M1 decision review with owner.

## Append per milestone / experiment
Date, question, evidence/run IDs, observation, interpretation, contrary evidence, limitation, decision, and next hypothesis. Distinguish observations from explanations. Include unsuccessful experiments and changed assumptions.

## 2026-12-05 — M1A synthetic ledger

E00 synthetic evidence is recorded in the run registry and M1A acceptance
tests. The initial case ended at TWD 1,000 cash, 800 buy-and-hold NAV, and
620 timing NAV. Mapping timing to SYN-B halved the fill quantity in the
frozen example and produced the same NAV path. The two TWD 1 fills lowered
timing NAV to 618. The corporate case preserved NAV at the split and ended
at TWD 1,300 after payment, with 200 shares and TWD 100 cash.

The unavailable-open case shows why a pending target must be reconsidered
after each close. Carrying the day-two buy through the day-three cash
signal would create an invalid day-four entry. Prefix runs preserved
all earlier decisions and balances. These fixtures validate event order
and reconciliation. Historical coverage, realizable costs, rights and
performance remain open for the full M1 gate.

## 2026-12-06 · M2 研究整合紀錄

- M1 的 E00、凍結候選、基準與驗收結果已覆核。四個月 0050 試跑支持可重現性，樣本不足以評估策略優勢或衰減。
- Regime Transition、Trend Reversal、Local Peak/Trough 的持續性、時間定位與確認延遲各異。用不同評估分母與事件配對規則。
- 主要風險為未來資料洩漏、停牌使視窗不連續、類別不平衡、相鄰事件標籤重疊、短樣本、重複試驗及把 ETF 成交量誤當流動性或擁擠度。
- 研究整合可追溯至 ADR-009、R13–R17 與 M2 決策審查。尚未執行 M2 或研究 holdout。

## 2026-12-07 · E06 模型比較

0050 單一開發樣本的四折比較支持保留固定規則。模型 balanced accuracy
為 48.24%，規則為 46.98%；模型未達增益、信賴區間及回撤門檻。
兩軌對齊的 1,902 筆驗證列分類一致。經濟報表口徑與整合取捨見
ADR-012。Holdout 仍待 Owner 另行配置。

## 2026-12-07 · E08 交易摩擦

0050 開發診斷顯示固定規則相對曝險配對的優勢在雙倍摩擦下反轉。
兩軌同期間的逐日持股、現金、NAV 及成交一致。曝險配對使用每折訓練
帳本估計權重，驗證期仍可能有曝險差異。稅費未建模且 holdout 未使用。
見 ADR-013 與 ADR-014。

## 2026-12-07 · E07 反向 ETF 映射

0050 開發四折中，將 BEAR 的現金換成 00632R 在含稅基本成本下全部
落後原規則，平均淨報酬為 −8.96% 對 5.19%。兩軌延遲成交差異已
定位至仍有效的賣出腿計數。E07 保留未槓桿固定規則。見 ADR-016。

## R04 Stage A

歷史精確發布及版本為目前資料限制。DC1 提供名義緩衝，尚不能改變資料資格。

## 2026-12-09 · R04 Temporal Evidence Contract Amendment（ADR-032）

- **觀察**：本機 `2015-05-04`–`2017-12-29`（659 交易日）TWSE `STOCK_DAY` 與 FinMind 5 欄共 3,295 欄全數 `EXACT_MATCH`（0 `VENDOR_ONLY`、0 `PITX`），銜接 `0050-m3b-v1`（`2018-01-02`–`2024-12-31`，1,705 日）形成連續 **2,364 日**長歷史子集；期間 18/18 件現金股息皆具 MOPS 最終金額 T3 公告時間戳（`14:10:13` 至 `17:57:49+08:00`，最緊邊界 `2019-01-17T17:57:49+08:00` 距 DC1 18:00 差 131 秒，DC0 覆蓋 0/18、DC1 覆蓋 18/18）。反之，`2010-01-04`–`2015-04-30` 含 7 月缺 OHLCV／8 月缺日曆、245 未知日、285 `PITX`、140 `VENDOR_ONLY` 及 5 件缺 `C3` 股息。
- **對抗式稽核修正**：唯讀子代理指出 `0050-m3b-v1`（2018–2024）為凍結 FinMind OHLC + 14/14 證交所股息核對（未逐日比對 TWSE `STOCK_DAY`），以及 `C4=0/9` 下須禁止股息進入預測特徵層。
- **決策（ADR-032）**：Owner 核准 CRE／Strict PIT 雙層架構與 DC1（18:00），以 `LEGACY_CORE_VENDOR_OHLC_UNRECONCILED` 誠實標註 2018–2024 來源譜系、驗證 `2017-12-29 → 2018-01-02` 銜接縫、排除前段缺口與 `volume`／股息主特徵，不升級原 Strict PIT 判定。下一關卡為 CRE 驗收結案與 Stage B 啟動審查。

## 2026-12-09 · R04 Stage B（ADR-033）

- **觀察**：於 `CRE_LONG_6F`（`2015-05-04–2024-12-31`，H20 `n=1,332`）與 `LEGACY_CORE_4F`（2018–2024，H20 `n=887`）完成 7 項主比較及 H5 參照，196 項離線測試與兩次 replay 一致。主集經濟域 `P-R1..P-R4` MSE skill 為 `−0.0012` 至 `−0.0119`（Spearman IC `−0.129` 至 `−0.270`）；`P-V1`（`VB20/VB0`）QLIKE 改善 `+0.1078`（4/6 折正、IC `0.519`、三分位風險比 `2.63x`）；`P-V3`（`VMX/VM20`）QLIKE 改善 `+0.0237`（5/6 折正、min LOFO `+0.0151`），但 Bonferroni 99.286% 下界為 `−0.0074`。
- **限制與決策**：7 項比較正式通過數為 `0/7`，均屬 `CRE_DEVELOPMENT_ONLY`。維持預先登錄標準不升級任何線性模型，保留 Model-v0 與正式 E09 holdout 空白；下一步進入 R04 結案與 R05（下行與風險目標）範圍審查。

## 2026-12-09 · R05 下行與風險目標（ADR-034 / ADR-035）

- **觀察**：於 `CRE_LONG_6F` 與 `LEGACY_CORE_4F` 完成 D1（H5 `T3-X-ER`，`n=1,428`、事件率 21.3%）與 D2（H20 `economic_open_semivar`，`n=1,338`、`zeros=0`）實作與 `B=5,000` 區塊重抽（`200 passed`、重跑逐位元一致）。D1 `LR_RV20/LR_RVN20/LR_MULTI` 雖略提升排序（ROC-AUC `0.493 → 0.556`），但跨折基底發生率漂移（5.5%–39.0%）使 `ECE` 惡化、Brier Skill 全負（`−0.0058` 至 `−0.0274`）。D2 `SB_RVN20` 嚴重遜於訓練均值 `SB0`（`R5-S1 = −0.3485`）；`SM_MULTI` 雖在 `5/6` 折勝過 `SM_RVN20`（`+0.0290`）與 `SB0`（`+0.0700`），但 Bonferroni 99.167% CI 下界分別為 `−0.0059` 與 `−0.0093`，主確認家族 `0/6` 通過（對照組 `PRICE_CONTROL`/`CONTINUITY_CONTROL` 之 `R5-S2` 過關僅反映 `SB_RVN20` 基準過弱）。
- **決策**：嚴守不升級準則，保留 `Model-v0` 與正式 E09 holdout 空白，並預備進入 **R06（增量資訊研究）** 審查。

## 2026-12-10–11 · R06 Core 實證結案、跨輪內生盲點稽核與 R07 設計審查（ADR-037 / ADR-038）

- **觀察（R06 Core）**：零下載本地 `TAIEX` 日收盤（2,364 日、接縫差 `0.0`）於 `CRE_LONG_6F` 經濟域 4 項純增量主確認比較為 **`0/4`**（對照層 `0/12`）；`R6-V1`/`R6-S1` 表面改善高度集中於 20 日除息窗（`n=240`：`+0.0887`/`+0.1739`），非除息一般日為 `−0.0116`/`+0.0092`。補充對照 `DIAG-V-PRICE-VS-MEAN`（純價格 `VMX vs VB0`）達 `+0.1179`、Bonferroni 98.75% CI `[+0.0213, +0.2535]`、`6/6` 折全正、min LOFO `+0.0830`。
- **觀察（跨輪唯讀診斷盲點稽核）**：重算凍結 R04／R05 預測之折內指標揭露：(1) 跨折池化 `Spearman IC` 存在辛普森悖論（`VMX` 池化 `+0.4754` vs 折內均值 `−0.0892`；`RM60` 池化 `−0.1291` vs 折內均值 `+0.2466`、`6/6` 折正，惟 H20 單年僅約 11 個不重疊期且 MSE 仍負）；(2) 風險模型以原始變異數 RSS 訓練卻以乘性 QLIKE 評估，且無衰減擴張視窗在 `0050` 波動上移下系統性低估風險約 30%；(3) `CRE-Price` OHLC 閒置高效率且 100% 免疫隔夜除息之 Rogers-Satchell 盤中區間波動；(4) `T_REGIME_H20`（`±2%` 純未來三態）實測驗證分布均衡（BULL 46.1% / FLAT 29.2% / BEAR 24.7%），但歷史最長單類空窗達 107 日（0 BEAR），故內折 CV 必須與外折分離處理缺類退回。
- **決策（ADR-038）**：正式結案 R06 Core（暫不啟動 `R06-B`），完成 R07 設計草案 `v1.1-draft` 與獨立對抗式審查（修正 4 Critical / 3 Moderate / 3 Minor），維持 `Model-v0`、原准入矩陣與 E09 holdout 空白；停於 **R07 實作核准關卡**（`R7-Q1..R7-Q4`）。

## 2026-12-11 · R07A 內生模型重設與 H20 三態基準實證（ADR-039）

- **觀察**：於 `CRE_LONG_6F`（`n=1,332`）與 `LEGACY_CORE_4F`（`n=887`）完成 R07A 離線驗證（`216 passed`、`M1A–E10` 全過、雙次重跑 6 檔逐位元一致，獨立無匯入稽核修補 `M1`/`m1`/`m2` 後覆核 **`PASS`**）。主確認家族 `0/4`（對照層 `0/12`）：
  - `R7-V1`（`QLIKE_HAR_CC vs VMX`）：`−0.007874`（`4/6` 折正：2021–2024 連贏四折至 `+0.0669`，惟 2020 COVID 受內折 `alpha=4.0` 懲罰拖累 `−0.1510`）；相對均值 `VB0` 達 `+0.1100`（`6/6` 折正、Bonf `[+0.0205, +0.2390]`）。
  - `R7-V2`（`QLIKE_HAR_RS_DECAY vs QLIKE_HAR_CC`）：`−0.024328`（`3/6` 折正：2019–2021 連贏三折並將折內 `mean_fold_ic` 翻正至 `+0.0081`–`+0.0270`，惟 2022–2024 連輸 `[−0.069, −0.061, −0.115]`）；消融 `DIAG-V-RS-EXP-VS-CC = −0.0327` 證實後三年 `0050`（台積電／美股 AI 驅動）大量風險集中於隔夜跳空，純盤中 `RS` 遺漏該變異。未還原除息之 `OG20` 消融在 20 日除息窗虧損 `−0.0188`、非除息日僅 `+0.0017`。
  - `R7-R1`/`R7-R2`（H20 `±2%` `BULL / FLAT / BEAR` 5 構念 Softmax）：`−0.005851`/`−0.013306`（`1/6` 折正），內折 CV 在 `6/6` 折皆選最大懲罰 `alpha=1.0`，模型於 1,332 日內預測 `BEAR = 0` 次（實際 329 次）；衰減先驗 `RB_FREQ_DECAY vs RB_FREQ = −0.019349`（Bonf `[−0.0310, −0.0081]` 嚴格負值）證實多空年度輪替下追近期頻率反造成反鞭；波動帶 `DIAG-VOLBAND` 亦確認負向結論不依賴 `±2%` 門檻。
  - `DIAG-D1-LOG`（H5 `T3-X-ER`）：對數化 `LOG_RV20` 將 R05 Brier Skill 翻正至 `+0.0171` vs `DB0`（`ECE 0.0496 → 0.0313`），`LOG_RS` 將池化 AUC 推至 `0.6031`，惟 `block=10/20/40` Bonf 下界仍全為負。
- **詮釋與決策**：純內生 `0050` OHLC 已窮盡驗證並明確否定「預測未來 20 日多／盤／空方向機率」之能力；多尺度波動持續性仍是唯一具強實證支持之內生訊號。維持 `Model-v0`、原准入矩陣與 E09 holdout 鎖定，詳見 [r07-handoff.md](r07-handoff.md)，於 `ADR-040` 正式結案 R07A 並進入 `R06-B` Stage A。

## 2026-12-11 · R06-B（選項 B）Stage A 來源稽核與對抗式設計審查（ADR-040）

- **觀察（Stage A 稽核）**：查核 TWSE 與 TAIFEX 官方條款、歷史深度與發布時鐘揭露：(1) TAIFEX `TAIWAN VIX`（免費僅近 3 月；FinMind 自 `2026-03-01` 起）與 `futContractsDate`（免費僅近 3 年；FinMind 自 `2018-06-05` 起）受免費歷史牆限制無法支撐 `CRE_LONG_6F`（`2015–2024`）；(2) TAIFEX 官網年度免費 `.zip`（`TX`/`TXO` 一般日盤 `13:45`，約 `14:00–15:00` 揭示 `<= DC1`）完整覆蓋 `2015–2024`（惟官網條款須如實揭露並由 Owner 裁定腳本或手動下載）；(3) TWSE `BFI82U` 官方於 `14:50` 初報後於 **`19:40`** 發布含綜合帳戶與鉅額之終報，且外資綜合帳 `995555` 與錯帳補正期限至 **`T+1 18:00`**（正式取代先前 `15:15–15:30` 舊估計）。
- **對抗式審查關鍵修訂（6 Critical / 5 Moderate / 4 Minor）**：(a) 將 `IV_RV_LOG_SPREAD` 分母由未除息 `0050 RV20` 改為同標的零除息同合約 `TX_RV20`；(b) 以事前假日表修訂 `2023-01-18 → 2023-01-30` 春節順延（避免 +65% 假 IV 尖峰）並改採合成遠期價 $F_{\text{syn}}$ 免疫 `2024-08-05` 期貨跌停鎖死；(c) 翻轉推薦維持 `DC1 (18:00)` ＋ `BFI82U t-1` 延遲（零 `ADR-032` 例外，涵蓋 `T+1 18:00` 更正）；(d) `DOMESTIC_OFI_20` 淨化為純 `TRUST_OFI_20`；(e) 正交化主確認為 `R6B-V1/V2`、`R6B-R1`（純籌碼）與 `R6B-R2`（純選擇權），鎖定 `WARMUP_R = 120` 與無漏洞雙硬停損條款。
- **決策**：尚未抓取外部資料或實作，維持 `Model-v0`、原准入矩陣與 E09 holdout 空白；停於 **R06-B 外部資料抓取與實作核准關卡**（`R6B-Q1..R6B-Q4`）。

## 2026-12-11 · R06-B 正交台股外部因子實證與雙重硬停損判定（ADR-041）

- **觀察（封存與純離線重現）**：Owner 核准 `R6B-Q1A..R6B-Q4A` 與 `../owner/research-archives/r06b-v1.0/` 後，階段一封存 `77` 筆原檔（`192.1 MiB`）並完成跨源對帳（`34` 日直連 TWSE `BFI82U`含 `24` 日非零 `Foreign_Dealer_Self` `max_abs_diff = 0 TWD`、`116/116` 月到期日、`242/242` 日 2024 `pcRatio` `0` 口誤差、`2,364/2,364` 日合成遠期 Black-76 IV 全收斂 `[7.66%, 67.90%]`）；階段二純離線通過 Ruff、`222 passed`、`check_e10`、雙次重跑逐位元一致（`.output/r06b-freeze/`）、與 R07A 凍結基準 `0.000e+00` 誤差，及獨立唯讀無匯入稽核 **`PASS`**（`0 Critical / 0 Moderate / 4 Minor`）。
- **觀察（實證結果，`CRE_LONG_6F` 經濟域 `n = 1,332`）**：主確認家族 **`0/4`**（對照 `0/12`；R04–R06B 累計 `0/25`）：
  - **軌道 R（觸發 `directional_kill_switch_triggered = True`）**：`R6B-R1 = −0.015557`（`1/6` 折正、Bonf `[−0.0279, −0.0026]` 嚴格負值）、`R6B-R2 = −0.005063`（`2/6` 折正）、`REGIME_ORTHO_ALL vs RB_FREQ = −0.020552`（Bonf 嚴格負值）；全部模型於 `6/6` 折退縮最大懲罰 `alpha=1.0` 且預測 **`BEAR = 0 / 1,332`**（實際 `329`）；`10/10` 敏感度消融（含 `DC2` 同日 `BFI82U`、`WARMUP_R=60`、月選 OI、`TAIEX` VRP、自營商／舊內資 OFI、`VOLBAND`）全數為負。
  - **軌道 V（具真實經濟訊號惟 `volatility_external_search_closed = True`）**：`R6B-V1 = +0.053406`、`R6B-V2 = +0.035323`（雙雙 `5/6` 折正，Mean QLIKE 降至 `0.2790` / `0.2892`），且在 20 日非除息一般交易日（`n=1,092`）更強（`+0.0702` / `+0.0406`），完全排除除息假象。`VMX+IV_SQ` NNLS 在 `6/6` 折自動清零歷史 `RV5/20/60`（100% 配置予 `TXO_ATM_IV_DAILY_VAR`），將折內 `mean_fold_ic` 從 `VMX` 之 `−0.0892` 暴升至 **`+0.1665`（`6/6` 折嚴格為正）**、`tertile_risk_ratio = 2.53×`；`DIAG-V-QLIKE-IV-VS-VMX = +0.0455`（95% CI `[+0.0041, +0.0976]`、`min_lofo = +0.0118 > 0`，僅 Bonf 98.75% 下界差 `0.0029`）。唯一負折為 Fold 6（2024，`−0.1013` / `−0.1301`），因台積電佔 `0050` 權重超 55% 使單股波動超越大盤 `TXO` 隱波（Fold 6 `cal_ratio = 1.903` vs `VMX 1.604`）。
- **詮釋與決策**：依 `ADR-041` 雙硬停損條款永久終止單一 `0050` 方向預測搜尋，維持 `Model-v0`、原准入矩陣與 `E09` holdout 鎖定空白；詳見 [r06b-handoff.md](r06b-handoff.md)。Owner 裁定 `R06B-CLOSE-A` 於 [ADR-042](../decisions/ADR-042.md) 正式結案 R06-B 並進入 `R07B` 設計審查。

## 2026-12-11 · R07B（務實波動目標曝險管理）實驗設計與獨立對抗式審查（ADR-042）

- **既有程式碼稽核發現**：實查 `m4b_ledger.py`、`m1a_ledger.py` 與凍結 `.output/r06b-freeze/` 揭露：(1) `m4b_ledger.py` 僅支援 0%/100% 全進全出且未計入除息應收股息（會造成除息日假性 `-2.5%` 暴跌與發放日 `+2.5%` 跳升）；(2) 凍結預測檔每年 12 月因 `H=20` 標籤截斷缺 ~21 交易日，須以各折凍結參數延伸至完整 6 年 `1,458` 交易日並驗證重疊 `1,332` 日 `<= 1e-12` 等價。
- **獨立唯讀對抗式審查關鍵修訂（5 Critical / 6 Moderate / 4 Minor，[r07b-design-review.md](r07b-design-review.md)）**：(a) **`C1`** 揭露 TWSE 盤中零股遲至 `2020-10-26` 上線且首盤為 `09:10`（非 `09:00`），翻轉推薦 **`5,000,000 TWD × 1,000` 股原生整張**為主口徑（`2019–2024` 100% 歷史合規），將 `1M` × `1` 股降為明確標註之風格化開盤代理；(b) **`C2`** 鎖定錨點索引折別 `train_cutoff(k) <= DC1(t)` 消除 `extra_delay` 跨年 1 日洩漏；(c) **`C3`** 以可動用現金感知買進遲滯帶與 FIFO 延遲管線徹底根除 0 股空轉買單與危機升級雙重延遲；(d) **`C4`** 查核凍結預測確認平穩年（2019/2023）存在 `0%` 觸發率且 2022 具負 Sharpe 悖論，改以 `min_lofo > 0` ＋ 活躍年穩健（`n_active >= 3`、`>= ceil(0.75 * n_active)` 正）＋ 平穩年對稱平手護欄取代僵化 `>= 4/6`；(e) **`C5`** 升級為主檢定採**非分層全序列環狀區塊重抽（`n=1,458`、`block=60`、`B=5,000`）＋ 精確 Ledoit–Wolf (2008) 學生化檢定**。
- **決策**：Owner 核准全採推薦方案（`R7B-Q1A..R7B-Q4A`）並建立 [ADR-043](../decisions/ADR-043.md)。

## 2026-12-11 · R07B 務實波動目標曝險管理經濟驗證與硬停損結案前交付（ADR-043）

- **觀察（純離線重現與獨立無匯入稽核）**：零新增外部下載完成 `scripts/r07b_voltarget.py` 與 `tests/test_r07b_voltarget.py`（`6,660` 筆預測與 R06-B 凍結誤差 `4.9996e-13`，Ruff、`235 passed`、`check_e10`、雙重播 7 檔逐位元一致封存 `.output/r07b-freeze/`、零 `/Users/` 路徑、獨立唯讀無匯入稽核 **`PASS`** `0 Critical / 0 Moderate / 4 Minor`）。
- **觀察（經濟結果，`TW_BOARDLOT_5M` `5M × 1,000` 股整張、連續 6 年 `1,458` 日）**：主確認 **`0 / 4`**（`free_endogenous_pass = False`、`txo_only_pass = False` → **`r07b_economic_kill_switch_triggered = True`**；R04–R07B 累計 `0 / 29`）：
  - `B1`：`CAGR 21.78%`、`Sharpe 1.1040`、`MaxDD 33.81%`；`B1_NO_REINV`（91% 自然曝險、`11,962 TWD` 成本）：`CAGR 19.93%`、`Sharpe 1.1065`、`MaxDD 30.88%`。
  - 四組主候選：`VT_VMX`（`ΔSharpe −0.0281`、`double −0.0667`）、`VT_QLIKE_CC`（`−0.0042`、`double −0.0028`）、`VT_QLIKE_CC_IV`（`−0.0120`、`double −0.0474`）、`VT_VMX_IV`（`+0.0196`、`p_lw 0.811`、`double −0.0121`）；全部 4 組 6 年 `MaxDD`（`32.6%–33.1%`）皆遜於同曝險靜態 `B4_STATIC_MATCHED`（`31.1%–32.1%`），45 組敏感度高原無一達 `+0.05`。
  - 機制拆解：`TXO` 於 2020 COVID 急跌確實壓低回撤 `-8.0 pp`（`19.98%` vs `28.00%`，`ΔSharpe +0.2044`），惟 2022 升息緩跌熊市無波動尖峰致曝險仍高（~90%）、交易摩擦反拉低報酬；既有 `Model-v0` 於台灣法定費率下因 230 次高換手 6 年虧損 `−4.47%`（`ΔSharpe −1.1447`、`313.5 萬` 總摩擦）。
- **詮釋與決策**：跨六輪窮盡實證確認單一 `0050` 無可重現且經扣稅摩擦存活之日頻方向或波動擇時超額；波動引擎適合作為非交易性危機風險監控儀表。詳見 [r07b-handoff.md](r07b-handoff.md)。

## 2026-12-11（台北）— R08-OOS：2024 年底凍結模型於 2025–2026 真實樣本外檢驗（ADR-044）

- **動機與設計**：依 Owner 核准 `OOS-A` + `MOD-A` + `WIN-A` + `CAP-A`（[ADR-044.md](../decisions/ADR-044.md)），於嚴格不接觸、不調參、不重訓之前提下，測試凍結於 `2024-12-31 18:00` 之免費內生模型在真實 `2025–2026`（`466` 日、含 2025-06-18 `1 拆 4` 分割）的樣本外表現。
- **關鍵觀察**：
  1. `0050` 實現波動在 2026 飆升至 `36.1%`（相較 2015–2024 歷史均值 `17.93%` 近乎翻倍）；Track V 動態波動模型外樣本 QLIKE 全面大勝固定均值 `VB0`（`OOS_2025_2026` 四組動態模型 95% CI 全正，`QLIKE_HAR_OHLC_EXP` IC `+0.456`、風險比 `2.42×`）。
  2. Track R 三態模型於 `2025–2026`（實際 `109` 個 `BEAR`）依舊預測 `BEAR = 0 / 445`；`Model-v0` 兩年累計虧損 `−15.27%`（`2026` 單年 `−15.87%`、單年摩擦 `72.9 萬`）。
  3. 波動目標縮放呈現明顯年度結構差異：2026 高波震盪牛市壓低回撤 `−6.3 pp` 至 `−7.4 pp`（`VT_VMX ΔSharpe +0.237`, `p_lw = 0.399`），但 2025 急跌 V 轉大敗 `−0.310`；兩年連續合併 `OOS_2025_2026` 回落至 `VT_VMX ΔSharpe +0.039`（`p_lw = 0.883`、`2×` 翻負 `−0.0091`、`MaxDD 25.79% > B4_STATIC 23.40%`），驗證單一 `0050` 波動縮放僅改變波動與年度表現分布，並非可超越靜態現金配置的穩定正 Alpha 來源。
- **結論**：維持不升級 `Model-v0`、不開正式 `E09` holdout、`2025–2026` 標記為已消耗樣本外診斷；可回至單一 `0050` 結案或未來另案啟動 `FR-01` 多檔 ETF 橫斷面。詳見 [r08-oos-handoff.md](r08-oos-handoff.md)。
- **正式結案（[ADR-045.md](../decisions/ADR-045.md)）**：Owner 核准正式收尾單一 `0050` 主動擇時研究並建立本地 Git commit；`E09` 維持鎖定空白，波動風險引擎保留作非交易性風險預警雷達。
