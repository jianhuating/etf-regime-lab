# ETF Regime Lab — Taiwan 0050 Replication Package & Working Paper

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25114439.svg)](https://doi.org/10.5281/zenodo.25114439)

> **單一指數 ETF 之方向預測、波動持續性與波動率管理投資組合：台灣 0050 十年事前登錄實證與 2025–2026 凍結樣本外檢驗**  
> *Directional Predictability, Volatility Persistence, and Volatility-Managed Portfolios in a Single Index ETF: A Pre-Registered Empirical Study of Taiwan 0050 (2015–2024) and Frozen Out-of-Sample Evaluation (2025–2026)*
>
> **Author / 作者**：丁建華（Jian-Hua Ting） · Independent Quantitative Research  
> **Status / 狀態**：Single-`0050` research cycle formally closed ([ADR-045](decisions/ADR-045.md)); Traditional Chinese working paper first draft completed ([ADR-046](decisions/ADR-046.md)).

---

## Overview / 研究總覽

This repository is the official **supporting and replication package** for the working paper above. It documents an end-to-end, pre-registered empirical investigation of whether publicly observable price-volume, cross-market, institutional flow (`BFI82U`), and derivatives (`TX`/`TXO`) signals can generate repeatable, cost-adjusted outperformance in Taiwan's flagship equity ETF (`0050`).

To guard against look-ahead bias, data snooping, and backtest overfitting, the study introduces a **Two-Tier Temporal Evidence Architecture** separating **Causal Research Eligibility (`CRE_DEVELOPMENT_ONLY`)**—enforced by seven mechanically verifiable contract rules and an intraday-to-after-hours decision clock (`DC1`, 18:00 Taipei)—from an unconsumed **Strict Point-in-Time (`Strict PIT`)** holdout (`E09`, kept locked and untouched).

本儲存庫為上述工作論文之官方**研究支撐與可重現程式碼包**，完整收錄 `M0–E10` 系統基礎建設、`R03A–R08-OOS` 六輪事前登錄實證研究（`2015–2024` 開發期與 `2025–2026` 凍結樣本外檢驗）、全部架構決策紀錄（`ADR-000` 至 `ADR-046`）、離線合成驗證套件與正體中文論文初稿原始碼。

---

## Key Empirical Findings / 核心實證發現

| Research Dimension / 研究維度 | Development (`2015–2024`, `2,364` days) | Frozen OOS (`2025–2026`, `466` days) | Verdict / 結論 |
|---|---|---|---|
| **Pre-registered confirmatory tests** (`R04B`, `R05`, `R06`, `R07A`, `R06-B`, `R07B`) | **`0 / 29`** passed Bonferroni + Ledoit–Wolf gates | One-shot frozen check (`R08-OOS`) | **Rejected** (hard stop triggered) |
| **Directional regime timing** (`BULL / FLAT / BEAR` & return models) | Predicted `BEAR = 0 / 1,332` (`329` actual `BEAR`) | Predicted `BEAR = 0 / 445` (`109` actual `BEAR`) | **No directional alpha** |
| **5-day technical rule baseline** (`Model-v0`, Taiwan friction ledger) | `−4.47%` net (`3,135,117 TWD` friction, `ΔSharpe = −1.1447`) | `−15.27%` net | **Severe friction drag** |
| **20-day volatility persistence** (`VMX`, `QLIKE_HAR_CC`, `VMX+IV_SQ`) | `6 / 6` folds beat `VB0`; `TXO` ATM IV lifts within-fold IC to `+0.1665` (`2.53×` risk ratio) | `QLIKE_HAR_CC` `+1.0744` QLIKE gain, `+0.456` pooled IC, `2.42×` risk ratio (2026 RV `36.1%`) | **Strongly validated** (non-trading risk radar) |
| **Unleveraged vol-managed sizing** (`5M TWD` × `1,000`-share board lot) | `0 / 4` passed (`ΔSharpe = −0.0281..+0.0196`, `p_lw = 0.591..0.936`; `0 / 45` plateau `>= +0.05`) | `VT_VMX` `ΔSharpe = +0.0389` (`p_lw = 0.883`); 2025 V-whipsaw `−0.3102` | **Does not beat static exposure-matched cash** |
| **Locked `E09` Strict PIT Holdout** | Untouched (`0` consumed) | Untouched (`0` consumed) | **Preserved for future multi-ETF agenda** |

---

## Working Paper / 論文文件

- **PDF (Compiled 26-page A4)**: Download `manuscript.pdf` from the **GitHub Releases** page (e.g. tag `v1.0-zh-tw`) to keep Git history lightweight.
- **Markdown Source**: [`paper/zh-TW/manuscript.md`](paper/zh-TW/manuscript.md)
- **Self-Contained HTML**: [`paper/zh-TW/manuscript.html`](paper/zh-TW/manuscript.html)
- **Bibliography**: [`paper/zh-TW/references.bib`](paper/zh-TW/references.bib)
- **Publication Figures (SVG)**: [`paper/zh-TW/figures/`](paper/zh-TW/figures/)
- **Interactive Research Dashboard**: [`research/dashboard.html`](research/dashboard.html) (backed by [`research/dashboard-data.json`](research/dashboard-data.json))

---

## Quick Verification (Zero External Data Required) / 零外部資料快速驗證

Anyone can clone this repository and immediately verify the engineering test suite, synthetic end-to-end replay (`M1A–E10`), and paper figure/number integrity without downloading third-party market data:

```bash
# 1. Install pinned Python environment via uv
uv sync

# 2. Run unit & integration tests
.venv/bin/pytest -q

# 3. Run offline synthetic pipeline verification (M1A–E10)
UV_OFFLINE=1 ./scripts/check_e10

# 4. Rebuild paper figures/HTML and run automated citation & number audit
python3 -B -m scripts.build_paper_assets --audit
```

For full reproduction instructions—including how to acquire public third-party market data locally and how to re-render `manuscript.pdf`—see **[`REPRODUCE.md`](REPRODUCE.md)**.

---

## Repository Map / 儲存庫結構

| Path | Description |
|---|---|
| `paper/zh-TW/` | Traditional Chinese working paper source (`manuscript.md`), compiled HTML, BibTeX (`references.bib`), and 6 SVG figures |
| `scripts/` | Simulation engine (`m1a`–`e10`), pre-registered empirical round scripts (`r04`–`r08_oos`), and paper build/audit pipeline (`build_paper_assets.py`) |
| `tests/` | Unit, contract, ledger, temporal-boundary, and paper-audit test suites |
| `config/` | Frozen synthetic configs (`m1a`–`e09`) and temporal admission/evidence matrices (`config/r04a/`) |
| `decisions/` | Complete Architectural Decision Records (`ADR-000.md` through `ADR-046.md`) recording every owner gate and pre-registered protocol |
| `docs/contracts/` | Methodological contracts & corporate-action audits (`Prediction Contract v2.0`, 2025 `1-for-4` split audit, `T2X` 1,699-label dividend audit, paired-evidence & `E09` reservation contracts) |
| `docs/prior-research/` | Pre-R04 research lineage (`M0.5–E10` handoff, `S01–S05` evidence summary, `R01–R10` roadmap, and `R02`/`R03`/`R03A` official TWSE coverage audits) |
| `research/` | Study notes, hypothesis backlog, round design proposals/handoffs, and aggregated dashboard dataset (`dashboard-data.json`, `dashboard.html`) |
| `specs/` | Product, architecture, research protocol, roadmap, and dashboard specifications |
| `schemas/` | JSON schemas for artifacts, smoke tests, and submissions |
| `STATUS.md` | Authoritative chronological research log and closure state |
| `AGENTS.md`, `START_HERE.md`, `R03A-*`, `R04-*` | Preserved research governance and dual-agent audit trail documents |

---

## Data Policy & Non-Redistribution Notice / 資料授權與不轉發聲明

- **No raw third-party market data are redistributed in this repository.** Raw downloads from TWSE, TAIFEX, MOPS, Yahoo Finance, or FinMind remain subject to their respective providers' terms of service and are excluded via `.gitignore` (`data/`, `.output/`, `runs/*/raw/`).
- This repository ships **only**: (1) reproducible code and tests, (2) explicitly labeled **synthetic fixtures** for engineering verification, (3) **aggregated/derived summary statistics** (`research/dashboard-data.json` and paper tables/figures), and (4) instructions in [`REPRODUCE.md`](REPRODUCE.md) for independently fetching public data.
- **Research only**: This repository is for academic and empirical research only. It does not constitute investment advice, and contains no live trading integrations, broker credentials, or order-routing functionality.

---

## AI Assistance Disclosure / 生成式 AI 輔助聲明

In accordance with COPE guidelines and empirical finance journal standards, generative AI and agentic tools (**ChatGPT**, **ChatGPT Work**, **Gemini**, and **Antigravity**) were used during literature organization, software engineering, independent verification checks, and manuscript editing. All research design, pre-registered gate approvals, verification decisions, and academic accountability rest solely with the human author, **Jian-Hua Ting (丁建華)**. See the full disclosure statement at the end of Section 8 in [`paper/zh-TW/manuscript.md`](paper/zh-TW/manuscript.md).

---

## Citation / 引用方式

GitHub renders structured citation metadata automatically from [`CITATION.cff`](CITATION.cff) via the **"Cite this repository"** button. BibTeX:

```bibtex
@unpublished{Ting2026_0050Regime,
  author = {Ting, Jian-Hua},
  title  = {Directional Predictability, Volatility Persistence, and Volatility-Managed Portfolios in a Single Index ETF: A Pre-Registered Empirical Study of Taiwan 0050 (2015--2024) and Frozen Out-of-Sample Evaluation (2025--2026)},
  year   = {2026},
  month  = dec,
  doi    = {10.5281/zenodo.25114439},
  url    = {https://doi.org/10.5281/zenodo.25114439},
  note   = {Working paper (Traditional Chinese first draft) and replication package, ETF Regime Lab}
}
```

---

## License / 授權條款

Dual-licensed:
- **Code, scripts, tests, schemas, and configs**: [MIT License](LICENSE)
- **Working paper, figures, ADRs, and research documentation**: [CC BY 4.0](LICENSE-CC-BY-4.0)
