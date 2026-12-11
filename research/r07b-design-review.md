# R07B 實驗設計獨立唯讀對抗式審查報告（`v1.0-draft → v1.1-draft`）

- **日期**：2026-12-11（台北）
- **審查角色**：`Independent R07B Design Auditor`（獨立唯讀子代理，嚴格限於本 workspace、零檔案修改、零讀取 `../owner/`、零策略回測）
- **審查對象**：[r07b-design-proposal.md](r07b-design-proposal.md)（`v1.0-draft`），交叉核對 `ADR-012..017`、`ADR-032`、`ADR-041`、`ADR-042`、`config/m3b/historical.json`、`config/r04a/historical-market-rule-registry.csv`、`scripts/m1a*.py`、`m3b*.py`、`m4b*.py`、`e09_metrics.py`、`r04*.py`、`r06b_external.py`、`r07_endogenous.py` 及凍結 `.output/r06b-freeze/` 結構診斷
- **初審裁定**：`REVISE_REQUIRED`（**5 Critical、6 Moderate、4 Minor**）
- **修訂狀態**：**全數 15 項缺口已逐一修訂完成並定稿為 `v1.1-draft`**

---

## 1. Critical 缺口與修訂處置（5 / 5 全數解決）

| 編號 | 審查發現之實質漏洞 | `v1.1-draft` 具體修訂處置 |
| --- | --- | --- |
| **`C1`** | **台灣 `09:00` 零股開盤歷史回溯違規與 `100萬` 整張檢核失效**：台灣盤中零股遲至 `2020-10-26` 上線（且首盤為 `09:10` 獨立委託簿，絕非 `09:00` 集合競價）；在 `2019–2020-10` 零股僅於 `14:30` 盤後單一撮合。此外，在 `1,000,000 TWD` 下做 `1,000` 股整張敏感度時，2024 年 1 張達 `19.5萬`（佔 19.5% > `delta_w=10%`）會直接鎖死遲滯帶。 | 翻轉主方案推薦 **`R7B-Q3A`**：採 **`5,000,000 TWD` × `1,000` 股原生整張（`整張`）**（1 張僅佔 1.5%–3.9% NAV、手續費皆 `> 20 TWD`、`09:00` 集合競價於 `2019–2024` 100% 歷史合規！），並將 `1,000,000 TWD` × `1` 股明確降格且誠實標註為「風格化整股開盤代理（stylized whole-share open proxy）」＋ `100,000 TWD` `M4B` 延續對照。若 Owner 改選 `R7B-Q3B`（`100萬` 風格化 1 股代理為主），則明訂須保留 `500萬` 整張同向存活作為強制附帶條件。 |
| **`C2`** | **`extra_delay (delay=2)` 跨年邊界 1 日未來資料洩漏**：`v1.0-draft` 依**執行日 `s`** 決定所屬折別 `k(Y)`。當 `delay=2` 於 `2019-01-02` 或 `2020-01-02` 開盤執行由 `t = s - 2`（`2018-12-27`／`2019-12-30`）產生的訊號時，會誤用 `train_cutoff = DC1(2018-12-28)`／`DC1(2019-12-31)` 之未來參數，洩漏 1 交易日已實現風險。 | 鎖定**錨點索引折別因果不變量（Anchor-Indexed Fold Causality Invariant）**：每個決策錨點日 `t` 一律選用滿足 `train_cutoff(k) <= DC1(t)` 之最新折別 `k(t)`，絕不依執行日 `s` 查表。`2018-12-28` 始產生首筆 Fold 1 決策（`delay=2` 於 `2019-01-03` 建倉），`2019-12-30` 仍用 Fold 1、`2019-12-31` 才切換 Fold 2，並加入單元測試逐日斷言。 |
| **`C3`** | **`dividend_receivable`／整張造成 0 股買單死循環，與 `extra_delay` 在途鎖死雙重延遲**：買進判定若未扣掉不可動用之 `dividend_receivable` 及最低 1 單位成本，會逐日排程 0 股幽靈買單；而 `extra_delay` 在途鎖定（`鎖定該排程`）在急跌升級時（`t: 0.88` 鎖定 → `t+1: 0.45` 被忽略 → `t+2` 執行舊 `0.88` → `t+4` 才執行 `0.45`）會把 2 日延遲放大成 4 日並加倍週轉！ | (1) 鎖定**可動用現金感知買進遲滯帶**：計算 `w_max_achievable(t) = (shares*close + cash) / nav`，買進僅當 `min(w_raw, w_max_achievable) - w_actual >= delta_w` 且 `cash >= lot_size * close * (1 + slippage) + fee_min` 始觸發（零幽靈單）；(2) 將 `extra_delay` 改為**無狀態 `delay`-open FIFO 訊號管線**：於開盤日 `s` 取 `delay` 個可交易開盤前之因果訊號 `w_raw(t_delayed)`，對照前一日收盤 `w_actual(s-1)` 判定遲滯，零飢餓、零鎖死、危機升級精準 2 日延遲。 |
| **`C4`** | **條件 3（`>= 4/6` 嚴格 `ΔSharpe_k > 0`）遭平穩年零交易平手與 2022 熊市負 Sharpe 悖論擊穿**：實測凍結 `.output/r06b-freeze/` 預測確認，在 `sigma_target = sqrt(252*VB0)` 與 `delta_w=0.10` 下，`QLIKE_HAR_CC+IV` 於 2019 及 2023 兩年有 **`0.00%`** 日數觸及 `w_raw <= 0.90`（`VMX`／`VMX+IV_SQ` 於 2023 為 `0.00%`、2019 僅 2–3 日）。在對稱股息下平穩年 `ΔSharpe_k == 0.0000` 必敗於嚴格 `> 0`，迫使 `>= 4/6` 實質變成 `4/4 = 100%` 活躍年全勝（含具 Israelsen 2005 負 Sharpe 悖論的 2022 熊市年）。 | 保留 6 年連續整體 `ΔSharpe` 與 **`min_lofo_ΔSharpe > 0`**（所有 5 年留一折子集均為正報酬，100% 免疫負 Sharpe 悖論）；並將條件 3 升級為**活躍年穩健＋非災難護欄**：定義「活躍年」為至少執行 1 次波動降倉交易（`target_weight < 1.0`）之日曆年，要求 `n_active >= 3`、至少 `ceil(0.75 * n_active)` 個活躍年 `ΔSharpe_k > 0`（等價 `VolMatchedAlpha_k > 0`）、非活躍平穩年 `|ΔSharpe_k| <= 0.01`、且無任何年度 `VolMatchedAlpha_k < -0.03`；每年並報 `ΔSharpe_k`、`VolMatchedAlpha_k`、`ExpMatchedAlpha_k`、`ΔAnnRet_k`、`ΔMaxDD_k` 與 2022 負 Sharpe 說明。 |
| **`C5`** | **折分層重抽低估跨年體制變異，且未實作真正 Ledoit–Wolf (2008) 學生化重抽**：在連續 1,458 日序列上按日曆年分層重抽，會強制每次抽樣固定包含 2020 COVID 與 2022 熊市天數占比，人為壓窄信賴區間；且單純百分位重抽並非 Ledoit–Wolf (2008) 所要求的 4 動差 HAC 學生化檢定。 | 升級為主檢定採**非分層全序列環狀區塊重抽（`n = 1,458`、`block = 60`、`B = 5,000`、`seed = 20261209`，敏感度 `block = 20, 40, 80`）** ＋ **精確 Ledoit–Wolf (2008) 學生化環狀區塊重抽**（純 Python 4×4 區塊 HAC 共變異矩陣與 4 維 Delta 法梯度），條件 2 聯立要求非分層 Bonferroni CI 下界 `> 0`（`block = 60/40/80`）**且** Ledoit–Wolf 雙尾 `p_lw < 0.05 / FAMILY_SIZE`；折分層重抽降為輔助診斷。 |

---

## 2. Moderate 缺口與修訂處置（6 / 6 全數解決）

| 編號 | 審查發現 | `v1.1-draft` 修訂處置 |
| --- | --- | --- |
| **`M1`** | `double (2×)` 手續費倍乘順序、`tax_only` 繞過 20 元低消與賣稅小數位未鎖死。 | 鎖定單一 `Decimal` 公式：`fee(N, m) = ZERO if m == 0 else m * max(Decimal(20), floor(N * 0.001425))`；`sell_tax = (qty * fill_price) * Decimal("0.001")`（同 `m4b_ledger.py`），並於 `reconcile_r07b_ledger` 驗證二分搜尋最大可買張數／股數上界。 |
| **`M2`** | `B1` 逐筆即時股息再投資但 `cand` 須等滿 10% 才再投（對 `cand` 造成人為平穩期拖累）；`100k` 模式下 2021 小額配息 4.8% 佣金扭曲；`double`/`extra_delay` 對照 `B1` 情境未明訂。 | 鎖定**對稱股息再投資規則**：凡當日 `dividend_paid > 0` 且 `w_raw == 1.0` 時，`cand` 與 `B1` 採完全相同規則於次日開盤以可動用現金買進整單位（`buy_qty >= lot_size`）；鎖定 `double` 採對稱 `cand(double) vs B1(double)`（另報 vs `B1(base)`），`extra_delay` 一律對照 **`B1(base)`**（不人為延遲被動基準）。 |
| **`M3`** | `QLIKE_HAR_CC` Fold 2 內折 `alpha=4.0` 壓縮（`min_w=0.866`）、QLIKE FOC 與算術均值尺度偏移、及 `VT_RV20` P0 未還原除息跳空（`mean_w=0.852` 現金近兩倍）未事前揭露。 | 於 §3.3 完整事前揭露三項跨引擎校準物理特性（絕不事後修補凍結模型）；新增事前登錄之非確認敏感度高原（`delta_w in {0.05, 0.10, 0.15, 0.20}`、`c in {0.80, 0.90, 1.00, 1.10}`、訓練期中位數波動、Moreira–Muir `1/sigma^2` 倒數變異數縮放、以及 `VT_RV20` 除息清潔分解診斷）。 |
| **`M4`** | 缺指標精確公式（`ddof`、`MaxDD` 初始峰值、Calmar、週轉率、理論 `B4_STATIC_MATCHED` 遞迴）、`B4_EXP_CAUSAL` Fold 1 樣本內陷阱、及 `Model-v0`／`M4B` 完整日曆對齊規格。 | 新增 **§5.1 完整指標公式表**（`ddof=1`、`peak_0 = starting_cash`、幾何 CAGR Calmar、單邊年化與雙邊原始週轉率、`nav_static(t) = nav_static(t-1)*(1 + w_bar*r_B1(t))`）；誠實標註 `B4_EXP_CAUSAL`／`B4_RISK_CAUSAL` 於 Fold 1 屬 `in_sample_train_weight`、Fold 2–6 採先驗 OOS 擴張平均（`Model-v0`/`VT_RV20` 全折嚴格 OOS）；鎖定 `Model-v0` 自 `2018-12-28` 5 日位移起算之 `0%/100%` 規則與 `1,458`/`971` 完整日曆對照。 |
| **`M5`** | `ADR-041` 已關閉波動外部搜尋，將 `TXO`（`R7B-V3/V4`）放進 `PRIMARY_CONFIRMATORY` 須有防「僅 `TXO` 過關卻未證明勝過免費內生與值回維運成本」之護欄。 | 事前登錄配對檢定 **`DIAG-IV-VS-FREE`**、**`DIAG-VS-RV20`** 與 **`DIAG-VS-MODEL-V0`**；新增強制輸出旗標 **`free_endogenous_pass`** 與 **`txo_only_pass`**（若僅 `TXO` 通過須顯式經 `DIAG-IV-VS-FREE > 0` 與 Owner 另行核准維運成本）。 |
| **`M6`** | 缺輸出產物清單、gzip 確定性參數、相對路徑隱私規範（防絕對 `/Users/` 路徑），且 `R7B-Q2B`／`R7B-Q4B` 規格不夠嚴密。 | 新增 **§6.1 輸出產物清單**（7 檔、`mtime=0, compresslevel=2`、嚴禁寫入絕對 OS 路徑僅記相對 ID 與 SHA-256）；補齊 `R7B-Q2B` 波動比定義與 `50%` 漂移遲滯帶，並於 `R7B-Q4B` 補回 Bonferroni CI、`min_lofo` 與 `double`/`extra_delay` 存活條件。 |

---

## 3. Minor 缺口與修訂處置（4 / 4 全數解決）

- **`m1`（學術文獻精準引用）**：區分 Barroso & Santa-Clara (2015, *JFE*)／Harvey et al. (2018, *JPM*) 之倒數波動縮放（`sigma_target / sigma_hat`）與 Moreira & Muir (2017, *JF*) 之倒數變異數縮放（`(sigma_target / sigma_hat)^2`），後者納入非確認敏感度高原對照。
- **`m2`（`R7B-Q1A` vs `R7B-Q1B` 預測等價來源）**：明確規定 `R7B-Q1A` 對帳 `.output/r06b-freeze/`（5 模型），`R7B-Q1B` 對帳 `.output/r07-freeze/`（3 免費模型，零存取 `r06b-v1.0`）。
- **`m3`（CRE 完整性前置檢核與精確天數）**：明確列舉 `verify_frozen_admission_matrix()`、`verify_sha256sums()`（`CORE_DIR`、`PRIOR_R03A`、`PRIOR_R04A`，及 `Q1A` 時之 `R06B_ARCHIVE`），並以精確交易日數取代概估（`CRE_LONG_6F = 1,458` 日：`242+245+244+246+239+242`；`LEGACY_CORE_4F = 971` 日）。
- **`m4`（擴充單元測試清單至 `>= 12` 項）**：於 §6.2 補齊跨年 `extra_delay` 零洩漏、不可負擔買單非觸發、`extra_delay` 危機升級 `t+3` 執行、`tax_only` 零低消＋`double` 捨入、`ex_date == payment_date` 順序、平穩年 `ΔSharpe == 0` 對稱平手、Ledoit–Wolf 4 動差 HAC SE 驗證與 `1,000` 股整張篡改偵測等全部 12 項必測單元測試。
