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
