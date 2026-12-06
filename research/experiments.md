# Prioritized experiment backlog

All hypotheses are untested. Before each run fill `templates/experiment.md`, freeze scope and metrics, and register all outcomes. Use same cost, dates, splits and capital within comparisons. Do not change holdout after seeing results.

| ID | Hypothesis | Control vs variant | Main evidence / rejection criterion | Gate |
|---|---|---|---|---|
| E00 | Data and accounting are reliable | Independent source sample and hand-calculated fixtures vs pipeline | Missing/duplicated sessions, adjustment/fill/ledger discrepancy; any material unexplained discrepancy blocks | M1 |
| E01 | Sequential price-volume pattern adds signal | Volume contraction alone vs contraction + causal failure to make new lows | Incremental balanced accuracy/event precision and economic value on validation; no gain rejects | M2 |
| E02 | Mean deviation adds distinct information | Price-volume only vs plus normalized MA deviation | Ablation across folds; check correlation and regime dependency | M2 |
| E03 | Normalized movement is more stable | Fixed point move vs percentage/ATR/volatility-scaled movement | Cross-period parameter stability and predictive quality; no future scale | M2 |
| E04 | Neutral state reduces whipsaw | Two-state BULL/BEAR vs three-state BULL/FLAT/BEAR with comparable confidence; plus long/cash control | Net churn cost, exposure, whipsaw, drawdown, missed upside; compare same mapping/risk where possible | M3 |
| E05 | Hysteresis improves transitions | Single threshold vs distinct entry/exit thresholds and optional cooldown | Reduced churn without excessive lag or lost net value | M3 |
| E06 | Model complexity adds durable skill | Rule score → logistic → LightGBM; HMM/change-point optional | Walk-forward incremental benefit, calibration, uncertainty, parameter stability; reject unnecessary complexity | M3 |
| E07 | Portfolio mapping adds value beyond exposure | 0050/cash vs 0050/00632R vs 00631L/cash/00632R, only when approved | Actual product history; equal-risk and common dates; cost, risk and compounding effects; compare leverage-matched passive control | M4 |
| E08 | Edge survives implementation friction | Base assumptions vs cost increases, delayed fills, gaps, liquidity and missing data | Sensitivity and risk budget; failure if edge depends on unrealistic fills | M4 |
| E09 | Result generalizes | Frozen selected strategy vs strongest simple baseline on locked final holdout; second ETF separately if licensed | Predeclared net risk-adjusted threshold, uncertainty and regime stability; reject if weak or inconclusive | M4 |
| E10 | Research and simulation semantics match | Historical event replay vs paper workflow | Same input → same decision; reconciliation and trace consistency | M5/M6 |

Later branch (not approved): intraday data, other markets, macro/alternative data, neural models or RL. Each needs a hypothesis, evidence for unmet need, lawful data and a new decision. No exploration by model proliferation alone.

## AI-aware Robustness 補充待辦 · 2026-12-06

原 E00–E10 的 ID、意義與里程碑閘門沿用。下列名稱是待辦項目，正式註冊時才編配
新 ID 或掛到既有實驗。英文來源報告的 H1–H8 保留原編號，屬於外部研究假說。

| 待辦與追溯 | 設計及可推翻條件 | 階段 |
| --- | --- | --- |
| Alpha Decay（來源 H1、H3、H8，R13–R14） | 凍結特徵與簡單對照，按時間比較固定窗口的訊號分數、樣本量及成本後增益。報告區間、事件密度及跨期不穩定性。增益持續衰減或不穩定時，標記衰減風險。把市場變化與 AI 採用因果分開。 | M3 探索、M4 驗證 |
| Crowding Stress（來源 H4、H5，R15–R17） | 先比較高波動與普通時段的曝險重疊、周轉、延遲與成本敏感度。只有取得有時間戳與權利的流量、折溢價或深度資料後才加入代理變數。若結果依賴單一代理、壓力定義或極端期間，視為證據不足。成交摩擦與 E08 共用。 | M3–M4 |
| 來源 H2、H6 | 基準曝險與複雜度增益沿用 E06／E09 的消融、同條件比較與驗證。 | M3–M4 |
| 來源 H7 | 只有選用 ML／LLM 模型時才驗證版本擾動與封存重跑。 | 選用模型後 |

M2 只把三種事件作為 E01–E03 的候選評估維度。每種事件各自記錄有效樣本、
精確率、召回率與延遲，不以合併分數取代單項結果。輸入與評估契約仍待 Owner 核准。
