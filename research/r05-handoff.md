# R05 下行與風險目標研究交付報告（ADR-035）

- **日期**：2026-12-09（台北）
- **規格依據**：[ADR-035](../decisions/ADR-035.md) · [r05-design-proposal.md](r05-design-proposal.md)（`v1.1-draft`）· [r05-design-review.md](r05-design-review.md)
- **證據層級**：`evidence_tier = CRE_DEVELOPMENT_ONLY` · `strict_pit_certified = False` · 新增 Strict PIT = `0`
- **不變項**：原 `config/r04a/dataset-admission-matrix.csv`（SHA-256 `9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066`）未變動；`Model-v0` 與 `P2 = AUDIT_ONLY` 不變；`r06_authorized = False`；`e09_holdout_untouched = True`；受保護主線 `31b525a` 未變動。

---

## 1. 實驗重現與驗證摘要

- **程式與測試**：[scripts/r05_downside.py](../scripts/r05_downside.py)、[tests/test_r05_downside.py](../tests/test_r05_downside.py)
- **離線回歸與決定性重跑**：
  - `UV_OFFLINE=1 ./scripts/check_e10` 通過（Ruff lint／format、`200 passed in 2.76s`，含既有 196 項與新增 4 項獨立手算／邊界 R05 測試，以及 M1A–E10 全數回歸）。
  - 兩次執行 `.venv/bin/python -B -m scripts.r05_downside` 產出之 5 份產物（`r05-primary-comparisons.csv`、`r05-fold-breakdown.csv`、`r05-decision-diagnostics.csv`、`r05-predictions.csv.gz`、`r05-summary.json`）`diff -qr` 逐位元一致。

---

## 2. 主確認家族結果（`PRIMARY_CONFIRMATORY` · `CRE_LONG_6F` × 經濟域 · `B = 5,000`）

| 比較 ID | 軌道／目標／樣本數 | 候選 vs 對照 | 點估計 | 門檻 | Bonferroni 99.167% CI | 正折數 | 最小 LOFO | 正式通過 |
| --- | --- | --- | ---: | ---: | --- | :---: | ---: | :---: |
| `R5-D1` | D1 · H5 `T3-X-ER` (`n=1,428`) | `LR_RV20` vs `DB0` | −0.005848 | ≥ 0.02 | [−0.053496, +0.023073] | 4/6 | −0.012075 | **False** |
| `R5-D2` | D1 · H5 `T3-X-ER` (`n=1,428`) | `LR_RVN20` vs `LR_RV20` | −0.006724 | ≥ 0.02 | [−0.029401, +0.011352] | 4/6 | −0.012621 | **False** |
| `R5-D3` | D1 · H5 `T3-X-ER` (`n=1,428`) | `LR_MULTI` vs `LR_RV20` | −0.027351 | ≥ 0.02 | [−0.143862, +0.049780] | 3/6 | −0.049302 | **False** |
| `R5-S1` | D2 · H20 `economic_open_semivar` (`n=1,338`) | `SB_RVN20` vs `SB0` | −0.348450 | ≥ 0.01 | [−0.804185, +0.083281] | 2/6 | −0.439975 | **False** |
| `R5-S2` | D2 · H20 `economic_open_semivar` (`n=1,338`) | `SM_RVN20` vs `SB_RVN20` | +0.389384 | ≥ 0.01 | [−0.014458, +0.816150] | 4/6 | +0.280041 | **False** |
| `R5-S3` | D2 · H20 `economic_open_semivar` (`n=1,338`) | `SM_MULTI` vs `SM_RVN20` | +0.029038 | ≥ 0.01 | [−0.005877, +0.078424] | 5/6 | +0.016655 | **False** |

- **主確認家族通過數**：**`0 / 6`**（`any_primary_formal_pass = False`）。
- **對照組隔離觀察（`any_control_formal_pass = True`，不計入 R05 正式通過）**：
  - 純價格對照 `CRE_LONG_6F` `R5-S2`（`+0.506933`、5/6 折正）與四折連續性對照 `LEGACY_CORE_4F` `R5-S2`（`+0.448154`、3/4 折正）形式上通過 `SM_RVN20 vs SB_RVN20`；但如下節診斷所示，該差值主要源自 `SB_RVN20` 持續性基準本身表現大幅劣於擴張均值 `SB0`（`R5-S1 = −0.3485` 至 `−0.5802`），而非 `SM_RVN20` 相對均值取得穩定確認性優勢。

---

## 3. 診斷拆解與關鍵發現

1. **軌道 D1（H5 `T3-X-ER` 契約下行事件）— 排序微升但機率校準與 Brier Skill 為負**：
   - `DB0` 基底發生率基準 Brier Score 為 `0.171027`（`Log-Loss = 0.529960`、`ECE = 0.047092`）。
   - 加入波動特徵後，`ROC-AUC` 由 `0.4932` 小幅提升至 `0.5334`（`LR_RV20`）、`0.5520`（`LR_RVN20`）及 `0.5559`（`LR_MULTI`），`Spearman IC` 達 `+0.0473` 至 `+0.0792`；但受年度發生率劇烈漂移（2019 年 `5.5%` → 2022 年 `39.0%` → 2023 年 `11.1%`）與極端右偏 `RV` 影響，`ECE` 惡化至 `0.0496–0.0681`，導致三個羅吉斯模型 Brier Score（`0.172027–0.176733`）均遜於 `DB0`。
2. **軌道 D2（H20 `economic_open_semivar` 連續半變異數）— 多尺度 NNLS 具方向優勢但未過 Bonferroni 下界**：
   - **原始持續性 `SB_RVN20` 嚴重失效**：因直接沿用前 20 日下側半變異數在平穩／危機轉換期產生極大 QLIKE 懲罰，其平均 QLIKE（`1.0304`）顯著差於單純訓練均值 `SB0`（`0.6820`、`R5-S1 = −0.3485`），儘管三分位風險分離比達 `2.216x`。
   - **多尺度 NNLS `SM_MULTI` 相對 `SM_RVN20`（`R5-S3`）與相對於 `SB0` 補充對照**：
     - `R5-S3`（`SM_MULTI` vs `SM_RVN20`）點估改善 `+0.029038`、`5/6` 折正、min LOFO `+0.016655`，Bonferroni 99.167% CI `[−0.005877, +0.078424]` 微幅跨零。
     - 補充診斷 `DIAG-S-MULTI-VS-MEAN`（`SM_MULTI` vs `SB0`）點估改善 **`+0.069972`**（`5/6` 折正、min LOFO `+0.048324`、`IC = 0.2936` vs `SB0` `0.0637`、三分位風險比 `1.480x` vs `1.276x`），Bonferroni 99.167% CI `[−0.009251, +0.171111]` 亦跨零。
     - 在 `LEGACY_CORE_4F`（2018 起較短訓練窗）上，`SM_MULTI` 受非負約束退化為與 `SM_RVN20` 完全一致（`R5-S3 = 0.0`），顯示 2015–2017 長歷史訓練樣本確實提供多尺度估計所需變異數訊號，但仍不足以突破嚴格保守下界。
3. **結論與銜接 R06**：
   - R05 在嚴格不升級準則下維持 **`0 / 6` 正式通過**，保留 `Model-v0` 不動，證明單靠純價格 `P0/P1` 價量歷史（不含 `volume`）對 5 日尾部事件機率與 20 日下側半變異數僅具弱排序／中度風險分層訊號，尚未達到可獨立部署之確認性門檻。研究路線下一階段為 **R06（增量資訊研究）** 範圍審查。
