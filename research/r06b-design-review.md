# R06-B Stage A 稽核與實驗設計獨立對抗式審查紀錄（v1.0-draft → v1.1-draft）

- **審查日期**：2026-12-11（台北）
- **審查角色**：獨立唯讀對抗式子代理（`Independent R06-B Stage A & Design Auditor`，全程唯讀且僅限本 clone 工作區，未接觸 `../owner/` 或外部網路）
- **審查對象**：[r06b-stage-a-audit.md](r06b-stage-a-audit.md)、[r06b-design-proposal.md](r06b-design-proposal.md)（`v1.0-draft`），對照 [ADR-032](../decisions/ADR-032.md)、[ADR-039](../decisions/ADR-039.md)、[ADR-040](../decisions/ADR-040.md)、`scripts/r04_cre.py`、`scripts/r07_endogenous.py` 與既有凍結產物。
- **初審裁定**：`REVISE_REQUIRED`（**6 Critical、5 Moderate、4 Minor**）→ **全部 15 項缺口均已於 `v1.1-draft` 逐一修訂封口**，現標記為 **`READY_FOR_OWNER_ACQUISITION_AND_IMPLEMENTATION_GATE`**。

---

## 1. Critical 缺口（6 項，全數修訂）

| 編號 | 審查發現（`v1.0-draft` 風險） | `v1.1-draft` 具體修訂 |
| --- | --- | --- |
| **`C1`** | `IV_RV_LOG_SPREAD` 使用未還原除息 `0050` `RV20`（`240/1,332 = 18.0%` 除息窗日），造成每年兩次 `−0.20..−0.35` 機械跳水，且與 `TAIEX` 標的 `TXO` 形成跨資產與台積電權重漂移錯配，違反「零除息混淆」宣告。 | 改以 **同標的、零除息之同合約 `TX` 期貨 20 日實現變異數 `TX_RV20`**（僅以同月合約 $F_{s,m(s)}/F_{s-1,m(s)} - 1$ 計算，絕不跨月換倉相除）作為 `IV_RV_LOG_SPREAD` 分母；並以本地已封存 `TAIEX MKT_RV20` 列敏感度檢核。 |
| **`C2`** | 實證查核凍結產物發現 **`2023-01-18`（2023 年 1 月第三週三）為春節休市日**，實際到期順延至 **`2023-01-30`**（+12 日），單純用「第三週三」會在 `2023-01-11` 造成 **+65% 假 IV 尖峰**與隔日 −40% 斷崖；另缺 `cp950` 編碼、欄位去空白、`契約=="TX"/"TXO"`、`^\d{6}$` 月約過濾、二分法區間邊界保護、履約價距離上限與 `2024-08-05` 期貨跌停鎖死處理。 | (1) 鎖定 `2015–2024` 事前公布假日順延表（明列 `2023-01-18 → 2023-01-30` 並強制逐月與 TAIFEX 實際最後交易日核對全部 116 個月約）；(2) 鎖定 `cp950` 解碼、去空白、`契約=="TX"/"TXO"`、`^\d{6}$`、`"-"` 解析與 `B76(1e-4) <= price <= B76(5.0)`／`|K-F|/F <= 0.03` fail-closed 防護；(3) 改採 **買賣權平價合成遠期價 $F_{\text{syn}} = K^* + C(K^*) - P(K^*)$**（對齊 CBOE VIX／TAIFEX TVIX 口徑，免疫 `2024-08-05` 期貨跌停鎖死）並與 `TX` 結算價交互檢核及單列極端日異常紀錄。 |
| **`C3`** | 預設啟用 `DC2 (22:00)` 與 `ADR-032` D1-A 及凍結 `r04_cre.py::check_cre1_session_finality("DC1")` 衝突，將完全符合 `DC1` 的軌道 V 不必要改標 `DC2`，且漏揭露 TWSE 允許**外資綜合帳戶（`995555`）與錯帳／更正帳號於 `T+1 18:00` 補申報**之更正窗口與跨時鐘比較不對稱。 | **`R6B-Q2` 推薦方案翻轉為 `方案 A（推薦）：堅守 DC1 (18:00) + BFI82U t-1 交易日延遲`**（`t-1` `19:40` 終報與 `T+1 18:00` 補正界線雙雙 `<= DC1(t)`，與 R04–R07A 100% 同鐘可比，零 `ADR-032` 例外）；`DC2 (22:00)` 同日 `BFI82U` 降為備選 `方案 B`（明訂若選用僅限軌道 R 專案例外、軌道 V 仍鎖 `DC1`，並揭露 `T+1 18:00` 更正風險），兩者互為強制敏感度診斷。 |
| **`C4`** | `DOMESTIC_OFI_20` 混併具方向性的 `Investment_Trust`（投信／ETF 申贖）與機械反方向對沖的 `Dealer_Hedging`（權證／ETF 造市避險），且 2015–2019 自營避險量主導、2022–2024 投信量暴增，導致樣本中段經濟內涵漂移。 | 淨化為單純 **`TRUST_OFI_20`**（僅 `Investment_Trust`，自身 `(B-S)/(B+S+1)` 正規化，不受 ETF 規模成長干擾）；將 `DEALER_SELF_OFI_20`、`DEALER_HEDGE_OFI_20` 與合併版移列補充診斷。 |
| **`C5`** | `2017-12-18` 當日 `Foreign_Dealer_Self` 為 `0`，抽查 `2017-12-15/18/19` 無法偵測重複加總；`TX`/`TXO` 缺少第二來源交叉驗證；`verify_r06b_panels()` 漏檢重複鍵、負值、金額量綱、`B+S>0`（否則 `+1.0` 靜默回傳 `0.0`）、`交易時段` 欄存在性、價差單 `/` 排除與結算價退回次數上限。 | 強化 `verify_r06b_panels()`：(1) 要求 `>= 6` 個 2018 後 **`Foreign_Dealer_Self (buy+sell) > 0`** 之 TWSE 直連對帳日（連同每年抽樣共 `>= 24` 日），逐項核對買進／賣出／差額與 `合計 <= 1 TWD`；(2) `2024` 分層抽樣以 TAIFEX 免費官方 `pcRatio` 對帳重構 `TXO` Put/Call OI（`0` 口誤差）並核對 `TX` vs 本地 `TAIEX`；(3) 全面補齊重複鍵、非負、`Foreign B+S >= 1e9 TWD`、`B+S > 0`、夜盤零洩漏與 fallback 上限（`<= 5` 日）之 fail-closed 檢查。 |
| **`C6`** | `r06b-stage-a-audit.md` 淡化 TAIFEX 官網使用條款（「不得逕自使用、重製...須事前書面同意」，僅 `data.gov.tw` 例外）；`R6B-Q3A` 靜默回退 FinMind `TaiwanOptionDaily`（~400–600 萬列／400–800 MB）於免登入 300/hr 層極易觸發 `402` 與來源降級；寫入 `../owner/` 需明確 Owner 授權。 | (1) 於 `r06b-stage-a-audit.md` 如實引用 TAIFEX 官網條款原文邊界；(2) **徹底移除 FinMind `TXO` 靜默回退**（TAIFEX 年度 `.zip` 失敗即 fail-closed 停止回報 Owner）；(3) 於 `R6B-Q3` 明確提供「禮貌腳本下載（`>= 3s/req`）」vs「Owner 瀏覽器手動下載 20 檔 `.zip`」選項，並明確請求核准私有封存路徑（`../owner/research-archives/r06b-v1.0/` vs 本 clone gitignored `.cache/`）。 |

---

## 2. Moderate 與 Minor 缺口（5 Moderate + 4 Minor，全數修訂）

| 編號 | 審查發現 | `v1.1-draft` 具體修訂 |
| --- | --- | --- |
| **`M1`** | `WARMUP_L = 60` 破壞與 R07A 軌道 R（`WARMUP_R = 120`）之基準等價性，使 `RB_FREQ` 漂移且 `vs REGIME_SOFTMAX_EXP` 無法同遮罩比較。 | 鎖定 **軌道 V `WARMUP_V = 60`**（對齊 R04／R07A `VMX`/`QLIKE_HAR_CC`）與 **軌道 R `WARMUP_R = 120`**（與凍結 R07A `RB_FREQ` 及 `REGIME_SOFTMAX_EXP` 誤差 `<= 1e-12` 完全對齊），另於補充診斷附 `WARMUP_R = 60` 靈敏度檢核。 |
| **`M2`** | `R6B-R2`（`FLOW+DERIV`）巢狀包含 `R6B-R1`（`FLOW`）易生假雙重歸因或稀釋；`R6B-V1`（vs R07A 較弱的 `QLIKE_HAR_CC`）存在贏過弱基準卻仍輸給免費 `VMX` 之陷阱。 | **完全正交化主確認家族（`FAMILY_SIZE = 4`）**：`R6B-V1`（`QLIKE_HAR_CC+IV vs QLIKE_HAR_CC`）、`R6B-V2`（`VMX+IV_SQ vs VMX`）、`R6B-R1`（`REGIME_FLOW vs RB_FREQ`，純籌碼 $d=3$）、**`R6B-R2`（`REGIME_DERIV vs RB_FREQ`，純選擇權 $d=2$，嚴格 `<= DC1`）**；合併模型 `REGIME_ORTHO_ALL` 移列補充診斷；並明訂 `R6B-V1` 若未同步擊敗免費 `VMX` 不得主張升級。 |
| **`M3`** | `LOG_TXO_PC_OI_5` 未處理週選擇權佔比 2015→2024 結構性成長與月結算跳崖。 | 保留全契約口徑（以便於 2024 對帳官方 `pcRatio`），強制於 `r06b-summary.json` 報導逐年週選 OI 佔比與統計量，並新增 **純月選（`YYYYMM`）`LOG_TXO_PC_OI_5`** 補充消融。 |
| **`M4`** | 漏列 4 層對照隔離表、漏列全部 4 主比較之 20／60 日除息窗敏感度，且硬停損條款未封死事後改看敏感度時鐘／補充診斷／對照集或 `BEAR = 0` 通過之漏洞。 | 補齊 4 層隔離（`PRIMARY_CONFIRMATORY`、`PRICE_CONTROL`、`CONTINUITY_CONTROL`、`CONTINUITY_PRICE_CONTROL`）、強制 4 主比較皆跑 20／60 日除息切分、同時鎖定 `directional_kill_switch_triggered`（僅綁定主確認時鐘之 `R6B-R1`/`R6B-R2`）與 `volatility_external_search_closed`，並同報 `bear_predicted_count`／`bear_recall`。 |
| **`M5`** | 缺產物清單與 `gzip` 確定性參數、缺「階段一抓取封存／階段二 `UV_OFFLINE=1` 純離線重跑」隔離與單元測試清單，且 `R6B-Q1..Q4` 漏列多項實務授權細節。 | 新增 §4.3（6 檔產物規格、`mtime=0, compresslevel=2`、雙階段離線隔離與 `tests/test_r06b_external.py` 必測清單），並完整補強 `R6B-Q1..R6B-Q4`（明訂 `R6B-Q1B` 時 `FAMILY_SIZE = 1` 僅跑 `R6B-R1`、`R6B-Q2B` 需專案 `ADR-032` 例外、`R6B-Q3` 含手動下載與封存路徑授權）。 |
| **`m1`–`m4`** | 補齊 Black-76 $r=0$ 誤差量級（`~0.02` 波動點）、`K_put == K_call` 處理與春節前單交易日註記（`m1`）；鎖定全部求解器數值常數與 `classify` 平手規則（`m2`）；澄清 `DC2` 雖落於夜盤時段但不使用任何夜盤資料（`m3`）；明註本稽核正式取代先前 R06／R07A 筆記之 `15:15–15:30` 舊估計並標註 `.zip` 實抓單檔探針（`m4`）。 | 已全數補入 `r06b-stage-a-audit.md` 與 `r06b-design-proposal.md`（`v1.1-draft`）對應章節。 |
