# Reproducibility & Publishing Guide (`REPRODUCE.md`)

This guide explains how to reproduce the tests, synthetic pipeline checks, paper figures/PDF, and historical market-data experiments in **ETF Regime Lab**, while respecting third-party market data licensing.

---

## 1. Environment Setup

The repository pins its Python environment via `pyproject.toml`, `.python-version`, and `uv.lock`.

```bash
# Install uv if not already available: https://docs.astral.sh/uv/
uv sync
```

All verification commands below use the pinned virtual environment (`.venv/`) or standard Python 3.12+ with zero hidden IDE dependencies.

---

## 2. Level 1 Reproduction — Offline & Zero External Data

These checks run completely offline using only the tracked code, synthetic fixtures, and aggregated summary outputs (`research/dashboard-data.json`):

```bash
# Full unit & contract test suite
.venv/bin/pytest -q

# Linting & formatting check
.venv/bin/ruff check scripts/ tests/

# End-to-end synthetic replay verification (M1A through E10)
UV_OFFLINE=1 ./scripts/check_e10

# Rebuild all 6 paper SVG figures + manuscript.html and run citation/number audit
python3 -B -m scripts.build_paper_assets --audit
```

Expected paper audit output:
```text
PAPER_AUDIT=PASS cited=31/31 checked_numbers=51
```

---

## 3. Level 2 Reproduction — Re-Rendering `manuscript.pdf`

`paper/zh-TW/manuscript.pdf` is excluded from Git (`.gitignore`) and distributed as a GitHub Release asset (`v1.0-zh-tw`). To regenerate the exact 26-page A4 PDF locally from `paper/zh-TW/manuscript.html` using headless Google Chrome (or Chromium):

```bash
# macOS (Google Chrome)
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --no-pdf-header-footer \
  --print-to-pdf="paper/zh-TW/manuscript.pdf" \
  "file://$(pwd)/paper/zh-TW/manuscript.html"
```

*(On Linux, replace the binary path with `google-chrome` or `chromium`.)*

---

## 4. Level 3 Reproduction — Historical Market Data (`R04–R08-OOS`)

Because third-party exchange and vendor terms prohibit redistributing raw market feeds, raw downloads are **not** included in this public repository.

### Public Data Sources Used in the Study
All historical series used in `CRE_DEVELOPMENT_ONLY` (`2015–2024`) and frozen `R08-OOS` (`2025–2026`) originate from public market sources documented in [`config/r04a/doc-sources.json`](config/r04a/doc-sources.json), [`config/r04a/dataset-admission-matrix.csv`](config/r04a/dataset-admission-matrix.csv), and Section 3 of [`paper/zh-TW/manuscript.md`](paper/zh-TW/manuscript.md):

1. **Taiwan 0050 ETF & TAIEX daily OHLCV / corporate actions**: TWSE (`STOCK_DAY`, `FMTQIK`, ex-dividend / split announcements; including the June 2025 `1-for-4` split of `0050`) and public mirrors (e.g., FinMind / Yahoo Finance for cross-validation only).
2. **Institutional spot flows (`BFI82U`)**: TWSE Three Major Institutional Investors daily trading value (`2015–2026`).
3. **Taiwan index futures & options (`TX` / `TXO`)**: TAIFEX daily settlement & options chain statistics (`13:45` close snapshot for ATM implied variance extraction).
4. **Macro / benchmark series**: Public central bank / FRED / TWSE reference rates used for cash yield comparisons (`0%` conservative baseline vs static cash benchmark).

### Recommended Personal Private-Data Workflow (For the Author / Replicators)
The frozen empirical round scripts (`scripts/r04_*.py` through `scripts/r08_oos_eval.py`) resolve historical datasets from a sibling **`../owner/`** directory relative to the repository root:

```text
<parent-dir>/
├── etf-regime-lab/                     # This public repository
└── owner/                              # Private dataset repo (cloned as `owner/`)
    ├── data/0050-m3b-v1/
    ├── benchmark/r03a-v1.0/
    ├── benchmark/r04-stage-a-v1.0/
    └── research-archives/
        ├── r06b-v1.0/
        └── r08-oos-2025-2026/
```

If you maintain a **private** GitHub repository (e.g., `etf-regime-lab-data-private`) for personal backup and cross-machine reproduction:
1. Store **only** the clean frozen snapshots above plus their `SHA256SUMS` manifests — **never** include `.output/` scratch runs (`e09-check.*`, `e10-check.*`), credentials, or the locked `E09` holdout unless intentionally isolated.
2. Keep individual files under GitHub's 100 MB hard limit (use **Git LFS** for any `.csv`/`.parquet`/`.tar` file > 50 MB).
3. On any machine, clone the public repo and clone the private data repo alongside it as `owner/`, verify `shasum -a 256 -c SHA256SUMS`, and run the frozen scripts with zero path edits.

---

## 5. Owner Checklist — Publishing to GitHub & Minting a Citability Release

Once you have reviewed the uncommitted working tree:

```bash
# 1. Review status and diff
git status

# 2. Commit on research/r04-temporal-amendment (or merge into main per your repo workflow)
git add .gitignore LICENSE LICENSE-CC-BY-4.0 CITATION.cff README.md REPRODUCE.md \
        STATUS.md decisions/ADR-046.md docs/ paper/zh-TW/ research/dashboard-data.json \
        research/dashboard.html scripts/build_paper_assets.py tests/test_paper_assets.py
git commit -m "Publish working paper zh-TW draft and public replication package"

# 3. Push to your new GitHub repo as `main`
#    Option A: push this branch directly as remote `main` (keeps local `main` at 31b525a untouched)
git remote add origin https://github.com/<your-username>/etf-regime-lab.git
git push -u origin research/r04-temporal-amendment:main
#    Option B: or merge into your local `main` first, then `git push -u origin main`

# 4. Create an annotated release tag for academic citation
git tag -a v1.0-zh-tw -m "Working paper first draft (zh-TW) and replication package"
git push origin v1.0-zh-tw
```

Then on GitHub:
1. Open **Releases → Draft a new release**, select tag `v1.0-zh-tw`, and attach your local **`paper/zh-TW/manuscript.pdf`** (26 pages) as a release asset.
2. Update the commented `repository-code` and `url` fields in [`CITATION.cff`](CITATION.cff) once the GitHub URL is live.
3. *(Optional, recommended for permanent academic citation)* Enable **Zenodo → GitHub integration** before creating the Release so Zenodo automatically mints a permanent **DOI** for `v1.0-zh-tw`.
