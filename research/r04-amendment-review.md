# R04 Temporal Evidence Contract Amendment 審查意見與修訂追蹤

- **審查日期**：2026-12-09（台北）
- **審查對象**：[r04-temporal-evidence-contract-amendment.md](r04-temporal-evidence-contract-amendment.md)（`v1.0-draft` → 修訂為 `v1.1-draft`）
- **審查角色**：唯讀對抗式稽核子代理（`Independent Amendment Auditor`，`read-only`）+ 主控代理跨權限原始 CSV 複核

---

## 1. 審查裁定摘要

- **對 `v1.0-draft` 初審裁定**：`REVISE_REQUIRED`（發現 1 項 Critical `F1`、4 項 Moderate `F2–F5`、3 項 Minor）。
- **對 `v1.1-draft` 複核結果**：`F1–F5` 與 3 項 Minor 已全數落實修訂，提案進入 **`READY_FOR_OWNER_GATE`**（其中 `F1` 轉化為明確之 Owner 裁定項目 **D2**，不私自預設）。
- **既有不變項與閘門合規**：
  - 原 `config/r04a/dataset-admission-matrix.csv` 零改動，新增 Strict PIT 觀察數維持 `0`，`Q1–Q6` 零放寬，`P2` 維持 `AUDIT_ONLY`。
  - 未執行 Stage B、R05、模型訓練、策略回測、bootstrap 或正式 E09 holdout 存取；受保護主線 `31b525a` 未變動。

---

## 2. 稽核發現與 `v1.1-draft` 修訂追蹤表

| 編號 | 嚴重度 | 稽核發現摘要 | 依據 | `v1.1-draft` 修訂處置 |
| --- | --- | --- | --- | --- |
| **F1** | **CRITICAL** | `0050-m3b-v1`（2018–2024）係 FinMind OHLC + 同提供者 TAIEX 日曆 + 14/14 證交所股息核對，並未像 2010–2017 般逐日核對 TWSE `STOCK_DAY`/`FMTQIK`；`v1.0-draft` 直接標為 `VENDOR_ONLY=0` 造成雙重標準。 | `decisions/ADR-012.md` L28、`scripts/r03a_core.py` L176、`scripts/r04_stage_a.py` L135–138 | 已於 `CRE-2`、§5.1、§5.3 誠實標註 `LEGACY_CORE_VENDOR_OHLC_UNRECONCILED`，並將「維持繼承例外 vs. 補做 2018–2024 有界 TWSE 對帳」列為 Owner 裁定項 **D2**。 |
| **F2** | **MODERATE** | §5.2 長歷史子集（2,364 日）L60 暖身開盤至開盤窗口數存在 off-by-one（依 `scripts/r03a_windows.py` 應為 `i >= 60`）。 | `scripts/r03a_windows.py` L26–34, L147, L152、`R04-STAGE-A-HANDOFF.md` L40 | 已修正為 `H5: 2,298/383`、`H20: 2,283/109`、`H60: 2,243/37`，並明確區分 `L-6F` 初始訓練 `906` 原始交易日 vs. 約 `825` 筆成熟 H20 訓練窗口。 |
| **F3** | **MODERATE** | `C4=0/9` 下 `CRE-5` 未明文禁止將股息納入預測特徵、缺經濟標籤成熟公式、且未揭露歷史拆分負向完備性未驗證。 | `R04-STAGE-A-HANDOFF.md` L11、`config/r04a/historical-version-evidence.csv` L5、`scripts/r03a_actions.py` L120 | 已於 `CRE-5` 與 §5.3 明文禁止 `C4=False` 下建構股息特徵、補齊折界標籤成熟不等式，並揭露拆分負向完備性殘餘風險。 |
| **F4** | **MODERATE** | `2017-12-29 → 2018-01-02` 跨源銜接縫與「禁止暖身向 `2015-05-04` 之前回借」未入硬性驗收條款。 | `0050-cre-long-2015-2024` 拼接邊界 | 已於 `CRE-2`、`CRE-3`、§5.3 與 §6 增列暖身硬邊界與 `2017-12-29 → 2018-01-02` 銜接縫專項驗收條件。 |
| **F5** | **MODERATE** | `E-AC1`–`E-AC3` 缺少可驗證書目欄位（DOI/URL、查核日、主／次級來源狀態）。 | `research/evidence.md` L24 | 已於 §2 補齊 DOI/ISBN/URL、查核日 `2026-12-09` 與核對深度標註。 |
| **M1–M3** | **MINOR** | §3.1 須加註各後續階段獨立 Owner Gate；§5.1 缺月改寫為 `7 個月缺 OHLCV／8 個月缺市場日曆（共 96 月）`；§6 增列 `18:00:00+08:00` 與 `T2` 日期級邊界測試。 | `owner-decision.md`、`R04-STAGE-A-HANDOFF.md` L11 | 已全數併入 `v1.1-draft`。 |

---

## 3. 原始檔案數值核對補充（彌補子代理工作區權限邊界）

唯讀子代理因沙盒限制無法讀取工作區外之 `../owner/benchmark/` 檔案，下列原標記為 `UNVERIFIED` 之數值已由主控代理於本工作階段透過唯讀 Python 稽核直接核對原始檔案確認無誤：

- `../owner/benchmark/r04-stage-a-v1.0/verified-subinterval-coverage.csv`：`2015-05-01`–`2017-12-31` 共 `659` 交易日、`coverage=1.0`、`strict_PIT_qualified=0`。
- `../owner/benchmark/r03a-v1.0/ohlcv-reconciliation.csv`：`2015-05-04`–`2017-12-29` 共 `659` 日全數 `('EXACT_MATCH', 'official primary')`（`0` 筆 `VENDOR_ONLY`）；`2015-05-01` 前為 `1,177` 筆 `EXACT_MATCH` + `140` 筆 `VENDOR_ONLY`。
- `../owner/data/0050-m3b-v1/bars.csv`：`2018-01-02`–`2024-12-31` 共 `1,705` 交易日；銜接後 `2015-05-04`–`2024-12-31` 合計 `2,364` 交易日。
- `../owner/benchmark/r04-stage-a-v1.0/inherited-corporate-vintage-evidence.csv`：18 件繼承最終金額公告時間介於 `14:10:13+08:00` 至 `17:57:49+08:00`（全數 `> 13:30` 且 `< 18:00`，領先除息日 2–3 交易日；最晚為 `2019-01-17T17:57:49+08:00`，距 DC1 差 2 分 11 秒）。

---

## 4. 獨立性揭露與未決驗收（依 `ANTIGRAVITY-RESEARCH-TAKEOVER.md` §2）

- 本次對抗式審查係於**同一 Antigravity 工作階段內**由唯讀子代理執行，尚未於獨立乾淨 clone（clean-clone）會話重跑。
- 若 Owner 認為本階段（純文件 Amendment 提案）可於此處裁定，核准後實作完 CRE 驗收腳本與證據時，可再由 Owner 決定是否另開獨立 Antigravity 審查工作階段執行乾淨 clone 獨立複核。

---

## 5. ADR-032 實作與乾淨 Clone 獨立複核（D5-A 執行紀錄 · 2026-12-09 台北）

Owner 核准 D1-A 至 D5-A（登錄於 [ADR-032](../decisions/ADR-032.md)）後，已完成 `scripts/r04_cre.py` 與 `tests/test_r04_cre.py` 實作、封存候選包 `.output/r04-amendment-freeze/`，並於獨立乾淨暫存 clone（由 `owner/main` @ `31b525abec2095bed33289911af84c5f8dbcc9c1` 檢出並解開 overlay）完成離線重建與雙重 replay 驗收，另派發第二位唯讀稽核子代理（`Clean-Clone Implementation Auditor`）逐行審查程式碼與封存產物：

- **審查裁定**：`PASS_WITH_NOTES` → 4 項防禦性附註（`N1–N4`）已全數加固為 **`PASS`**：
  - `N1`：被拒前段 `0050-r03a-extension-pre201505` 之 `provenance_class` 精確標為 `PARTIAL_TWSE_OVERLAP_WITH_GAPS_AND_VENDOR_ONLY`。
  - `N2`：`compute_fold_capacities` 獨立呼叫時保留缺 `C3` 事件為 `(ex_date, None)` 以確保 `economic_label_mature` fail-closed（並新增單元測試）。
  - `N3`：`check_cre3_price_and_stitch` 增列 `math.isfinite()` 防護；`check_cre2_calendar_and_warmup` 顯式驗證 OHLC 4 鍵齊備；`resolve_event_availability` 顯式驗證 `precision in ("T2", "T3")` 與 `date.fromisoformat()`（並新增單元測試）。
  - `N4`：乾淨 clone 重跑腳本將兩次 `scripts.r04_cre`、`diff -qr` 與 `scripts.r04_stage_a` 雜湊校驗輸出完整寫入 `.output/r04-amendment-freeze/clean-clone-replay.log`。
- **不變項與閘門確認**：`config/r04a/dataset-admission-matrix.csv` SHA-256 維持 `9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066`；新增 Strict PIT 維持 `0`；`stage_b_authorized=false`、`r05_authorized=false`、`e09_holdout_untouched=true`；受保護主線 refs 與乾淨度於驗證前後皆無差異。
- **獨立性揭露**：第二階段複核已結合「真實外部乾淨 Git clone 離線從零重建 `.venv` + 雙重 replay」與「同父工作階段派發之獨立唯讀子代理逐行程式碼稽核」。
