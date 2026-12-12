# ETF Regime Lab｜R03 研究交接

2026-12-09（台北） · R03-v1.0 · R03-data-pit-v1.0

## 可核對的結論

- **14／14 筆 2018–2024 0050 最終股息金額找到證交所保存的原公告、精確發言時間與相符除息日。** 原 T2-X-ER 70／1,699、T3-ER 70／1,700、T3-X-ER 56／1,700 的金額時點缺口，以新增公告證據重算後三者均剩 0。這是 amount dependency 的結果。早期初始公告、完整修訂鏈、交易行情的歷史版本及券商入帳時點仍分開驗證。
- **2003–2009 找到 1,623 列，2010–2017 找到 1,976 列原價 OHLCV。** 與同來源 TAIEX 日曆代理逐日一致；2010 年 1 月、2018 年 1 月及 2025 分割月跨來源的 290 個 OHLCV 欄位全數相符。歷史官方行事曆、產品停牌與資料 vintage 未全面核對。
- **R02 直接配對 bootstrap 被原封存缺失擋住。** 彙總及各臂區間可讀，缺共同遮罩下逐臂逐日預測或兩種 loss。原材質性判定保持 M0 33、M1 15、M2 0、未決 3。
- **v2.0 為有條件採用。** 僅依用途准入；P2 留在稽核。正式 E09 只核對保留目錄中繼資料，R04 未開始。
[A1–A4 核准契約](../contracts/prediction-contract-v2.md)

## 來源、歷史與時點

| 資料／取樣 | 實際取回／預期 | 觀察與資格 |
| --- | ---: | --- |
| 0050-r03-early-v1 | 1623／1623 | 2003-06-30 至 2009-12-31。same-provider TAIEX proxy |
| 0050-r03-extension-v1 | 1976／1976 | 2010-01-04 至 2017-12-29。same-provider TAIEX proxy |
| TAIEX | 22／22 | 2018-01-02 至 2018-01-31。TWSE marketplace calendar from FMTQIK |
| 電子類指數 | 22／22 | 2018-01-02 至 2018-01-31。TWSE marketplace calendar from FMTQIK |
| Broad Market Breadth 股票 | 22／22 | 2018-01-02 至 2018-01-31。TWSE marketplace calendar from FMTQIK |
| S&P 500 | 21／21 | 2018-01-02 至 2018-01-31。US Monday-Friday except Jan 1 and Jan 15 |
| TAIWAN VIX | 0／未定 | — 至 —。current-month page returned; authorized Jan 2018 not observed |

FinMind 免費帶標的 API 提供早期及延伸樣本。2003–2009 的 TWSE STOCK_DAY 查詢回覆開始下限 2010-01-04，早期 OHLCV 保留 V0；官方實體識別及上市日為 2003-06-30。2010 年全期原價欄位的獨立對帳只有抽月 V1。既有 2018–2024 原凍結採同源日曆且有本次抽月；2025 M1B 85 個日曆日、5 個產品停牌、80 個 bar。FinMind 2003–2017 查到 14 個分配及零回覆的 SPLIT 系列；空陣列只代表來源回覆。早期分配金額、單位、除息與付款在全期仍有獨立核驗缺口，經濟標籤不獲准使用。

Tier B 先按已知開發曝險選 2018 年 1 月，查官方 TAIEX、電子類指數、廣義市場漲跌家數、S&P 500 與臺灣 VIX；同業再刊不能當獨立來源。廣義 breadth 用 TWSE「股票」欄，公式為（上漲−下跌）／（上漲＋下跌＋持平）。未成交和無比價另列，權息、停復牌等可進入無比價，維持 provider 定義。此樣本無法用來回推 0050 歷史成分。跨市場以 UTC、歷史 America/New_York 及 Asia/Taipei、倒向 as-of；同日美股收盤晚於臺灣 13:30。源端確認發布或取得時間前保持限制；合成 fixtures 涵蓋 DST、提前收盤、重複沿用及 stale age。Tier C 只比對公開產品、費用可查性、授權與 vintage 缺口，付費資料無採購。FRED/SPDJI 有著作權；免費公開存取不授予轉載權。
[證交所日報說明](https://www.twse.com.tw/zh/trading/historical/mi-index.html) · [S&P 500 來源說明](https://fred.stlouisfed.org/series/SP500) · [期交所資料說明](https://www.taifex.com.tw/cht/7/vixDaily3MNew)

## 公司行動及 Feature PIT

證交所公告核對發言時間、標的、除息日及最終金額。2022-07-18 公告鏈可核對 7/1 初始估計 1.8 與 7/14 14:50:38 最終 1.8；2023-07-18 由 1.8 修訂至 1.9，7/14 14:46:56 最終公告及期交所修訂佐證。其他初始時間／修訂歷史不假設存在，也不從最終公告推回初始版本。日期級 T2 只由下一合資格決策日起可用；公告精確 T3 由發言時認定，經濟標籤成熟採觀察完成與金額可用之較晚者；真實股息入帳仍採日期代理口徑。跨機構收付及個人扣繳未驗證。
[元大 2022 初估](https://www.yuanta.com/TW/News-and-Media/Press-Releases/Detail?id=97c25a08-7569-4dda-90f6-5328ac803131) · [TWSE 2022 最終](https://www.twse.com.tw/zh/ETFortune/announcement?company=A00005&date=20220714&fund=0050&seq=1&type=all) · [TAIFEX 2023 修訂](https://www.taifex.com.tw/file/taifex/CHINESE/11/attach/0050_20230718.pdf) · [歷史分割稽核](../contracts/historical-split-audit.md)

| P2 依賴家族 | 原假設全部公告未證時受影響 | 新公告後仍缺最終金額時點 |
| --- | ---: | ---: |
| daily_return | 14 | 0 |
| M | 70 | 0 |
| d | 126 | 0 |
| v | 140 | 0 |
| zM | 154 | 0 |
| zD | 154 | 0 |
| regime_return | 279 | 0 |
| P2_index | 1686 | 0 |
| causal_regime | 1678 | 0 |
| event_regime_transition | 1671 | 0 |
| event_trend_reversal | 331 | 0 |
| event_local_extremum | 154 | 0 |

P2 絕對水準傳遞過往鏈結因子；價格比、均線乖離、波動等同尺度因子可消去，保留窗內直接依賴。因果 regime 另外保留 pending 與 active 的保守依賴，直到已觀測的缺資料 reset；事件 union 是保守支援集合，未證明每個輸入都會改變分類。最新歸零只針對這 14 個最終金額；P2 保留 AUDIT_ONLY。主線原 P1 不變。既有日線與公告以外資料的 PIT 缺口不可用覆蓋率代替。

## 樣本與 R04 資格

下表為凍結的 1,705 日，使用共同 27 日暖身與封閉結果區間。實際區間依入／出場或風險觀察位置，按最早結束日先取；等端點視為重疊。這些是描述性區間數，未估正式 Power、MDE、有效樣本數或 bootstrap block 長度，未做效應注入、候選模型訓練或策略績效比較。

| 目標族 | H5 可用／非重疊 | H20 可用／非重疊 | H60 可用／非重疊 |
| --- | ---: | ---: | ---: |
| close_return | 1673／279 | 1658／79 | 1618／27 |
| open_return | 1672／279 | 1657／79 | 1617／27 |
| close_risk | 1673／279 | 1658／79 | 1618／27 |
| open_risk | 1673／335 | 1658／83 | 1618／27 |

H5 原價格回報與風險可沿用既有開發契約；經濟 H5 只在資料與目的相符時可用。H20／60 僅確認窗與邊界，經濟標籤與新期限風險門檻、整段 PIT、獨立樣本及 Owner 設計審核尚待確認。TAIEX／電子／breadth／US 與 VIX 只能在來源矩陣指定用途內評估；外部資訊無模型准入。

## 驗證治理與重現

原開發與既有 M1B、E09 開發重播已登錄。R03 新取得之歷史資料列工程用途曝險，與既往模型開發曝險分開；未把曾檢查資料標為 untouched。日後預留需由獨立保管人確認日曆、存取限制、purge 及凍結規則，前瞻收集目前只有設計。
[候選預留方案](../contracts/validation-reservation-plan.md) · [前瞻契約](../contracts/prospective-collection-contract.md)

主線 `31b525abec2095bed33289911af84c5f8dbcc9c1`，Model-v0 `m4b-baseline` 指向 `f2a2fce5a3379ee7c2eb3d0cb8a12e3eabab7eb5`。R02 封存 `r02-v1.0-research` SHA-256 `d55f4e9e61514b5cfcb865821044c8c06948ccacf616a0c55bfa0a5532c6d484`。

*註：原始快照稽核表（`corporate-action-pit.csv`、`sample-sufficiency.csv`、`source-registry.json` 等）存於非公開私有封存 `r03-v1.0`，未於公開儲存庫再散布。*
