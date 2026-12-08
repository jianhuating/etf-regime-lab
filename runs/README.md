# M1A synthetic baseline runs

From this clone's root, verify the approved shared fixture and use the
existing locked environment.

```sh
(cd ../datasets/dev/m1a-v1 && shasum -a 256 -c SHA256SUMS)
UV_OFFLINE=1 ./scripts/check
.venv/bin/python -m scripts.m1a --input-dir ../datasets/dev/m1a-v1 \
  --config config/m1a/initial.json --output .output/m1a/initial
```

Use `alternate.json`, `cost.json` or `corporate.json` from `config/m1a/`
and a corresponding output directory to run the other frozen cases.
In an owner evaluation clone, pass the shared fixture location to
`--input-dir` and set `ETF_LAB_ROOT` to the lab root for `scripts/check`
if the clone is outside the default layout.

Each run emits `manifest.json`, `daily-nav.csv`, `fills.csv`, and
`data-quality.json`. The manifest records exact argument tokens, input
and lock hashes, instrument roles, assumptions, and output hashes.
Rerun the same command from the same commit and compare all four files
byte for byte. Copy the first run to a separate local directory before
repeating the original command.

## Input and ledger conventions

- Use `sessions.csv` for the unique, ordered calendar, with optional
  `sessions_end` in config. Supply raw OHLCV ordered by date within
  each symbol. An optional bar column `open_available` accepts `0`
  or `1`; the default is `1`. Marking an open unavailable retains its close.
- B0 holds TWD cash. B1 buys the comparison instrument at its first
  eligible open. B2 uses the signal instrument's split-restated closes
  and buys or sells the traded instrument at an eligible open after
  the target changes. A fresh close target supersedes a pending order.
- Missing signal closes reset the SMA warm-up and cancel pending entries.
  A pending exit remains eligible on the next available open. A held
  position with a missing close is marked using its last split-adjusted
  close and flagged as stale. Final positions are marked at the close.
- Slippage is a fraction of raw open, applied adversely by direction.
  Commission is a flat TWD charge per fill. Buys reserve this fee
  before sizing whole shares. Fractional split shares and a sell fee
  exceeding available cash plus sale proceeds before fees
  are outside the supported contract.
- Splits apply before the open. Dividend entitlement uses shares at
  the prior close and cash is credited before the open on the supplied
  payment date. Unpaid entitlements stay outside cash and NAV. The
  daily ledger records split share changes, entitlements and payments.

## Run registry

| ID | Config | Evidence directory | Purpose |
|---|---|---|---|
| M1A-initial | `initial.json` | `.output/m1a/initial/` | Same-symbol B0/B1/B2 and zero-cost arithmetic |
| M1A-alternate | `alternate.json` | `.output/m1a/alternate/` | Independent trading-instrument mapping |
| M1A-cost | `cost.json` | `.output/m1a/cost/` | TWD 1 commission per fill |
| M1A-corporate | `corporate.json` | `.output/m1a/corporate/` | Split continuity and dividend entitlement/payment |

The acceptance tests also derive unavailable or missing execution
sessions from the shared inputs. These runs establish synthetic accounting
and timing behavior only.

## Integrated verification

From a writable evaluation clone, set `ETF_LAB_ROOT` to the project root
and run `./scripts/check_m1a`. The command verifies the shared checksums,
recreates the locked environment offline, runs Ruff, pytest and the M0.5
smoke check, and writes all five M1A cases. It repeats the initial case at
the same output path and compares the manifest and data artifacts.

## M1B offline FinMind adapter

Run `UV_OFFLINE=1 ./scripts/check_m1b` to verify both frozen fixtures,
run the integrated M1A checks and the M1B oracle tests, and repeat the
M1B command byte for byte. In evaluation clones, set `ETF_LAB_ROOT` to
the shared lab directory. To run only the adapter in the locked environment:

```sh
fixture=../datasets/dev/m1b-adapter-v1
.venv/bin/python -m scripts.m1b --data-class synthetic \
  --input-dir "$fixture" \
  --config config/m1b/synthetic.json --output .output/m1b-synthetic
```

The input directory must contain `source.json`, `sessions.csv`,
`actions.csv` and `suspensions.csv`. Alternatively, pass all four paths
with `--source`, `--sessions`, `--actions` and `--suspensions`.
Use a run subdirectory under `.output/`. The command leaves the saved
provider response in place. It emits validated OHLCV under `normalized/`
alongside the supplied sessions, actions and suspensions. The remaining
outputs are `daily-nav.csv`, `fills.csv`, `data-quality.json` and
`manifest.json`. The manifest records the provider and dataset, exact
arguments, input, config, lock and output SHA-256 hashes, commit, row
counts, and ledger reconciliation.

- Use one symbol across all three roles. Provide an ordered session
  calendar with `date` and a suspension CSV with `symbol,date`. An
  empty suspension or actions file still requires its header. A
  suspension retains the session, prevents fills and resets SMA
  warm-up through the missing signal bar. A missing bar with no
  suspension, or a bar on a documented suspension, fails validation.
- The actions CSV uses the M1A fields and accepts optional
  `payment_available_at` for a dividend. Supply a timezone-aware ISO 8601
  timestamp on the payment date when supported by evidence. A timestamp
  strictly before 09:00 Asia/Taipei permits credit before the open.
  Otherwise the adapter credits at the payment session close.
  Entitlement uses the pre-ex-date close shares, including when a
  split shares the ex date. Raw bar prices are unchanged.
- The owner can use `--data-class historical` locally with the authorized
  saved response and an owner-supplied config and input files. The
  execution convention is identical to the synthetic adapter run.
  Coverage and source completeness depend on the supplied calendar,
  action and suspension records. The shared fixture is fabricated
  and demonstrates ledger behavior only.

## M2 因果特徵與事件診斷

從 clone 根目錄執行 `UV_OFFLINE=1 ./scripts/check_m2`。驗收先核對
M2 fixture 雜湊，執行 M1B 與其內含的 M1A、M0.5 驗收及 M2 測試，
再比較兩次指令相同的 M2 輸出。單獨執行診斷的方式如下。

```sh
.venv/bin/python -m scripts.m2 --data-class synthetic \
  --input-dir ../datasets/dev/m2-v2 --config config/m2/synthetic.json \
  --output .output/m2-synthetic
```

輸入使用既有日頻 `sessions.csv`、`bars.csv` 與 `actions.csv`。
以版本化設定指定 ETF、視窗及門檻。輸出包含 `features.csv`、
`labels.csv`、`candidates.csv`、`metrics.csv`、`matches.csv`、
`data-quality.json` 與 `manifest.json`。Owner 可在凍結後用自行
準備的同格式資料及 `--data-class historical` 做本機涵蓋率診斷。

### 時間與配對語義

- `feature_available_at` 是完整 OHLCV 可用的交易日。可用階段為收盤；
  fixture 沒有實際發布時間。以各觀測當天已生效的累積拆分比例將原始
  收盤、最低價換算到共同起始基準。成交量使用原始單位。缺列視為
  無有效收盤，重置相鄰視窗與 regime 確認狀態。
- E01 比較量縮、量縮加上最低價嚴格高於前五日最低價，以及只調整量縮
  門檻的敏感度。E02 以 E01 組合為比較基準，再加入正 SMA 偏離，
  敏感度只換用 SMA20。E03 比較原始位移與波動標準化位移。母體變異數
  使用截至 t−1 的十個單日報酬，變異數為零時標準化欄位留空。
  E03 敏感度只把原始位移門檻從 2% 改為 3%。
- 候選用當日因果分數。E01、E02 只產生正方向。正分數依序對應
  `FLAT->BULL`、`up`、`trough`；負分數對應
  `FLAT->BEAR`、`down`、`peak`。其餘 regime 方向仍獨立報告。
  `candidates.csv` 也保留各規則未觸發與暖機不足的日期。
- Regime 首次確認的整段初始化日期維持 unknown，停牌後的重新初始化亦同。待確認切換在
  另一有效狀態出現後若確定未成立，其日期成為已知非事件。跨缺口或
  尾端未確認的切換維持未知。`label_available_through` 記錄每筆
  已知標籤最早所需的交易日；`confirmed_at` 只用於已確認事件。
- 每項消融使用該事件標籤已知且該項所有變體特徵皆可用的共同日期。
  真事件與候選都必須落在這些日期。涵蓋率是共同評估日數除以該事件
  類型的已知標籤日數。配對在同 ETF、類型、方向內依指定容許距離
  一對一完成，日期差使用未刪節的交易日索引。沒有分母的欄位在 CSV
  留空，鄰欄提供原因。配對輸出同時列相對事件日與確認日的有號延遲。
- 此命令執行事件工程診斷。三類事件與各消融獨立報告。合成輸出
  可驗證實作，歷史樣本量與交易成效需由後續資料與驗證確認。

## M3A 狀態機與 walk-forward 診斷

在 clone 根目錄執行 `UV_OFFLINE=1 ./scripts/check_m3a`。驗收核對
M3A 注入分數的 oracle，保留 M2 及其前序回歸，然後比較兩次相同命令的
M3A 輸出。端到端只使用鎖定的 M2 v2 合成資料。若只需執行 M3A：

```sh
.venv/bin/python -m scripts.m3a --input-dir ../datasets/dev/m2-v2 \
  --config config/m3a/synthetic.json --m2-config config/m2/synthetic.json \
  --oracle ../datasets/dev/m3a-v1/oracle.json --output .output/m3a-synthetic
```

指定 `--oracle` 時，執行前會驗證三條狀態序列、停牌履約及標籤可用性，
並將 `oracle-check.json` 和輸入雜湊寫入執行證據。
輸出格式列於 `schemas/m3a-artifacts.json`。逐日狀態、開盤與收盤目標、
實際曝險及延後旗標在 `states.csv`；成交在 `fills.csv`。B0／B1／B2
各有獨立逐日帳本與成交表。以相同日曆、資金與成本比較；B2 以設定中的
SMA(5) 作為工程對照。未另外指定手續費時採零成本，成本可由設定重跑。

- E04 兩狀態以正位移為 BULL，其餘為 BEAR。E04 三狀態採 ±2% 門檻，
  等號進入方向狀態。E05 沿用進場門檻，以 ±1% 含等號退回 FLAT，
  每個收盤只轉換一次。BULL 目標持有，其餘狀態目標現金。
- 未知分數將狀態重設，並取消待進場。既有持倉的現金目標持續到首個
  可成交開盤，期間的收盤分數不能取消此待退場目標。停牌缺列延用上次
  收盤估值並標記。當日開盤先執行已存在的目標，之後的收盤分數才可
  更新目標。
- `transitions.csv` 只計未知切段內的有效狀態切換。切換後五個交易日
  內回到原狀態計一次震盪，途中遇未知則停止查找。每筆震盪列出回返日期
與經過交易日數。`transition-delays.csv`
  以 E04 三狀態為基準，同 ETF、同目的狀態於五個交易日內一對一比較。
  規則晚於基準記正值，未配對仍列出。成交延遲以收盤目標生效日至
  成交開盤的交易日差計算。周轉使用總成交金額除以平均收盤 NAV；
  曝險率為期末持股大於零的日數占比。
- `folds.csv` 記錄初始訓練 24 日及每折 8 日驗證的擴增視窗。
  `fold-evidence.csv` 依列說明標籤是否可用。標籤可用日必須嚴格早於
  驗證起始日。無效、跨界、未知列有拒絕原因；未完成的驗證折不輸出。
  無模型擬合、調參或驗證績效估計。所有結果僅供合成工程驗收。

## M3B E06 固定規則與 multinomial logistic regression

從 clone 根目錄執行 `UV_OFFLINE=1 ./scripts/check_m3b`。它核對
`m3b-v1` oracle、保留 M0.5–M3A 回歸，再以 `m2-v2` 比對兩次
端到端輸出。單獨執行方式如下。

```sh
.venv/bin/python -m scripts.m3b --input-dir ../datasets/dev/m2-v2 \
  --config config/m3b/synthetic.json --m2-config config/m2/synthetic.json \
  --output .output/m3b-synthetic
```

`config/m3b/historical.json` 保存 Owner 本機使用的 2018–2020 起始訓練
及 2021–2024 四折驗證。日曆以日期範圍選日期，範圍邊界可為非交易日。
歷史每折每類訓練／驗證下限為 30／10 筆，合成設定為各 1 筆。
合成輸出固定標示證據不足，歷史資料與最終 holdout 由 Owner 分開保管。

- `labels.csv` 以五日位移為唯一特徵，以 t+5 的連續 21 筆收盤之
  20 日報酬離線標記三狀態。標籤的 ±2% 邊界為嚴格不等號，
  固定規則對當日位移使用含等號的門檻。兩者皆按各自可用的拆分時點。
- `fold-evidence.csv` 列出排除原因。訓練標籤可用日嚴格早於
  驗證起始或提前 5 個交易日的界線，驗證標籤須在折內確認。
  兩種 gap 共用同一組可評估驗證列。訓練類別達門檻時才擬合模型；
  驗證類別數用於比較資格。Scalers、權重、類別頻率、覆蓋率和
  非重疊五日區塊數在 `folds.json`。
- `predictions.csv` 列出固定規則和可用模型的個別預測，以及
  訓練類別頻率對照。`class-metrics.csv` 保留分母，`folds.json`
  另列三類 recall 平均、機率的 multiclass Brier（各類平方誤差總和的
  樣本平均）及十等寬信心區間。未收斂折保留原因，模型預測留空。
- `economics.json` 與兩份政策 CSV 使用每折共同日曆區間，
  從驗證起始到可於折內取得 t+5 標籤的最後訊號日。區間由日曆決定。
  區間內成交目標只由當日可用分數決定，模型資格與經濟診斷分開。
  每折由 TWD 100,000 現金開始，B2 採 SMA(5)，單位為整股。
  基本成本為每筆 TWD 20 與 0.1% adverse slippage，另有零成本、
  加倍成本和基本成本下延後至第二個可成交開盤。未成交時相反目標
  取代舊目標。收盤 NAV 納入實際成本，回撤峰值包含起始現金。
- `decision.json` 以 gap 0 為主、gap 5 為敏感度，分開報各 ETF。
  合格折等權，以同一驗證列做配對 circular moving-block bootstrap。
  每次各折以固定 seed 1326 抽 20 列連續配對區塊，依折長截斷。
  2,000 次中有任一折缺類的重抽不納入，少於 1,000 次有效重抽即
  證據不足。95% 百分位使用線性插值。
  經濟閘門採同折淨報酬差的平均與各折回撤增加的最大值。
- `manifest.json` 記錄完整命令、commit、參數、設定、輸入、鎖檔與
  產物雜湊。M2 標籤及既有執行程式沿用基準。以上成本與合成結果用於
  情境與工程驗收。

M3B 整合驗收採 ADR-012 的經濟區間、B2 SMA(5)、股利時間、
逐折回撤差與 bootstrap 百分位。私有歷史輸出與雜湊由 Owner 另行封存。

## M4A E08 交易成本與成交韌性

從 clone 根目錄執行 `UV_OFFLINE=1 ./scripts/check_m4a`。它核對
`m4a-v1` oracle、重跑 M0.5–M3B，並以 `m2-v2` 執行兩次 E08，
逐位元比對輸出。單獨執行方式如下。

```sh
.venv/bin/python -m scripts.m4a --input-dir ../datasets/dev/m2-v2 \
  --config config/m4a/synthetic.json --output .output/m4a-synthetic
```

版控的合成及歷史設定參考對應 M3B 折次與成本、M2 特徵設定。
Owner 可用 `config/m4a/historical.json` 在本機執行已核准的開發資料。
B0、B1、B2 SMA(5)、固定規則與曝險配對對照共用各折的驗證首日至
驗證期倒數第六個交易日（含）。每折從現金起算，期末依收盤估值。
固定規則只讀因果五日位移，±2% 均含等號，BULL 持有，其餘現金。

- `daily.csv` 保留持股、成本、曝險、現金、股息、NAV 及壓力標記；
  `fills.csv` 記錄成交與延遲。整股、公司行動、收盤決策與開盤成交沿用
  帳本。基本成本每筆 TWD 20、單邊滑價 0.10%，另跑零成本、雙倍摩擦
  與基本成本下第二個可成交開盤。稅費欄位為 TWD 0，狀態為
  `unmodeled`。實際成本與稅費留待具來源的設定。
- 曝險配對對照按每一成本情境重跑訓練帳本。訓練每個交易日等權，
  驗證前將平均收盤 ETF 市值／NAV 凍結為一次買入的預算權重。
  首個合格開盤（延遲情境第二個）在預算內買入最多整股。預算不足一股時
  維持現金，之後也不重試。餘額與股息留在現金。訓練區間無有效訊號
  或無可成交開盤時，配對對照與差額為 NA，並列原因。
- `summary.json` 逐折報淨報酬、回撤、周轉、成交、配對差額、
  收盤曝險與持股天數，並保留各組最差淨報酬折及最大回撤折。
  曝險配對比較持有市值比例，波動配對需另行驗證。回撤峰值包含起始
  現金。周轉為總成交金額除以平均收盤 NAV。
- `stress.json` 分別彙總壓力、非壓力與未知日，保留區間及有效
  NAV 日報酬分母。高波動採截至前一日的 20 筆連續日報酬母體標準差
  ≥2%。隔夜跳空用原始開盤與前一有效收盤的拆分一致基準，絕對值 ≥2%。
  不可成交含缺價與開盤不可交易，stale mark 只計持倉仍用前值估價。
  標記可重疊。首日 NAV 日報酬以前一日未投入的起始現金為分母。
- `manifest.json` 保存 commit、工作樹狀態、完整命令、參數及
  輸入／設定／鎖檔／產物雜湊。年度折次與壓力日切片供 Alpha Decay
  與 Crowding Stress 開發診斷。合成結果僅用於工程驗收。

M4A 整合版的限額買入與稽核在 `scripts/m4a_ledger.py`。共用
執行定價、公司行動、NAV 績效與凍結上游流程沿用既有實作。
跨軌同折與私有歷史重跑證據存於 Owner 的 benchmark 封存。

## M4B E07 未槓桿主規則與反向商品映射

從 clone 根目錄執行 `UV_OFFLINE=1 ./scripts/check_m4b`。它校驗
`m4b-v1`、重跑 M0.5–M4A、執行手算 oracle，再以 `m2-v2` 中的
兩個獨立合成標的驗證端到端重跑。也可單獨執行：

```sh
.venv/bin/python -m scripts.m4b --input-dir ../datasets/dev/m2-v2 \
  --config config/m4b/synthetic.json --output .output/m4b-synthetic
```

歷史設定由 Owner 本機使用，指定 LONG＝0050、INVERSE＝00632R。
LONG 的 `sessions.csv`、`bars.csv`、`actions.csv` 沿用 M4A 格式。
INVERSE 另外提供 `inverse/bars.csv` 及 `inverse/corporate-actions.json`。
兩檔路徑都由設定指定，價格以共用日曆對齊。較晚上市與停牌可在來源
缺少價格列，收盤資產估值沿用已知標記並列 stale。輸入使用原始價格。

反向公司行動 JSON 為陣列，每列包含 `symbol`、`type` 與
`effective_date`。拆分列另含正整數 `old_units`、`new_units`。
有畸零返還時同時設定 `reference_nav`（換發後每單位參考 NAV）
與 `cash_pay_date`。不足一單位的比率乘參考 NAV，以精確分數做等價
ROUND_HALF_UP 至 TWD 1。有效日開盤前認列應收，發放日收盤才轉現金。
股息列使用 `cash_per_share`、`payment_date`，並可依既有規則加
ISO 8601 `payment_available_at`。合成端到端設定的反向公司行動為空，
反分割由 `m4b-v1` 獨立驗收。

### 比較與帳本

- `fixed` 保留 E06／E08 的五日位移、±2% 含等號，以及 BULL 持有
  LONG、其餘現金。唯一變體 `inverse_mapping` 將 BEAR 映射到實際
  INVERSE 資料序列。FLAT 或遺失訊號改為現金目標。固定規則仍保留 M4A
  缺訊號退場的保守順序，B2 保留 SMA(5) 行為。
- 同折、同成本與同日期，從現金開始比較 B0、B1、B2、兩條規則與兩個
  固定權重對照。曝險權重沿用 M4A 定義，訓練帳本包含模擬賣出稅。
  `risk_matched` 以含稅初始現金起算的日 NAV 報酬母體標準差，
  將訓練期映射波動除以 B1 波動。權重截在 0 到 1，驗證期只用這個
  初始預算買一次 LONG。基準波動缺失或為零時列 NA，亦報驗證剩餘
  波動差。訓練與驗證的帳本各自從現金開始，驗證尾端排除五個交易日。
- `tax_only`、`base`、`double`、`extra_delay` 都以賣出成交金額的
  0.10% 模擬賣出稅，金額以 Decimal 計，不作整元進位。
  基本情境為每筆 TWD 20 與單邊 0.10% adverse slippage。
  雙倍情境加倍手續費與滑價，稅率相同。當日開盤僅作成交價格代理。
  同開盤先賣後買採模擬淨售款即時可用。每腿獨立累計合格開盤，
  新目標取消或替換不再需要的腿。現金及兩商品持股每天獨立對帳。
- `daily.csv` 保留股數、現金、應收、標記價格與 NAV。逐筆
  `fills.csv` 以日內 `sequence` 區分同日兩腿。
  `fold-evidence.csv` 保存訓練期、驗證期、權重與缺值理由。
  `summary.json` 儲存淨報酬、曝險、波動、回撤、周轉及成本，
  `manifest.json` 記錄版本、命令與雜湊。

### E09 登錄草案

E09 狀態為待 Owner 核准。開封前需登錄資料期間與 SHA-256、策略與
最強簡單對照的 commit／設定、依來源核對的成本、成本後風險調整門檻、
不確定性及 go/no-go 判準。M4B 合成與開發診斷只供決定是否啟動 E09。

M4B 整合採 ADR-016 的逐腿開盤計數。缺訊號造成的退出在停牌後延續，
直到舊持倉出場，才可依當日收盤重新決定買入。整合驗收比對
Work 凍結歷史帳本與 Antigravity 同設定合成及基本成本結果。

## E09 前瞻驗證合成工程

從 clone 根目錄執行 `UV_OFFLINE=1 ./scripts/check_e09`。它校驗
`e09-v1` oracle、重跑 M0.5–M4B，並以 `m2-v2` 逐位元比較重跑。
單獨執行方式如下：

```sh
.venv/bin/python -m scripts.e09 --config config/e09/synthetic.json \
  --output .output/e09-synthetic
```

CLI 只接受合成設定，且要求固定的 `m2-v2` SHA-256 校驗清單與內容。
設定預設選 `SYN-REGIME`，訓練 2026-01-05 至 02-12，評估 02-13
至 03-11。評估 19 個共同交易日，全窗估值，包含停牌。設定可更換
同一 fixture 中的標的。程式沒有可讀取正式 holdout 的輸入參數。

各情境先用相應成本及延遲重跑獨立的訓練帳本，將每日 ETF 市值／NAV
平均凍結至 `weights.json`。驗證各策略重新以 TWD 100,000 現金起算，
暖機只提供訊號歷史。固定規則在收盤的五日位移達 +2% 後才排進場，
缺訊號先退出。曝光配對以凍結預算在首個合格開盤一次買進，延遲
情境移至第二個。B0、B1、B2 SMA(5) 為同期次要對照。

`daily.csv`、`fills.csv` 逐日與逐筆列出現金、股數、NAV、股息、
手續費、滑價與賣出稅。三情境為基本（每筆 TWD 20、單邊滑價 0.10%）、
雙倍手續費及滑價、基本成本加一個合格開盤延遲。賣出稅一律以
成交金額的 0.10% 模擬，Decimal 不作整元進位。

`paired-returns.csv` 以共同日序列逐日扣除主要對照的 NAV 簡單報酬，
首日分母為起始現金。平均差乘 252 作年化近似。`summary.json` 報
實際累積報酬、日波動、回撤、曝險、周轉、成本與完整進出場數。
95% 區間以 paired circular moving-block bootstrap，固定 seed 1326，
20 日區塊、2,000 次抽樣；循環串接後截為原長度，百分位線性內插。

閘門先查資料／成交證據、250 日與 10 次完整進出場。資料充分後，
年化增量至少 +1 個百分點、回撤最多 15% 且比對照最多多 5 個百分點，
兩個壓力情境的增量均不得為負。其餘達標且 95% 下限大於零才為
`go`；區間下限未排除零時為 `insufficient_evidence`。
合成 CLI 的整體狀態固定是 `engineering_diagnostic`，普通日線開盤
代理所產生的判定為證據不足。Manifest 保存候選 commit、命令、資料、
設定、鎖檔及產物雜湊。

E09 合成整合採 ADR-018 的 fixture 雜湊與完整精度判定。
整合驗收包含 250 日非定值的配對區塊重抽。正式 holdout 須待 Owner
另行登錄及核准，再建立對應的執行入口。

## M5 第一階段合成研究工作台

從 clone 根目錄執行 `UV_OFFLINE=1 ./scripts/check_m5`。驗收會
校驗 `m2-v2`、`e09-v1` 和 `m4b-v1`，執行既有 E09 回歸與 M5
測試，再用同一份 E09 輸入重建兩次並逐檔比對。

手動重建使用本 clone 產生的 E09 合成帳本。

```sh
.venv/bin/python -m scripts.e09 --config config/e09/synthetic.json \
  --output .output/m5-e09
.venv/bin/python -m scripts.m5 --source .output/m5-e09 \
  --config config/m5/synthetic.json --output .output/m5-workbench
```

在離線瀏覽器開啟 `.output/m5-workbench/index.html`。選取兩個 run
檢查資料、交易日曆、成本與執行條件，再依 run、情境、策略和日期
查看開盤執行、收盤決策及期末帳本。E09 評估起始日的開盤前沒有
評估期收盤訊號。同日收盤若固定規則得到有效的現金訊號，會另列
決策時間與原因。M4B oracle 用於重播原有停牌、遞延與取消案例。
所有成交都是模擬，正式 E09 holdout 維持未開封。

`registry.json` 記錄來源及完整性，`decision-trace.json` 以
`(run_id, symbol, scenario, strategy, date)` 定位逐日證據。
`manifest.json` 記錄基準及建置當下的 commit、來源與產物 SHA-256、
設定及相對路徑重建指令。若來源遺失、雜湊不符或格式錯誤，CLI
生成診斷報表並回傳 2，該 run 不會進入有效比較。

## E10 歷史批次重播與逐日模擬

從指定 clone 的根目錄執行 `UV_OFFLINE=1 ./scripts/check_e10`。
驗收會核對共用案例與 fixtures，執行既有 M0.5–M5 回歸與 E10
案例測試，再用 M5 驗證過的批次帳本與 E10 逐日帳本對帳。兩次重建
使用同一來源及輸出路徑，並逐檔比對。產物路徑由指令印出。

若已有同一 clone 產生的 M5 報表，指定該次的 `run/` 目錄作為
`--batch`，並指定空白輸出目錄供 E10 逐日重播。

```sh
.venv/bin/python -m scripts.e10 replay --batch .output/m5-run \
  --output .output/e10-run
```

產物包括 `decision-trace.json`、`comparison.json`、`manifest.json`
和兩份 checkpoint。比對依標的、情境、策略與交易日對齊，列出每日帳本
及成交計數。欄位差異附上兩側值。CLI 在對帳有差異時回傳 1，在輸入或
設定錯誤時回傳 2。金額保留十進位精度，交易時點保留開盤與收盤時段。

逐日手動執行時，可從凍結 fixture 取出指定交易日的版本化合成事件，
再提交給本機 checkpoint。以下示範送出第一天，並匯出目前帳本。

```sh
.venv/bin/python -m scripts.e10 init --stream e09 --checkpoint .output/manual/checkpoint.json
.venv/bin/python -m scripts.e10 event --stream e09 --date 2026-02-13 \
  --output .output/manual/first.json
.venv/bin/python -m scripts.e10 apply --stream e09 --checkpoint .output/manual/checkpoint.json \
  --event .output/manual/first.json
.venv/bin/python -m scripts.e10 export --stream e09 --checkpoint .output/manual/checkpoint.json \
  --output .output/manual/decision-trace.json
```

下次可直接送出下一個核准交易日，使用原 checkpoint 接續。相同日期且
JSON 內容相同的事件重送時，回傳 `accepted_rows=0`，原檔逐位元保留。
若日期已提交但內容不同、跳日、schema 未知或 checkpoint 不相容，該次
提交會被拒絕。事件接受時以單一檔案原子更新帳本、成交及狀態。M4B
驗收模式使用 `--stream oracle`，第一日為 2026-03-02。所有報表、
事件檔及 checkpoint 置於本 clone 的 `.output/`。正式 holdout 維持未開封。
