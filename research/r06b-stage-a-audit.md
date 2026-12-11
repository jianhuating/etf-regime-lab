# R06-B Stage A · 正交台股外部資訊來源資格、條款與時點稽核報告（v1.1 · 獨立審查修訂版）

- **稽核日期**：2026-12-11（台北）
- **版本歷程**：`v1.0` → 經獨立唯讀對抗式審查（[r06b-design-review.md](r06b-design-review.md)）修訂 **`C1–C6`、`M1–M5`、`m1–m4`** → 本版 **`v1.1`**
- **依據**：[ADR-040](../decisions/ADR-040.md) · [ADR-032](../decisions/ADR-032.md) · [decision-contract-assessment.md](../decision-contract-assessment.md) · [r06-design-proposal.md](r06-design-proposal.md)
- **目標覆蓋區間**：`CRE_LONG_6F`（`2015-05-04` 至 `2024-12-31`，`2,364` 交易日）與 `LEGACY_CORE_4F`（`2018-01-02` 至 `2024-12-31`，`1,705` 交易日）
- **本階段邊界**：**僅做 Stage A 資格、條款、歷史深度、結構斷裂與發布時鐘稽核；未執行任何大量歷史抓取，未寫入訓練程式碼，`r06b_acquisition_authorized = False`、`r06b_authorized = False`、`e09_holdout_untouched = True`。**

> **歷史紀錄勘誤註記（`m4`）**：先前 R06／R07A 文件提及 `BFI82U` 約 `15:15–15:30` 發布之非正式估計，**正式由本 Stage A 官方查核結果取代**（官方 `14:50` 初報不含綜合帳戶／鉅額、`19:40` 終報更新，且外資綜合帳戶 `995555` 與錯帳／更正帳號之法定補正期限延伸至 `T+1 18:00`）。

---

## 1. Stage A 核心實證發現（三大關鍵邊界）

1. **TAIFEX 摘要報表具付費歷史牆，但官方年度免費 `.zip` 完整涵蓋 `2015–2024`**：
   - **`TAIWAN VIX`（`TVIX`）**：TAIFEX 官網免費僅提供當月及近 3 個月；FinMind `TaiwanOptionVix` 僅自 **`2026-03-01`** 起；`2015–2024` 屬付費「交易歷史資料申請」→ **`REJECTED / BLOCKED`**。
   - **三大法人期貨未平倉（`futContractsDate`）**：TAIFEX 官網免費僅近 **3 年**；FinMind `TaiwanFuturesInstitutionalInvestors` 僅自 **`2018-06-05`** 起（缺整個 2015–2017 及 2018 前 5 月）→ **`REJECTED FOR CRE_LONG_6F`**。
   - **免費合規解方（官方年度行情 `.zip`）**：TAIFEX 官網「期貨每日交易行情下載」（`taifex.com.tw/cht/2/dailyQuoteDownload`）與「選擇權每日交易行情下載」（`taifex.com.tw/cht/3/optDataDown`）之年度下載區提供 `2015–2024` 共 `10 + 10 = 20` 個年度 `.zip` 檔（**註**：實際直接下載 URL 參數待獲准取得後先執行單一檔案探針確認；若失敗則 **fail-closed 停止回報 Owner**，絕不靜默改抓 400–600 萬列 FinMind `TaiwanOptionDaily`）。嚴格過濾 **一般日盤（`08:45–13:45`，約 `14:00–15:00` 揭示，`<= DC1 18:00`）** 後，可無參數重構近月 `TXO` 合成遠期價平 Black-76 隱含波動率、同合約 `TX_RV20` 與全市場 `TXO` Put/Call 未平倉量比（並於 `2024` 年以 TAIFEX 免費 `pcRatio` 逐日對帳至 `0` 口誤差）。

2. **TWSE `BFI82U` 具 `19:40` 終報與 `T+1 18:00` 綜合帳戶／錯帳更正風險（`C3` 修訂）**：
   - TWSE 官方於交易日 **`14:50`** 產出初報（不含綜合帳戶及鉅額交易），於 **`19:40`** 產出完整更新版（歷史檔案全為修訂後版本，且 `19:40` 為內部產檔時刻，亦缺 2015–2016 逐日發布時間證據）。
   - 更關鍵的是，TWSE 法規允許**外資綜合交易帳戶（`995555`）延遲申報分配**及券商**錯帳／更正帳號申報**至 **`T+1 18:00`**！
   - 因此，**堅守既有 `ADR-032` 之 `DC1（台北 18:00）` 並對 `BFI82U` 強制施以 1 交易日延遲（`t-1`）**，可同時涵蓋 `t-1` `19:40` 終報與 `T+1`（即 `t` 日）`18:00` 法定更正截止界線，維持與 R04–R07A 100% 同鐘可比且零 `ADR-032` 衝突。`DC2（22:00）` 同日 `BFI82U` 改列備選方案（若選用須由 Owner 核准軌道 R 專屬 `ADR-032` 例外，且軌道 V 仍鎖定 `DC1`）。

3. **TAIFEX 官網使用條款之如實揭露（`C6` 修訂）**：
   - TAIFEX 官網使用條款明文規定：除依法令不受著作權保護者或已授權上架「政府資料開放平臺（`data.gov.tw`）」之開放資料外，網站內容「任何人未經事前書面同意或授權，不得逕自使用、修改、重製、散布...」。
   - 本專案屬純個人離線非商業研究、零對外轉發、原始檔案絕不提交 git（援引個人非商業研究使用邊界）。為使授權與操作風險完全透明，於 `R6B-Q3` 明確請 Owner 裁定：授權禮貌腳本下載 20 個官方 `.zip`（`>= 3s/req`）、改由 **Owner 自行於瀏覽器手動下載放置於指定封存夾**，或選擇 `R6B-Q1B`（僅用 TWSE `BFI82U`、不下載任何 TAIFEX 檔案）。

---

## 2. 逐源資格稽核矩陣（Access Date: 2026-12-11）

| 候選來源 | 取得管道與核對機制 | 歷史覆蓋（對照 `2015-05-04..2024-12-31`） | 官方發布時鐘與修訂風險 | 條款與授權邊界（如實記載） | 結構斷裂與清理要點 | Stage A 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| **1. TWSE `BFI82U` 大盤三大法人買賣金額** | 主取得：FinMind `TaiwanStockTotalInstitutionalInvestors`（約 10 次年度查詢）＋ **`>= 24` 日分層直連 TWSE `/rwd/zh/fund/BFI82U` 對帳**（含至少 6 日 2018 後 **`Foreign_Dealer_Self > 0`** 之驗證日）；備選 100% 直連 TWSE | TWSE 自 `2004-04-07`；FinMind 自 `2004-04-01` → **預期 `2,364 / 2,364` 全覆蓋** | `14:50` 初報 → **`19:40`** 終報（含綜合／鉅額）→ **`T+1 18:00`** 外資綜合帳 `995555` 與錯帳補正期限。**採 `DC1 (18:00) + t-1` 延遲時 100% 因果封閉** | TWSE 公開網站／開放資料允許非商業個人研究（須註明來源、禁商業轉發）；FinMind 免費方案（免登入 300/hr、免費 Token 600/hr）允許個人非商業研究、須遵守 TWSE 規定且禁再散布 | (a) `自營商(自行/避險)` 已於 `2014-12-01` 拆畢；<br>(b) `2017-12-18` 起新增 `外資自營商`（已計入自營商、不入合計），且 `2017-12-18` 當日為 `0`，須另抽 6+ 個非零日驗證；<br>(c) 軌道 R 僅取純 **`Investment_Trust`**（`TRUST_OFI_20`），不混併 `Dealer_Hedging`（`C4`） | **`ADMITTED（推薦採 DC1 + t-1 延遲）`** |
| **2. TAIFEX `TX`＋`TXO` 官方年度日盤行情（`.zip`）** | TAIFEX 官方免費年度下載：`dailyQuoteDownload`（`2015–2024` 10 檔 `.zip`）＋ `optDataDown`（`2015–2024` 10 檔 `.zip`）；可由腳本禮貌下載或 **Owner 瀏覽器手動放置**；失敗即 **fail-closed**（禁止靜默回退 FinMind `TXO`）；2024 年以 TAIFEX 免費 `pcRatio` 對帳 | `2001` 至今年度 `.zip` → **預期 `2,364 / 2,364` 全覆蓋** | 一般日盤 **`08:45–13:45`**（結算日 `13:30`），約 **`14:00–15:00`** 揭示結算價與 OI；**嚴格 `<= DC1 (18:00)`**，零夜盤污染 | **如實揭露**：TAIFEX 官網條款禁止未經書面同意重製／散布（僅 `data.gov.tw` 開放資料例外）；本案僅限個人離線非商業研究、零轉發、不入 git，由 Owner 於 `R6B-Q3` 明確裁定取得方式 | (a) `cp950`/`big5` 編碼、欄位去空白、`"-"` 處理、嚴格 `契約=="TX"/"TXO"`；<br>(b) `2017-05-15` 起增設夜盤，強制過濾 `交易時段=="一般"`；<br>(c) `2022-03-04`（漲跌欄）與 `2025` 異動，強制標頭對應；<br>(d) 事前假日順延表修正 `2023-01-18 → 2023-01-30`；以**合成遠期價 $F_{\text{syn}}$** 免疫 `2024-08-05` 期貨跌停鎖死（`C2`） | **`ADMITTED（條件：Owner 確認條款與取得方式；嚴格 <= DC1）`** |
| **3. TAIFEX `TAIWAN VIX`（`TVIX`）** | TAIFEX 官網 ／ FinMind `TaiwanOptionVix` | 官網免費僅近 3 個月；FinMind 自 `2026-03-01` 起 | `13:45:00` | 2015–2024 屬付費歷史資料申請 | 違反 Free-first | **`REJECTED / BLOCKED`** |
| **4. TAIFEX `futContractsDate` 期貨三大法人未平倉** | TAIFEX 官網（近 3 年） ／ FinMind `TaiwanFuturesInstitutionalInvestors` | FinMind 僅自 `2018-06-05` 起（缺 2015–2017 全段與 2018 前 5 月） | 日盤 OI 約 `15:00`；夜盤無 OI | 超過 3 年屬付費申購 | 無法涵蓋 `CRE_LONG_6F` 亦缺損 `LEGACY_CORE_4F` 首折 | **`REJECTED FOR CRE_LONG_6F`**（`R6B-Q4` 預設排除） |
| **5. TAIFEX `pcRatio` 摘要頁** | TAIFEX `cht/3/pcRatio` | 官網免費僅近 3 年（涵蓋 `2024`） | 盤後發布 | 同 TAIFEX 官網條款 | 2015–2024 全段由來源 2 重構；`2024` 官方免費段轉作來源 2 **獨立交叉對帳基準（`C5`）** | **`AUDIT_CROSSCHECK_ONLY (2024)`** |
| **6. TWSE `MI_MARGN` 融資融券餘額** | TWSE ／ FinMind | `2001-01-01 ~ now` | **無固定整點（`21:30–22:30`）**，跨過 `DC2` | 同 TWSE／FinMind | 時鐘浮動且非 `ADR-040` 核心範圍 | **`DEFERRED / EXCLUDED`** |
| **7. TWSE `MI_INDEX` 漲跌家數** | TWSE 逐日查詢 | `2004-02 ~ now` | `17:00–18:00`（補正至 `23:00`） | 需逐日 2,364 次請求 | 高抓取成本且非本輪核心 | **`DEFERRED / EXCLUDED`** |
| **8. `TX` 近月期貨基差（`TX_BASIS`）** | 來源 2 + `TAIEX` | `2015–2024` | `13:45` | 同來源 2 | 6–8 月除權息旺季機械逆價差 `−1.5%..−3.0%`，嚴重除息季節性混淆 | **`REJECTED`** |

---

## 3. 私有封存路徑、PIT 層級與兩階段離線隔離原則

- **證據層級維持不變**：因免費歷史檔無法提供逐日實際發布時間戳（`Q3`）與逐日更正版本紀錄（`Q4`），所有 `R06-B` 資料與實驗均標註 **`evidence_tier = CRE_DEVELOPMENT_ONLY`、`strict_pit_certified = False`、`new_strict_pit_observations = 0`**，絕不改動原 `config/r04a/dataset-admission-matrix.csv`。
- **兩階段嚴格隔離**：
  1. **階段一（資料取得與封存）**：僅於 Owner 明確核准 `R6B-Q3` 取得方式與封存路徑（`../owner/research-archives/r06b-v1.0/` 需 Owner 核准 clone 外寫入，或本 clone gitignored `.cache/r06b-v1.0/`）後執行，寫入原始下載檔、`fetch-manifest.json`（記錄日期、來源 URL、筆數、條款註記）與 `SHA256SUMS`。原始市場資料絕不提交 git。
  2. **階段二（100% 離線驗證 `scripts/r06b_external.py`）**：零網路匯入（禁止 `urllib`/`requests`/`http`），在 `UV_OFFLINE=1` 下只讀取已簽章封存檔，執行 fail-closed `verify_r06b_panels()` 與雙次重跑逐位元一致檢查。
