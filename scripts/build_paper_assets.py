"""Deterministic academic paper SVG, print-ready HTML, and audit builder.

Generates six publication-grade vector SVG figures directly from frozen
empirical outputs (`.output/*-freeze/*-artifacts/`), compiles
`paper/zh-TW/manuscript.md` into a self-contained print-ready academic HTML
document (`paper/zh-TW/manuscript.html`) with inline SVGs and clean HTML math,
and runs an automated numerical, citation, and structural audit.

Uses Python 3.12 standard library only (zero network or third-party imports).
"""

from __future__ import annotations

import argparse
import ast
import csv
import gzip
import hashlib
import html
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAPER_DIR = ROOT / "paper" / "zh-TW"
FIGURES_DIR = PAPER_DIR / "figures"
MANUSCRIPT_MD = PAPER_DIR / "manuscript.md"
REFERENCES_BIB = PAPER_DIR / "references.bib"
MANUSCRIPT_HTML = PAPER_DIR / "manuscript.html"
OUTPUT_DIR = ROOT / ".output"

FONT_STACK = "'PingFang TC', 'Noto Sans TC', 'Microsoft JhengHei', 'Helvetica Neue', Arial, sans-serif"
SERIF_STACK = (
    "'Songti TC', 'Noto Serif TC', 'PMingLiU', 'Times New Roman', Georgia, serif"
)

PALETTE = {
    "navy": "#1B365D",
    "blue": "#2B6CB0",
    "teal": "#0D9488",
    "amber": "#D97706",
    "crimson": "#C53030",
    "purple": "#6B46C1",
    "slate": "#475569",
    "muted": "#64748B",
    "grid": "#E2E8F0",
    "bg": "#FFFFFF",
    "panel": "#F8FAFC",
    "text": "#0F172A",
    "border": "#CBD5E1",
}


def _open_table(path: Path) -> list[dict[str, str]]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def _fmt_date_short(d: str) -> str:
    return d[:7]


def _svg_header(width: int, height: int, title: str, subtitle: str) -> list[str]:
    return [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-label="{_esc(title)}">'
        ),
        "<defs>",
        "<style>",
        f"  .t-title {{ font: 700 16px {FONT_STACK}; fill: {PALETTE['text']}; }}",
        f"  .t-sub {{ font: 400 11.5px {FONT_STACK}; fill: {PALETTE['slate']}; }}",
        f"  .t-panel {{ font: 700 12.5px {FONT_STACK}; fill: {PALETTE['navy']}; }}",
        f"  .t-axis {{ font: 400 10.5px {FONT_STACK}; fill: {PALETTE['slate']}; }}",
        f"  .t-label {{ font: 500 10px {FONT_STACK}; fill: {PALETTE['text']}; }}",
        f"  .t-small {{ font: 400 9.5px {FONT_STACK}; fill: {PALETTE['muted']}; }}",
        f"  .t-bold {{ font: 700 10.5px {FONT_STACK}; fill: {PALETTE['text']}; }}",
        f"  .t-foot {{ font: 400 9.5px {FONT_STACK}; fill: {PALETTE['muted']}; }}",
        "</style>",
        "</defs>",
        f'<rect width="{width}" height="{height}" fill="{PALETTE["bg"]}"/>',
        f'<text x="28" y="30" class="t-title">{_esc(title)}</text>',
        f'<text x="28" y="49" class="t-sub">{_esc(subtitle)}</text>',
    ]


def _svg_footer(lines: list[str], width: int, height: int, note: str) -> str:
    lines.append(
        f'<line x1="28" y1="{height - 32}" x2="{width - 28}" y2="{height - 32}" '
        f'stroke="{PALETTE["grid"]}" stroke-width="1"/>'
    )
    lines.append(f'<text x="28" y="{height - 14}" class="t-foot">{_esc(note)}</text>')
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def _nice_ticks(vmin: float, vmax: float, count: int = 5) -> list[float]:
    if vmax <= vmin:
        return [vmin]
    raw_step = (vmax - vmin) / max(1, count - 1)
    mag = 10 ** math.floor(math.log10(raw_step))
    norm = raw_step / mag
    if norm <= 1.2:
        step = 1.0 * mag
    elif norm <= 2.5:
        step = 2.0 * mag
    elif norm <= 5.5:
        step = 5.0 * mag
    else:
        step = 10.0 * mag
    start = math.floor(vmin / step) * step
    ticks = []
    cur = start
    while cur <= vmax + step * 0.51:
        if cur >= vmin - step * 0.15 and cur <= vmax + step * 0.15:
            ticks.append(round(cur, 10))
        cur += step
    return ticks


# ---------------------------------------------------------------------------
# Figure 1: Two-tier evidence architecture + 6-round funnel + R08-OOS + E09
# ---------------------------------------------------------------------------
def build_fig1_architecture() -> str:
    w, h = 960, 540
    lines = _svg_header(
        w,
        h,
        "圖 1｜雙層時間點證據架構、事前登錄六輪檢定與凍結樣本外治理流程",
        "Tier 1 CRE（開發研究）與 Tier 2 Strict PIT（嚴格認證）隔離；R04–R07B 累計 0/29 與 R08-OOS（2025–2026）",
    )

    def box(
        x: float,
        y: float,
        bw: float,
        bh: float,
        title: str,
        body: list[str],
        fill: str,
        stroke: str,
        title_color: str = PALETTE["navy"],
    ) -> None:
        lines.append(
            f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="6" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
        )
        lines.append(
            f'<text x="{x + 12}" y="{y + 20}" class="t-panel" style="fill:{title_color};font-size:11.5px;">{_esc(title)}</text>'
        )
        for idx, b in enumerate(body):
            lines.append(
                f'<text x="{x + 12}" y="{y + 38 + idx * 15}" class="t-small" style="fill:{PALETTE["text"]};">{_esc(b)}</text>'
            )

    def arrow(
        x1: float, y1: float, x2: float, y2: float, color: str = PALETTE["slate"]
    ) -> None:
        lines.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="1.6"/>'
        )
        # simple arrowhead pointing along segment
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy) or 1.0
        ux, uy = dx / ln, dy / ln
        px, py = -uy, ux
        ax1, ay1 = x2 - 7 * ux + 4 * px, y2 - 7 * uy + 4 * py
        ax2, ay2 = x2 - 7 * ux - 4 * px, y2 - 7 * uy - 4 * py
        lines.append(
            f'<polygon points="{x2:.1f},{y2:.1f} {ax1:.1f},{ay1:.1f} {ax2:.1f},{ay2:.1f}" fill="{color}"/>'
        )

    # Row 1: Two-tier evidence contract & decision clock
    box(
        28,
        72,
        285,
        118,
        "R04 Stage A 原始盤點（Strict PIT Q1–Q6）",
        [
            "• 免費歷史檔案缺 Q3 逐日上架時間與 Q4 更正帳本",
            "• 新增 Strict PIT 觀察數 = 0",
            "• 18 件 MOPS T3 股息公告具窄用途 PITA",
            "• 原 dataset-admission-matrix.csv 凍結不變",
        ],
        "#F1F5F9",
        PALETTE["slate"],
    )
    box(
        345,
        72,
        320,
        118,
        "Tier 1：CRE 雙層契約（ADR-032）",
        [
            "• 機械驗收 CRE-1..CRE-7（零未還原跳空、零未知日）",
            "• 主集合 0050-cre-long-2015-2024（2,364 日）",
            "• 決策時鐘 DC1（台北 18:00）→ 次日 09:00 開盤代理",
            "• 強制標註 CRE_DEVELOPMENT_ONLY（嚴禁自動升級）",
        ],
        "#EFF6FF",
        PALETTE["blue"],
        PALETTE["blue"],
    )
    box(
        697,
        72,
        235,
        118,
        "Tier 2：Strict PIT 與 E09 護欄",
        [
            "• 需 Q1–Q6 全過始得開啟",
            "• 正式 E09 Holdout：",
            "  LOCKED · UNTOUCHED",
            "• 既有基準 Model-v0（m4b）不升級",
        ],
        "#FEF2F2",
        PALETTE["crimson"],
        PALETTE["crimson"],
    )
    arrow(313, 131, 345, 131, PALETTE["blue"])
    arrow(665, 131, 697, 131, PALETTE["crimson"])

    # Row 2: Six pre-registered development rounds (2015-2024, CRE_LONG_6F)
    lines.append(
        f'<rect x="28" y="212" width="904" height="148" rx="8" fill="#F8FAFC" stroke="{PALETTE["border"]}" stroke-width="1.2"/>'
    )
    lines.append(
        '<text x="42" y="233" class="t-panel">開發期六輪事前登錄確認檢定（CRE_LONG_6F · 2015–2024 · Bonferroni 多重校正 · 累計 0 / 29 通過）</text>'
    )
    rounds = [
        (
            "R04 Stage B",
            "0 / 7",
            ["H20 報酬 OLS 負", "VMX 點估 +0.0237", "Bonf 跨零未過"],
            "#FFFFFF",
            PALETTE["blue"],
        ),
        (
            "R05 下行目標",
            "0 / 6",
            ["D1 H5 Brier 負", "D2 半變異數 +0.029", "Bonf 跨零未過"],
            "#FFFFFF",
            PALETTE["blue"],
        ),
        (
            "R06 Core",
            "0 / 4",
            ["本地 TAIEX 跨斷面", "除息窗假象揭露", "非除息日 −0.012"],
            "#FFFFFF",
            PALETTE["blue"],
        ),
        (
            "R07A 內生重設",
            "0 / 4",
            ["QLIKE-GLM / RS", "Softmax BEAR=0", "波動持續性 6/6 正"],
            "#FFFFFF",
            PALETTE["teal"],
        ),
        (
            "R06-B 外部因子",
            "0 / 4",
            ["BFI82U & TX/TXO", "BEAR=0 · 10/10 負", "觸發方向硬停損"],
            "#FFF5F5",
            PALETTE["crimson"],
        ),
        (
            "R07B 波動管理",
            "0 / 4",
            ["5M 整張實戰帳本", "2020勝 / 2022敗", "觸發經濟硬停損"],
            "#FFF5F5",
            PALETTE["crimson"],
        ),
    ]
    rw = 138
    gap = 10
    rx0 = 40
    for i, (rtitle, tally, rlines, rfill, rstroke) in enumerate(rounds):
        rx = rx0 + i * (rw + gap)
        ry = 246
        lines.append(
            f'<rect x="{rx}" y="{ry}" width="{rw}" height="100" rx="5" fill="{rfill}" stroke="{rstroke}" stroke-width="1.3"/>'
        )
        lines.append(
            f'<text x="{rx + 8}" y="{ry + 18}" class="t-bold" style="fill:{rstroke};">{_esc(rtitle)}</text>'
        )
        lines.append(
            f'<rect x="{rx + rw - 44}" y="{ry + 6}" width="36" height="16" rx="3" fill="{rstroke}"/>'
        )
        lines.append(
            f'<text x="{rx + rw - 26}" y="{ry + 17.5}" text-anchor="middle" class="t-small" style="fill:#FFFFFF;font-weight:700;">{_esc(tally)}</text>'
        )
        for j, rl in enumerate(rlines):
            lines.append(
                f'<text x="{rx + 8}" y="{ry + 40 + j * 16}" class="t-small" style="fill:{PALETTE["text"]};">{_esc(rl)}</text>'
            )
        if i < len(rounds) - 1:
            arrow(rx + rw, ry + 50, rx + rw + gap, ry + 50, PALETTE["muted"])

    # Row 3: R08-OOS and Final Disposition (ADR-045)
    box(
        28,
        382,
        442,
        112,
        "R08-OOS · 2024 年底凍結模型之 2025–2026 真實樣本外檢驗（466 日）",
        [
            "• 含 2025-06-18「1 拆 4」分割、4/4 除息對帳；標記為已消耗 OOS 診斷",
            "• Track V 強成立：2026 波動 36.1%，HAR/OHLC QLIKE +0.94..+1.07（IC +0.456）",
            "• Track R 與 Model-v0 續敗：BEAR = 0/445；Model-v0 兩年虧 −15.27%",
            "• 波動擇時：2026 +0.237 但 2025 V轉 −0.310 → 兩年合併 +0.039 (p=0.883)",
        ],
        "#F0FDFA",
        PALETTE["teal"],
        PALETTE["teal"],
    )
    box(
        494,
        382,
        438,
        112,
        "ADR-045 正式結案處置與未來議程（2026-12-11）",
        [
            "• 正式結束單一 0050 主動方向預測與波動目標擇時開發週期",
            "• 保留 QLIKE_HAR_OHLC_EXP / VMX 作為「非交易性危機風險監控雷達」",
            "• 維持 Model-v0 不升級、正式 E09 Holdout 鎖定空白零消耗",
            "• 未來若另起新案：依 FR-01 多檔 ETF 橫斷面面板突破單標的檢定力限制",
        ],
        "#F8FAFC",
        PALETTE["navy"],
        PALETTE["navy"],
    )
    arrow(480, 360, 260, 382, PALETTE["teal"])
    arrow(470, 438, 494, 438, PALETTE["navy"])

    return _svg_footer(
        lines,
        w,
        h,
        "資料來源：ADR-032 至 ADR-045、R04–R07B 凍結確認輸出與 R08-OOS 樣本外產物（evidence_tier = CRE_DEVELOPMENT_ONLY）。",
    )


# ---------------------------------------------------------------------------
# Figure 2: Forest plot of all 29 pre-registered primary confirmatory tests
# ---------------------------------------------------------------------------
def _load_all_29_confirmatory() -> tuple[list[dict], list[dict], list[dict]]:
    ret_dir = []
    vol_var = []
    econ = []

    def add_rows(
        path: Path, bonf_low_col: str, bonf_high_col: str, round_lbl: str
    ) -> None:
        for r in _open_table(path):
            if (
                r.get("plan_id") == "CRE_LONG_6F"
                and r.get("comparison_role") == "PRIMARY_CONFIRMATORY"
                and r.get("domain") == "economic"
            ):
                item = {
                    "id": f"{r['comparison_id']}",
                    "round": round_lbl,
                    "label": f"{r['comparison_id']} ({r['candidate_model']} vs {r['control_model']})",
                    "pt": float(r["point_estimate"]),
                    "lo": float(r[bonf_low_col]),
                    "hi": float(r[bonf_high_col]),
                    "thr": float(r["threshold"]),
                    "folds": f"{r['positive_folds']}/{r['total_folds']}",
                }
                if item["id"].startswith(("P-R", "R5-D", "R6-R", "R7-R", "R6B-R")):
                    ret_dir.append(item)
                else:
                    vol_var.append(item)

    add_rows(
        OUTPUT_DIR
        / "r04-stage-b-freeze/stage-b-artifacts/stage-b-primary-comparisons.csv",
        "bonf99286_low",
        "bonf99286_high",
        "R04",
    )
    add_rows(
        OUTPUT_DIR / "r05-freeze/r05-artifacts/r05-primary-comparisons.csv",
        "bonf99167_low",
        "bonf99167_high",
        "R05",
    )
    add_rows(
        OUTPUT_DIR / "r06-freeze/r06-artifacts/r06-primary-comparisons.csv",
        "bonf9875_low",
        "bonf9875_high",
        "R06",
    )
    add_rows(
        OUTPUT_DIR / "r07-freeze/r07-artifacts/r07-primary-comparisons.csv",
        "bonf9875_low",
        "bonf9875_high",
        "R07A",
    )
    add_rows(
        OUTPUT_DIR / "r06b-freeze/r06b-artifacts/r06b-primary-comparisons.csv",
        "bonf9875_low",
        "bonf9875_high",
        "R06-B",
    )

    for r in _open_table(
        OUTPUT_DIR / "r07b-freeze/r07b-artifacts/r07b-primary-comparisons.csv"
    ):
        econ.append(
            {
                "id": r["comparison_id"],
                "round": "R07B",
                "label": f"{r['comparison_id']} ({r['candidate_strategy']} vs B1)",
                "pt": float(r["delta_sharpe_base"]),
                "lo": float(r["bonf9875_low_b60"]),
                "hi": float(r["bonf9875_high_b60"]),
                "thr": 0.05,
                "folds": f"{r['active_positive_years']}/{r['n_active_years']}yr · p={float(r['lw_p_value_b60']):.3f}",
            }
        )
    return ret_dir, vol_var, econ


def build_fig2_forest() -> str:
    ret_dir, vol_var, econ = _load_all_29_confirmatory()
    w, h = 960, 845
    lines = _svg_header(
        w,
        h,
        "圖 2｜R04–R07B 全部 29 項事前登錄主確認比較之點估計與 Bonferroni 信賴區間（0 / 29 通過）",
        "主評估集 CRE_LONG_6F（經濟域）；實線橫條為多重校正雙側區間，垂直虛線為零線與事前登錄最低通過門檻",
    )

    def draw_panel(
        title: str,
        items: list[dict],
        y_top: float,
        row_h: float,
        xmin: float,
        xmax: float,
        thr: float,
        ticks: list[float],
    ) -> float:
        x_left = 315.0
        x_right = 760.0
        pw = x_right - x_left
        ph = len(items) * row_h + 40
        lines.append(
            f'<text x="28" y="{y_top + 14}" class="t-panel">{_esc(title)}</text>'
        )
        y0 = y_top + 33
        lines.append(
            f'<rect x="{x_left}" y="{y0}" width="{pw}" height="{len(items) * row_h}" '
            f'fill="{PALETTE["panel"]}" stroke="{PALETTE["border"]}" stroke-width="1"/>'
        )

        def sx(val: float) -> float:
            c = max(xmin, min(xmax, val))
            return x_left + (c - xmin) / (xmax - xmin) * pw

        for tk in ticks:
            tx = sx(tk)
            lines.append(
                f'<line x1="{tx:.1f}" y1="{y0}" x2="{tx:.1f}" y2="{y0 + len(items) * row_h}" '
                f'stroke="{PALETTE["grid"]}" stroke-width="1"/>'
            )
            lines.append(
                f'<text x="{tx:.1f}" y="{y0 + len(items) * row_h + 13}" text-anchor="middle" class="t-small">{tk:+.2f}</text>'
            )

        zx = sx(0.0)
        lines.append(
            f'<line x1="{zx:.1f}" y1="{y0}" x2="{zx:.1f}" y2="{y0 + len(items) * row_h}" '
            f'stroke="{PALETTE["slate"]}" stroke-width="1.2" stroke-dasharray="3,3"/>'
        )
        thx = sx(thr)
        lines.append(
            f'<line x1="{thx:.1f}" y1="{y0}" x2="{thx:.1f}" y2="{y0 + len(items) * row_h}" '
            f'stroke="{PALETTE["teal"]}" stroke-width="1.4" stroke-dasharray="5,3"/>'
        )
        lines.append(
            f'<text x="{thx + 3:.1f}" y="{y0 - 4}" class="t-small" style="fill:{PALETTE["teal"]};font-weight:700;">門檻 {thr:+.2f}</text>'
        )

        for idx, it in enumerate(items):
            cy = y0 + (idx + 0.5) * row_h
            if idx % 2 == 1:
                lines.append(
                    f'<rect x="{x_left}" y="{y0 + idx * row_h}" width="{pw}" height="{row_h}" fill="#FFFFFF" opacity="0.55"/>'
                )
            lines.append(
                f'<text x="34" y="{cy + 3.5}" class="t-label">{_esc(it["label"])}</text>'
            )
            lo_x = sx(it["lo"])
            hi_x = sx(it["hi"])
            pt_x = sx(it["pt"])
            col = (
                PALETTE["crimson"]
                if it["hi"] < 0
                else (PALETTE["blue"] if it["pt"] >= 0 else PALETTE["amber"])
            )
            lines.append(
                f'<line x1="{lo_x:.1f}" y1="{cy:.1f}" x2="{hi_x:.1f}" y2="{cy:.1f}" stroke="{col}" stroke-width="2"/>'
            )
            if it["lo"] < xmin:
                lines.append(
                    f'<polygon points="{x_left},{cy:.1f} {x_left + 6},{cy - 3.5:.1f} {x_left + 6},{cy + 3.5:.1f}" fill="{col}"/>'
                )
            if it["hi"] > xmax:
                lines.append(
                    f'<polygon points="{x_right},{cy:.1f} {x_right - 6},{cy - 3.5:.1f} {x_right - 6},{cy + 3.5:.1f}" fill="{col}"/>'
                )
            if xmin <= it["pt"] <= xmax:
                lines.append(
                    f'<circle cx="{pt_x:.1f}" cy="{cy:.1f}" r="3.6" fill="{col}" stroke="#FFFFFF" stroke-width="0.8"/>'
                )
            stat_txt = (
                f"{it['pt']:+.4f} [{it['lo']:+.3f}, {it['hi']:+.3f}] ({it['folds']})"
            )
            lines.append(
                f'<text x="{x_right + 8}" y="{cy + 3.5}" class="t-small" style="fill:{PALETTE["text"]};">{_esc(stat_txt)}</text>'
            )
        return y_top + ph + 16

    y_next = draw_panel(
        "Panel A｜報酬 MSE Skill 與多類方向 Brier Skill（13 項 · 門檻 ≥ +0.02）",
        ret_dir,
        70,
        18.5,
        -0.16,
        0.08,
        0.02,
        [-0.15, -0.10, -0.05, 0.00, 0.05],
    )
    y_next = draw_panel(
        "Panel B｜變異數與下側半變異數 QLIKE 改善（12 項 · 門檻 ≥ +0.01；R5-S1/S2 越界以箭頭截斷標示）",
        vol_var,
        y_next,
        18.5,
        -0.20,
        0.40,
        0.01,
        [-0.20, -0.10, 0.00, 0.10, 0.20, 0.30, 0.40],
    )
    draw_panel(
        "Panel C｜波動目標經濟組合 ΔSharpe（4 項 · TW_BOARDLOT_5M base 1× · 門檻 ≥ +0.05）",
        econ,
        y_next,
        22.0,
        -0.25,
        0.25,
        0.05,
        [-0.20, -0.10, 0.00, 0.10, 0.20],
    )

    return _svg_footer(
        lines,
        w,
        h,
        "資料來源：.output/r04-stage-b-freeze 至 r07b-freeze 之 primary-comparisons.csv。所有 29 項比較均未能使 Bonferroni 下界高於 0。",
    )


# ---------------------------------------------------------------------------
# Figure 3: 2019-2024 Volatility Forecast vs Realized + R06-B Fold Breakdown
# ---------------------------------------------------------------------------
def build_fig3_volatility() -> str:
    preds = _open_table(
        OUTPUT_DIR / "r06b-freeze/r06b-artifacts/r06b-track-v-predictions.csv.gz"
    )
    folds = _open_table(
        OUTPUT_DIR / "r06b-freeze/r06b-artifacts/r06b-fold-breakdown.csv"
    )
    diags = _open_table(
        OUTPUT_DIR / "r06b-freeze/r06b-artifacts/r06b-decision-diagnostics.csv"
    )

    by_model: dict[str, list[tuple[str, float, float]]] = {
        "VMX": [],
        "QLIKE_HAR_CC+IV": [],
    }
    for r in preds:
        if (
            r["plan_id"] == "CRE_LONG_6F"
            and r["domain"] == "economic"
            and r["model_id"] in by_model
        ):
            by_model[r["model_id"]].append(
                (r["anchor_date"], float(r["actual"]), float(r["prediction"]))
            )
    dates = [x[0] for x in by_model["VMX"]]
    real_vol = [math.sqrt(252.0 * x[1]) * 100.0 for x in by_model["VMX"]]
    vmx_vol = [math.sqrt(252.0 * x[2]) * 100.0 for x in by_model["VMX"]]
    iv_vol = [math.sqrt(252.0 * x[2]) * 100.0 for x in by_model["QLIKE_HAR_CC+IV"]]

    r6bv1_folds = [
        float(r["fold_estimate"])
        for r in folds
        if r["plan_id"] == "CRE_LONG_6F"
        and r["domain"] == "economic"
        and r["comparison_id"] == "R6B-V1"
    ]
    vmx_fold_ics: list[float] = []
    iv_fold_ics: list[float] = []
    for r in diags:
        if r["plan_id"] == "CRE_LONG_6F" and r["domain"] == "economic":
            if r["model_id"] == "VMX":
                vmx_fold_ics = json.loads(r["fold_ics"])
            elif r["model_id"] == "VMX+IV_SQ":
                iv_fold_ics = json.loads(r["fold_ics"])

    w, h = 960, 600
    lines = _svg_header(
        w,
        h,
        "圖 3｜2019–2024 年化 20 日實質波動預測與 TXO 隱含波動之逐折增量拆解（R06-B）",
        "上圖：實際經濟開盤波動與凍結模型預測軌跡；下圖：R6B-V1 逐折 QLIKE 改善與折內 Spearman IC 比較",
    )

    # Panel A: Time series
    px0, py0, pw, ph = 72.0, 88.0, 855.0, 215.0
    lines.append(
        '<text x="28" y="76" class="t-panel">Panel A｜H20 年化波動率：實際值 vs VMX（純內生）vs QLIKE_HAR_CC+IV（含 TXO）</text>'
    )
    lines.append(
        f'<rect x="{px0}" y="{py0}" width="{pw}" height="{ph}" fill="{PALETTE["panel"]}" stroke="{PALETTE["border"]}"/>'
    )
    ymax = 65.0
    n = len(dates)

    def sx_idx(i: int) -> float:
        return px0 + (i / max(1, n - 1)) * pw

    def sy_val(v: float) -> float:
        return py0 + ph - (min(ymax, max(0.0, v)) / ymax) * ph

    # Regime highlights
    for label, start_pfx, end_pfx, fill in [
        ("2020 COVID", "2020-02", "2020-05", "#FEE2E2"),
        ("2022 升息緩跌", "2022-01", "2022-11", "#FEF3C7"),
        ("2024 台積權重集中", "2024-01", "2024-11", "#DBEAFE"),
    ]:
        idxs = [i for i, d in enumerate(dates) if start_pfx <= d[:7] <= end_pfx]
        if idxs:
            rx1, rx2 = sx_idx(idxs[0]), sx_idx(idxs[-1])
            lines.append(
                f'<rect x="{rx1:.1f}" y="{py0}" width="{max(2.0, rx2 - rx1):.1f}" height="{ph}" fill="{fill}" opacity="0.45"/>'
            )
            lines.append(
                f'<text x="{(rx1 + rx2) / 2:.1f}" y="{py0 + 14}" text-anchor="middle" class="t-small" style="fill:{PALETTE["slate"]};font-weight:700;">{_esc(label)}</text>'
            )

    for ytick in [0, 15, 30, 45, 60]:
        yy = sy_val(ytick)
        lines.append(
            f'<line x1="{px0}" y1="{yy:.1f}" x2="{px0 + pw}" y2="{yy:.1f}" stroke="{PALETTE["grid"]}"/>'
        )
        lines.append(
            f'<text x="{px0 - 8}" y="{yy + 3.5:.1f}" text-anchor="end" class="t-axis">{ytick}%</text>'
        )

    for yr in ["2019", "2020", "2021", "2022", "2023", "2024"]:
        first_i = next((i for i, d in enumerate(dates) if d.startswith(yr)), None)
        if first_i is not None:
            xx = sx_idx(first_i)
            lines.append(
                f'<line x1="{xx:.1f}" y1="{py0}" x2="{xx:.1f}" y2="{py0 + ph}" stroke="{PALETTE["grid"]}" stroke-dasharray="2,2"/>'
            )
            lines.append(
                f'<text x="{xx + 2:.1f}" y="{py0 + ph + 14}" class="t-axis">{yr}</text>'
            )

    def polyline(
        vals: list[float], color: str, width_px: float, dash: str = ""
    ) -> None:
        step = 2
        pts = [
            f"{sx_idx(i):.1f},{sy_val(vals[i]):.1f}" for i in range(0, len(vals), step)
        ]
        if (len(vals) - 1) % step != 0:
            pts.append(f"{sx_idx(len(vals) - 1):.1f},{sy_val(vals[-1]):.1f}")
        d_attr = f' stroke-dasharray="{dash}"' if dash else ""
        lines.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="{width_px}"{d_attr} points="{" ".join(pts)}"/>'
        )

    polyline(real_vol, "#94A3B8", 1.3)
    polyline(vmx_vol, PALETTE["amber"], 1.5, "4,2")
    polyline(iv_vol, PALETTE["navy"], 1.8)

    # Legend Panel A
    lx = px0 + pw - 358
    ly = py0 + 24
    lines.append(
        f'<rect x="{lx}" y="{ly}" width="348" height="24" rx="4" fill="#FFFFFF" opacity="0.92" stroke="{PALETTE["border"]}"/>'
    )
    for k, (lbl, col, dash) in enumerate(
        [
            ("實際 H20 波動", "#94A3B8", ""),
            ("VMX (純內生)", PALETTE["amber"], "4,2"),
            ("QLIKE_HAR_CC+IV", PALETTE["navy"], ""),
        ]
    ):
        ix = lx + 10 + k * 104
        d_attr = f' stroke-dasharray="{dash}"' if dash else ""
        lines.append(
            f'<line x1="{ix}" y1="{ly + 12}" x2="{ix + 18}" y2="{ly + 12}" stroke="{col}" stroke-width="2.2"{d_attr}/>'
        )
        lines.append(
            f'<text x="{ix + 22}" y="{ly + 15.5}" class="t-small">{_esc(lbl)}</text>'
        )

    # Panel B Left: R6B-V1 Fold QLIKE Gain
    years = ["2019", "2020", "2021", "2022", "2023", "2024"]
    bx0, by0, bw, bh = 72.0, 355.0, 395.0, 180.0
    lines.append(
        '<text x="28" y="343" class="t-panel">Panel B1｜R6B-V1 逐折 QLIKE 改善（5/6 正 · 2024 單折負值）</text>'
    )
    lines.append(
        f'<rect x="{bx0}" y="{by0}" width="{bw}" height="{bh}" fill="{PALETTE["panel"]}" stroke="{PALETTE["border"]}"/>'
    )
    ymin_b1, ymax_b1 = -0.15, 0.40

    def sy_b1(v: float) -> float:
        return by0 + bh - (v - ymin_b1) / (ymax_b1 - ymin_b1) * bh

    for tk in [-0.10, 0.00, 0.10, 0.20, 0.30, 0.40]:
        yy = sy_b1(tk)
        sw = 1.3 if tk == 0 else 1.0
        sc = PALETTE["slate"] if tk == 0 else PALETTE["grid"]
        lines.append(
            f'<line x1="{bx0}" y1="{yy:.1f}" x2="{bx0 + bw}" y2="{yy:.1f}" stroke="{sc}" stroke-width="{sw}"/>'
        )
        lines.append(
            f'<text x="{bx0 - 6}" y="{yy + 3.5:.1f}" text-anchor="end" class="t-small">{tk:+.2f}</text>'
        )

    z_b1 = sy_b1(0.0)
    bar_w = 38.0
    slot_w = bw / 6.0
    for idx, (yr, val) in enumerate(zip(years, r6bv1_folds)):
        cx = bx0 + (idx + 0.5) * slot_w
        y_val = sy_b1(val)
        ry = min(z_b1, y_val)
        rh = abs(y_val - z_b1)
        col = PALETTE["teal"] if val >= 0 else PALETTE["crimson"]
        lines.append(
            f'<rect x="{cx - bar_w / 2:.1f}" y="{ry:.1f}" width="{bar_w}" height="{max(1.5, rh):.1f}" fill="{col}"/>'
        )
        ty = y_val - 5 if val >= 0 else y_val + 12
        lines.append(
            f'<text x="{cx:.1f}" y="{ty:.1f}" text-anchor="middle" class="t-small" style="font-weight:700;fill:{col};">{val:+.3f}</text>'
        )
        lines.append(
            f'<text x="{cx:.1f}" y="{by0 + bh + 14}" text-anchor="middle" class="t-axis">{yr}</text>'
        )

    # Panel B Right: Within-Fold Spearman IC (VMX vs VMX+IV_SQ)
    rx0, ry0, rbw, rbh = 532.0, 355.0, 395.0, 180.0
    lines.append(
        '<text x="502" y="343" class="t-panel">Panel B2｜折內 Spearman IC：VMX vs VMX+IV_SQ（6/6 正）</text>'
    )
    lines.append(
        f'<rect x="{rx0}" y="{ry0}" width="{rbw}" height="{rbh}" fill="{PALETTE["panel"]}" stroke="{PALETTE["border"]}"/>'
    )
    ymin_b2, ymax_b2 = -0.80, 0.45

    def sy_b2(v: float) -> float:
        return ry0 + rbh - (v - ymin_b2) / (ymax_b2 - ymin_b2) * rbh

    for tk in [-0.75, -0.50, -0.25, 0.00, 0.25]:
        yy = sy_b2(tk)
        sw = 1.3 if tk == 0 else 1.0
        sc = PALETTE["slate"] if tk == 0 else PALETTE["grid"]
        lines.append(
            f'<line x1="{rx0}" y1="{yy:.1f}" x2="{rx0 + rbw}" y2="{yy:.1f}" stroke="{sc}" stroke-width="{sw}"/>'
        )
        lines.append(
            f'<text x="{rx0 - 6}" y="{yy + 3.5:.1f}" text-anchor="end" class="t-small">{tk:+.2f}</text>'
        )

    z_b2 = sy_b2(0.0)
    r_slot = rbw / 6.0
    gbw = 18.0
    for idx, (yr, ic_vmx, ic_iv) in enumerate(zip(years, vmx_fold_ics, iv_fold_ics)):
        cx = rx0 + (idx + 0.5) * r_slot
        for off, val, col in [
            (-gbw / 2 - 1, ic_vmx, PALETTE["amber"]),
            (gbw / 2 + 1, ic_iv, PALETTE["navy"]),
        ]:
            yv = sy_b2(val)
            lines.append(
                f'<rect x="{cx + off - gbw / 2:.1f}" y="{min(z_b2, yv):.1f}" width="{gbw}" height="{max(1.5, abs(yv - z_b2)):.1f}" fill="{col}"/>'
            )
        lines.append(
            f'<text x="{cx:.1f}" y="{ry0 + rbh + 14}" text-anchor="middle" class="t-axis">{yr}</text>'
        )

    lines.append(
        f'<rect x="{rx0 + 10}" y="{ry0 + rbh - 26}" width="245" height="20" rx="3" fill="#FFFFFF" opacity="0.92" stroke="{PALETTE["border"]}"/>'
    )
    lines.append(
        f'<rect x="{rx0 + 18}" y="{ry0 + rbh - 20}" width="10" height="8" fill="{PALETTE["amber"]}"/>'
    )
    lines.append(
        f'<text x="{rx0 + 32}" y="{ry0 + rbh - 13}" class="t-small">VMX (均值 −0.089)</text>'
    )
    lines.append(
        f'<rect x="{rx0 + 132}" y="{ry0 + rbh - 20}" width="10" height="8" fill="{PALETTE["navy"]}"/>'
    )
    lines.append(
        f'<text x="{rx0 + 146}" y="{ry0 + rbh - 13}" class="t-small">VMX+IV_SQ (均值 +0.166)</text>'
    )

    return _svg_footer(
        lines,
        w,
        h,
        "資料來源：.output/r06b-freeze/r06b-artifacts/（CRE_LONG_6F 經濟域，n=1,332）。2024 年台積電佔 0050 逾 55% 致 TXO 相對偏低。",
    )


# ---------------------------------------------------------------------------
# Figure 4: R07B Cumulative NAV & Underwater Drawdown (TW_BOARDLOT_5M base)
# ---------------------------------------------------------------------------
def build_fig4_equity_dd() -> str:
    rows = _open_table(
        OUTPUT_DIR / "r07b-freeze/r07b-artifacts/r07b-daily-ledger.csv.gz"
    )
    series_ids = ["B1", "B1_NO_REINV", "VT_VMX_IV", "VT_QLIKE_CC", "VT_VMX", "MODEL_V0"]
    navs: dict[str, list[float]] = {k: [] for k in series_ids}
    dds: dict[str, list[float]] = {k: [] for k in series_ids}
    peaks: dict[str, float] = {k: 5_000_000.0 for k in series_ids}
    dates: list[str] = []

    for r in rows:
        if r["profile_id"] == "TW_BOARDLOT_5M" and r["scenario"] == "base":
            s = r["strategy"]
            if s in navs:
                if s == "B1":
                    dates.append(r["date"])
                v = float(r["nav"])
                navs[s].append(v / 1e6)
                peaks[s] = max(peaks[s], v)
                dds[s].append((v / peaks[s] - 1.0) * 100.0)

    w, h = 960, 620
    lines = _svg_header(
        w,
        h,
        "圖 4｜R07B 台灣原生整張經濟帳本累積淨值與水下回撤（2019–2024 · 500 萬 TWD · 含稅費）",
        "TW_BOARDLOT_5M × base 1×（1,458 交易日）；法定 0.1425% 手續費 + 10 bps 滑價 + 0.1% 賣稅",
    )

    px0, pw = 72.0, 755.0
    n = len(dates)

    def sx(i: int) -> float:
        return px0 + (i / max(1, n - 1)) * pw

    # Panel A: NAV
    py1, ph1 = 88.0, 225.0
    lines.append(
        '<text x="28" y="76" class="t-panel">Panel A｜累積投資組合淨值（百萬 TWD）</text>'
    )
    lines.append(
        f'<rect x="{px0}" y="{py1}" width="{pw}" height="{ph1}" fill="{PALETTE["panel"]}" stroke="{PALETTE["border"]}"/>'
    )
    ymax_nav = 17.5

    def sy_nav(v: float) -> float:
        return py1 + ph1 - (v - 3.0) / (ymax_nav - 3.0) * ph1

    for tk in [4, 6, 8, 10, 12, 14, 16]:
        yy = sy_nav(tk)
        lines.append(
            f'<line x1="{px0}" y1="{yy:.1f}" x2="{px0 + pw}" y2="{yy:.1f}" stroke="{PALETTE["grid"]}"/>'
        )
        lines.append(
            f'<text x="{px0 - 8}" y="{yy + 3.5:.1f}" text-anchor="end" class="t-axis">{tk}M</text>'
        )

    for yr in ["2019", "2020", "2021", "2022", "2023", "2024"]:
        fi = next((i for i, d in enumerate(dates) if d.startswith(yr)), None)
        if fi is not None:
            xx = sx(fi)
            lines.append(
                f'<line x1="{xx:.1f}" y1="{py1}" x2="{xx:.1f}" y2="{py1 + ph1}" stroke="{PALETTE["grid"]}" stroke-dasharray="2,2"/>'
            )

    styles = [
        ("B1", "B1 (15.64M)", PALETTE["navy"], 2.1, ""),
        ("B1_NO_REINV", "B1_NO_REINV (14.31M)", PALETTE["teal"], 1.8, ""),
        ("VT_QLIKE_CC", "VT_QLIKE_CC (14.31M)", PALETTE["blue"], 1.5, "4,2"),
        ("VT_VMX_IV", "VT_VMX_IV (13.96M)", PALETTE["purple"], 1.6, ""),
        ("VT_VMX", "VT_VMX (13.54M)", PALETTE["amber"], 1.5, "3,2"),
        ("MODEL_V0", "MODEL_V0 (4.78M)", PALETTE["crimson"], 1.9, ""),
    ]
    label_y_offsets = {
        "B1": 0,
        "B1_NO_REINV": -4,
        "VT_QLIKE_CC": 10,
        "VT_VMX_IV": 12,
        "VT_VMX": 24,
        "MODEL_V0": 0,
    }
    for sid, lbl, col, sw, dash in styles:
        vals = navs[sid]
        pts = [f"{sx(i):.1f},{sy_nav(vals[i]):.1f}" for i in range(0, len(vals), 2)]
        if (len(vals) - 1) % 2 != 0:
            pts.append(f"{sx(len(vals) - 1):.1f},{sy_nav(vals[-1]):.1f}")
        da = f' stroke-dasharray="{dash}"' if dash else ""
        lines.append(
            f'<polyline fill="none" stroke="{col}" stroke-width="{sw}"{da} points="{" ".join(pts)}"/>'
        )
        ly_end = sy_nav(vals[-1]) + label_y_offsets[sid]
        lines.append(
            f'<text x="{px0 + pw + 6}" y="{ly_end + 3.5:.1f}" class="t-small" style="fill:{col};font-weight:700;">{_esc(lbl)}</text>'
        )

    # Panel B: Drawdown
    py2, ph2 = 355.0, 195.0
    lines.append(
        '<text x="28" y="343" class="t-panel">Panel B｜水下回撤軌跡（%）：2020 COVID 有效防禦 vs 2022 緩跌熊市無防禦力</text>'
    )
    lines.append(
        f'<rect x="{px0}" y="{py2}" width="{pw}" height="{ph2}" fill="{PALETTE["panel"]}" stroke="{PALETTE["border"]}"/>'
    )

    def sy_dd(v: float) -> float:
        return py2 + (0.0 - v) / 40.0 * ph2

    for tk in [0, -10, -20, -30, -40]:
        yy = sy_dd(tk)
        lines.append(
            f'<line x1="{px0}" y1="{yy:.1f}" x2="{px0 + pw}" y2="{yy:.1f}" stroke="{PALETTE["grid"]}"/>'
        )
        lines.append(
            f'<text x="{px0 - 8}" y="{yy + 3.5:.1f}" text-anchor="end" class="t-axis">{tk}%</text>'
        )

    for yr in ["2019", "2020", "2021", "2022", "2023", "2024"]:
        fi = next((i for i, d in enumerate(dates) if d.startswith(yr)), None)
        if fi is not None:
            xx = sx(fi)
            lines.append(
                f'<line x1="{xx:.1f}" y1="{py2}" x2="{xx:.1f}" y2="{py2 + ph2}" stroke="{PALETTE["grid"]}" stroke-dasharray="2,2"/>'
            )
            lines.append(
                f'<text x="{xx + 2:.1f}" y="{py2 + ph2 + 14}" class="t-axis">{yr}</text>'
            )

    for sid, _, col, sw, dash in [
        ("B1", "", PALETTE["navy"], 1.8, ""),
        ("B1_NO_REINV", "", PALETTE["teal"], 1.6, ""),
        ("VT_VMX_IV", "", PALETTE["purple"], 1.6, ""),
        ("VT_VMX", "", PALETTE["amber"], 1.4, "3,2"),
        ("MODEL_V0", "", PALETTE["crimson"], 1.5, ""),
    ]:
        vals = dds[sid]
        pts = [f"{sx(i):.1f},{sy_dd(vals[i]):.1f}" for i in range(0, len(vals), 2)]
        da = f' stroke-dasharray="{dash}"' if dash else ""
        lines.append(
            f'<polyline fill="none" stroke="{col}" stroke-width="{sw}"{da} points="{" ".join(pts)}"/>'
        )

    # Annotations for 2020 COVID and 2022 bear market
    covid_i = min(
        range(len(dates)),
        key=lambda i: dds["B1"][i] if dates[i].startswith("2020") else 0.0,
    )
    cx_cov = sx(covid_i)
    lines.append(
        f'<text x="{cx_cov + 8:.1f}" y="{sy_dd(-20.0) - 8:.1f}" class="t-small" style="fill:{PALETTE["purple"]};font-weight:700;">2020 COVID: VT_VMX_IV −19.98% (B1 −28.00%)</text>'
    )
    bear_i = min(
        range(len(dates)),
        key=lambda i: dds["B1"][i] if dates[i].startswith("2022") else 0.0,
    )
    cx_bear = sx(bear_i)
    lines.append(
        f'<text x="{cx_bear - 40:.1f}" y="{sy_dd(-34.0) + 14:.1f}" text-anchor="middle" class="t-small" style="fill:{PALETTE["navy"]};font-weight:700;">2022 緩跌熊市：動態全落 32.6%–33.1%（遜靜態 30.88%）</text>'
    )

    return _svg_footer(
        lines,
        w,
        h,
        "資料來源：.output/r07b-freeze/r07b-artifacts/r07b-daily-ledger.csv.gz（TW_BOARDLOT_5M, base 1×）。",
    )


# ---------------------------------------------------------------------------
# Figure 5: R07B Annual ΔSharpe Breakdown + 45-Cell Sensitivity Plateau
# ---------------------------------------------------------------------------
def build_fig5_annual_plateau() -> str:
    annual = _open_table(
        OUTPUT_DIR / "r07b-freeze/r07b-artifacts/r07b-annual-breakdown.csv"
    )
    plateau = _open_table(
        OUTPUT_DIR / "r07b-freeze/r07b-artifacts/r07b-sensitivity-plateau.csv"
    )

    years = ["2019", "2020", "2021", "2022", "2023", "2024"]
    ann_map: dict[tuple[str, str], float] = {}
    for r in annual:
        ann_map[(r["candidate_id"], r["year"])] = float(r["delta_sharpe"])

    w, h = 960, 520
    lines = _svg_header(
        w,
        h,
        "圖 5｜R07B 逐年 ΔSharpe 非對稱性（2020 vs 2022）與 45 組參數敏感度高原",
        "左圖：各年度相對 B1 之 Sharpe 差額；右圖：跨死區、目標倍率、中位數與 1/σ² 縮放之 45 組敏感度測試（0/45 達 +0.05）",
    )

    # Panel A: Annual grouped bar chart
    ax0, ay0, aw, ah = 65.0, 92.0, 410.0, 355.0
    lines.append(
        '<text x="28" y="78" class="t-panel">Panel A｜逐年 ΔSharpe（2019–2024）</text>'
    )
    lines.append(
        f'<rect x="{ax0}" y="{ay0}" width="{aw}" height="{ah}" fill="{PALETTE["panel"]}" stroke="{PALETTE["border"]}"/>'
    )
    ymin_a, ymax_a = -0.24, 0.26

    def sy_a(v: float) -> float:
        return ay0 + ah - (v - ymin_a) / (ymax_a - ymin_a) * ah

    for tk in [-0.20, -0.10, 0.00, 0.10, 0.20]:
        yy = sy_a(tk)
        sw = 1.3 if tk == 0 else 1.0
        sc = PALETTE["slate"] if tk == 0 else PALETTE["grid"]
        lines.append(
            f'<line x1="{ax0}" y1="{yy:.1f}" x2="{ax0 + aw}" y2="{yy:.1f}" stroke="{sc}" stroke-width="{sw}"/>'
        )
        lines.append(
            f'<text x="{ax0 - 6}" y="{yy + 3.5:.1f}" text-anchor="end" class="t-axis">{tk:+.2f}</text>'
        )

    za = sy_a(0.0)
    slot = aw / 6.0
    bw = 16.0
    models_a = [
        ("VT_VMX", "VT_VMX", PALETTE["amber"]),
        ("VT_QLIKE_CC", "VT_QLIKE_CC", PALETTE["blue"]),
        ("VT_VMX_IV", "VT_VMX_IV", PALETTE["purple"]),
    ]
    for idx, yr in enumerate(years):
        cx = ax0 + (idx + 0.5) * slot
        for m_i, (mid, _, col) in enumerate(models_a):
            val = ann_map[(mid, yr)]
            bx = cx + (m_i - 1) * (bw + 2) - bw / 2
            yv = sy_a(val)
            lines.append(
                f'<rect x="{bx:.1f}" y="{min(za, yv):.1f}" width="{bw}" height="{max(1.5, abs(yv - za)):.1f}" fill="{col}"/>'
            )
        lines.append(
            f'<text x="{cx:.1f}" y="{ay0 + ah + 15}" text-anchor="middle" class="t-axis">{yr}</text>'
        )

    lines.append(
        f'<rect x="{ax0 + 10}" y="{ay0 + 10}" width="265" height="22" rx="3" fill="#FFFFFF" opacity="0.92" stroke="{PALETTE["border"]}"/>'
    )
    for k, (_, mlbl, col) in enumerate(models_a):
        lx = ax0 + 18 + k * 86
        lines.append(
            f'<rect x="{lx}" y="{ay0 + 16}" width="10" height="9" fill="{col}"/>'
        )
        lines.append(
            f'<text x="{lx + 14}" y="{ay0 + 24}" class="t-small">{_esc(mlbl)}</text>'
        )

    # Panel B: 45-cell plateau scatter by strategy
    bx0, by0, bpw, bph = 545.0, 92.0, 385.0, 355.0
    lines.append(
        '<text x="515" y="78" class="t-panel">Panel B｜45 組敏感度高原（最高 +0.0409 · 0/45 達 +0.05）</text>'
    )
    lines.append(
        f'<rect x="{bx0}" y="{by0}" width="{bpw}" height="{bph}" fill="{PALETTE["panel"]}" stroke="{PALETTE["border"]}"/>'
    )
    ymin_b, ymax_b = -0.10, 0.08

    def sy_b(v: float) -> float:
        return by0 + bph - (v - ymin_b) / (ymax_b - ymin_b) * bph

    for tk in [-0.08, -0.04, 0.00, 0.05]:
        yy = sy_b(tk)
        sw = 1.4 if tk in (0.0, 0.05) else 1.0
        sc = (
            PALETTE["teal"]
            if tk == 0.05
            else (PALETTE["slate"] if tk == 0.0 else PALETTE["grid"])
        )
        da = ' stroke-dasharray="5,3"' if tk == 0.05 else ""
        lines.append(
            f'<line x1="{bx0}" y1="{yy:.1f}" x2="{bx0 + bpw}" y2="{yy:.1f}" stroke="{sc}" stroke-width="{sw}"{da}/>'
        )
        lines.append(
            f'<text x="{bx0 - 6}" y="{yy + 3.5:.1f}" text-anchor="end" class="t-axis">{tk:+.2f}</text>'
        )

    lines.append(
        f'<text x="{bx0 + bpw - 8}" y="{sy_b(0.05) - 5:.1f}" text-anchor="end" class="t-small" style="fill:{PALETTE["teal"]};font-weight:700;">門檻 +0.05</text>'
    )

    strats_b = ["VT_VMX", "VT_QLIKE_CC", "VT_QLIKE_CC_IV", "VT_VMX_IV", "VT_RV20"]
    s_labels = ["VMX", "QLIKE_CC", "QLIKE+IV", "VMX+IV", "RV20"]
    s_slot = bpw / len(strats_b)
    cases_order = [
        "deadband_0.05",
        "deadband_0.10_primary",
        "deadband_0.15",
        "deadband_0.20",
        "target_mult_0.80",
        "target_mult_0.90",
        "target_mult_1.10",
        "median_train_target",
        "inverse_variance_mm2017",
    ]
    for si, (st, slbl) in enumerate(zip(strats_b, s_labels)):
        cx = bx0 + (si + 0.5) * s_slot
        lines.append(
            f'<text x="{cx:.1f}" y="{by0 + bph + 15}" text-anchor="middle" class="t-axis">{_esc(slbl)}</text>'
        )
        sub = [r for r in plateau if r["strategy"] == st]
        for r in sub:
            ci = cases_order.index(r["plateau_case"])
            px = cx + (ci - 4) * 5.2
            py = sy_b(float(r["base_delta_sharpe"]))
            if r["plateau_case"] == "inverse_variance_mm2017":
                lines.append(
                    f'<polygon points="{px:.1f},{py - 4.5:.1f} {px - 4.2:.1f},{py + 3.5:.1f} {px + 4.2:.1f},{py + 3.5:.1f}" fill="{PALETTE["crimson"]}"/>'
                )
            elif r["plateau_case"] == "deadband_0.10_primary":
                lines.append(
                    f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="{PALETTE["navy"]}" stroke="#FFFFFF" stroke-width="1"/>'
                )
            else:
                lines.append(
                    f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.4" fill="{PALETTE["blue"]}" opacity="0.82"/>'
                )

    lines.append(
        f'<rect x="{bx0 + 10}" y="{by0 + 10}" width="250" height="22" rx="3" fill="#FFFFFF" opacity="0.92" stroke="{PALETTE["border"]}"/>'
    )
    lines.append(
        f'<circle cx="{bx0 + 22}" cy="{by0 + 21}" r="4" fill="{PALETTE["navy"]}"/>'
    )
    lines.append(f'<text x="{bx0 + 30}" y="{by0 + 24}" class="t-small">主規格</text>')
    lines.append(
        f'<circle cx="{bx0 + 78}" cy="{by0 + 21}" r="3.4" fill="{PALETTE["blue"]}"/>'
    )
    lines.append(
        f'<text x="{bx0 + 86}" y="{by0 + 24}" class="t-small">死區/倍率</text>'
    )
    lines.append(
        f'<polygon points="{bx0 + 150},{by0 + 17} {bx0 + 146},{by0 + 25} {bx0 + 154},{by0 + 25}" fill="{PALETTE["crimson"]}"/>'
    )
    lines.append(
        f'<text x="{bx0 + 160}" y="{by0 + 24}" class="t-small">MM2017 1/σ²</text>'
    )

    return _svg_footer(
        lines,
        w,
        h,
        "資料來源：.output/r07b-freeze/r07b-artifacts/r07b-annual-breakdown.csv 與 r07b-sensitivity-plateau.csv（45/45 < +0.05）。",
    )


# ---------------------------------------------------------------------------
# Figure 6: R08-OOS 2025-2026 Frozen Out-of-Sample Evaluation
# ---------------------------------------------------------------------------
def build_fig6_oos() -> str:
    ledger = _open_table(
        OUTPUT_DIR / "r08-oos-freeze/r08-oos-artifacts/r08-oos-daily-ledger.csv.gz"
    )
    preds = _open_table(
        OUTPUT_DIR
        / "r08-oos-freeze/r08-oos-artifacts/r08-oos-track-v-predictions.csv.gz"
    )

    strats = ["B1", "VT_VMX", "VT_QLIKE_CC", "VT_RV20", "MODEL_V0"]
    navs: dict[str, list[float]] = {k: [] for k in strats}
    dates: list[str] = []
    for r in ledger:
        if (
            r["window_id"] == "OOS_2025_2026"
            and r["profile_id"] == "TW_BOARDLOT_5M"
            and r["scenario"] == "base"
            and r["strategy"] in navs
        ):
            if r["strategy"] == "B1":
                dates.append(r["date"])
            navs[r["strategy"]].append(float(r["nav"]) / 1e6)

    v_series: dict[str, list[tuple[str, float, float]]] = {
        "QLIKE_HAR_CC": [],
        "QLIKE_HAR_OHLC_EXP": [],
        "VB0": [],
    }
    for r in preds:
        if r["window_id"] == "OOS_2025_2026" and r["model_id"] in v_series:
            v_series[r["model_id"]].append(
                (r["anchor_date"], float(r["actual"]), float(r["prediction"]))
            )
    v_dates = [x[0] for x in v_series["VB0"]]
    v_real = [math.sqrt(252.0 * x[1]) * 100.0 for x in v_series["VB0"]]
    v_vb0 = [math.sqrt(252.0 * x[2]) * 100.0 for x in v_series["VB0"]]
    v_cc = [math.sqrt(252.0 * x[2]) * 100.0 for x in v_series["QLIKE_HAR_CC"]]
    v_ohlc = [math.sqrt(252.0 * x[2]) * 100.0 for x in v_series["QLIKE_HAR_OHLC_EXP"]]

    w, h = 960, 620
    lines = _svg_header(
        w,
        h,
        "圖 6｜2024 年底凍結模型於 2025–2026 真實樣本外檢驗（R08-OOS · 466 交易日 · 已消耗診斷）",
        "上圖：TW_BOARDLOT_5M 累積淨值（含 2025-06-18 一拆四分割）；下圖：凍結模型 H20 年化波動率預測（2026 實現波動 36.1%）",
    )

    px0, pw = 72.0, 755.0

    # Panel A: Cumulative NAV
    py1, ph1 = 88.0, 225.0
    lines.append(
        '<text x="28" y="76" class="t-panel">Panel A｜2025–2026 凍結樣本外累積淨值（百萬 TWD · 2025 V轉重傷 vs 2026 減震）</text>'
    )
    lines.append(
        f'<rect x="{px0}" y="{py1}" width="{pw}" height="{ph1}" fill="{PALETTE["panel"]}" stroke="{PALETTE["border"]}"/>'
    )
    n1 = len(dates)

    def sx1(i: int) -> float:
        return px0 + (i / max(1, n1 - 1)) * pw

    ymin1 = 3.5
    ymax1 = max(13.0, math.ceil(max(max(v) for v in navs.values()) * 2.0) / 2.0)

    def sy1(v: float) -> float:
        return py1 + ph1 - (v - ymin1) / (ymax1 - ymin1) * ph1

    for tk in [4, 6, 8, 10, 12]:
        yy = sy1(tk)
        lines.append(
            f'<line x1="{px0}" y1="{yy:.1f}" x2="{px0 + pw}" y2="{yy:.1f}" stroke="{PALETTE["grid"]}"/>'
        )
        lines.append(
            f'<text x="{px0 - 8}" y="{yy + 3.5:.1f}" text-anchor="end" class="t-axis">{tk}M</text>'
        )

    split_i = next((i for i, d in enumerate(dates) if d >= "2025-06-18"), None)
    if split_i is not None:
        xx = sx1(split_i)
        lines.append(
            f'<line x1="{xx:.1f}" y1="{py1}" x2="{xx:.1f}" y2="{py1 + ph1}" stroke="{PALETTE["teal"]}" stroke-dasharray="4,3" stroke-width="1.3"/>'
        )
        lines.append(
            f'<text x="{xx + 4:.1f}" y="{py1 + 14}" class="t-small" style="fill:{PALETTE["teal"]};font-weight:700;">2025-06-18 1拆4復牌</text>'
        )

    y2026_i = next((i for i, d in enumerate(dates) if d >= "2026-01-01"), None)
    if y2026_i is not None:
        xx = sx1(y2026_i)
        lines.append(
            f'<line x1="{xx:.1f}" y1="{py1}" x2="{xx:.1f}" y2="{py1 + ph1}" stroke="{PALETTE["slate"]}" stroke-dasharray="2,2"/>'
        )
        lines.append(
            f'<text x="{xx + 4:.1f}" y="{py1 + ph1 - 8}" class="t-small" style="fill:{PALETTE["slate"]};font-weight:700;">OOS_2026 起點</text>'
        )

    p1_styles = [
        ("B1", "B1 (9.17M)", PALETTE["navy"], 2.1, ""),
        ("VT_VMX", "VT_VMX (8.31M)", PALETTE["amber"], 1.8, ""),
        ("VT_QLIKE_CC", "VT_QLIKE_CC (8.14M)", PALETTE["blue"], 1.6, "4,2"),
        ("VT_RV20", "VT_RV20 (7.77M)", PALETTE["teal"], 1.4, "2,2"),
        ("MODEL_V0", "MODEL_V0 (4.24M)", PALETTE["crimson"], 1.9, ""),
    ]
    offsets1 = {"B1": -4, "VT_VMX": -3, "VT_QLIKE_CC": 8, "VT_RV20": 18, "MODEL_V0": 0}
    for sid, lbl, col, sw, dash in p1_styles:
        vals = navs[sid]
        pts = [f"{sx1(i):.1f},{sy1(vals[i]):.1f}" for i in range(len(vals))]
        da = f' stroke-dasharray="{dash}"' if dash else ""
        lines.append(
            f'<polyline fill="none" stroke="{col}" stroke-width="{sw}"{da} points="{" ".join(pts)}"/>'
        )
        lines.append(
            f'<text x="{px0 + pw + 6}" y="{sy1(vals[-1]) + offsets1[sid] + 3.5:.1f}" class="t-small" style="fill:{col};font-weight:700;">{_esc(lbl)}</text>'
        )

    # Panel B: H20 Realized vs Forecast Vol
    py2, ph2 = 355.0, 195.0
    lines.append(
        '<text x="28" y="343" class="t-panel">Panel B｜Track V 凍結外樣本 H20 波動預測（2026 實際波動跳升至 36.1% vs 2024 凍結均值 17.93%）</text>'
    )
    lines.append(
        f'<rect x="{px0}" y="{py2}" width="{pw}" height="{ph2}" fill="{PALETTE["panel"]}" stroke="{PALETTE["border"]}"/>'
    )
    n2 = len(v_dates)

    def sx2(i: int) -> float:
        return px0 + (i / max(1, n2 - 1)) * pw

    def sy2(v: float) -> float:
        return py2 + ph2 - (min(75.0, max(0.0, v)) / 75.0) * ph2

    for tk in [0, 15, 30, 45, 60, 75]:
        yy = sy2(tk)
        lines.append(
            f'<line x1="{px0}" y1="{yy:.1f}" x2="{px0 + pw}" y2="{yy:.1f}" stroke="{PALETTE["grid"]}"/>'
        )
        lines.append(
            f'<text x="{px0 - 8}" y="{yy + 3.5:.1f}" text-anchor="end" class="t-axis">{tk}%</text>'
        )

    for m_pfx, m_lbl in [
        ("2025-01", "2025-01"),
        ("2025-07", "2025-07"),
        ("2026-01", "2026-01"),
        ("2026-07", "2026-07"),
    ]:
        mi = next((i for i, d in enumerate(v_dates) if d.startswith(m_pfx)), None)
        if mi is not None:
            xx = sx2(mi)
            lines.append(
                f'<line x1="{xx:.1f}" y1="{py2}" x2="{xx:.1f}" y2="{py2 + ph2}" stroke="{PALETTE["grid"]}" stroke-dasharray="2,2"/>'
            )
            lines.append(
                f'<text x="{xx:.1f}" y="{py2 + ph2 + 14}" text-anchor="middle" class="t-axis">{m_lbl}</text>'
            )

    for vals, col, sw, dash in [
        (v_real, "#94A3B8", 1.5, ""),
        (v_vb0, PALETTE["crimson"], 1.3, "5,3"),
        (v_cc, PALETTE["blue"], 1.6, ""),
        (v_ohlc, PALETTE["navy"], 1.8, ""),
    ]:
        pts = [f"{sx2(i):.1f},{sy2(vals[i]):.1f}" for i in range(len(vals))]
        da = f' stroke-dasharray="{dash}"' if dash else ""
        lines.append(
            f'<polyline fill="none" stroke="{col}" stroke-width="{sw}"{da} points="{" ".join(pts)}"/>'
        )

    lx = px0 + 12
    ly = py2 + 10
    lines.append(
        f'<rect x="{lx}" y="{ly}" width="465" height="22" rx="3" fill="#FFFFFF" opacity="0.92" stroke="{PALETTE["border"]}"/>'
    )
    for k, (lbl, col, dash) in enumerate(
        [
            ("實際 H20 波動", "#94A3B8", ""),
            ("VB0 (17.93%)", PALETTE["crimson"], "5,3"),
            ("HAR_CC (+1.074)", PALETTE["blue"], ""),
            ("HAR_OHLC (IC +0.456)", PALETTE["navy"], ""),
        ]
    ):
        ix = lx + 10 + k * 114
        da = f' stroke-dasharray="{dash}"' if dash else ""
        lines.append(
            f'<line x1="{ix}" y1="{ly + 11}" x2="{ix + 16}" y2="{ly + 11}" stroke="{col}" stroke-width="2"{da}/>'
        )
        lines.append(
            f'<text x="{ix + 20}" y="{ly + 14.5}" class="t-small">{_esc(lbl)}</text>'
        )

    return _svg_footer(
        lines,
        w,
        h,
        "資料來源：.output/r08-oos-freeze/r08-oos-artifacts/（2025-01-02..2026-12-11）。嚴禁依樣本外診斷事後調參。",
    )


# ---------------------------------------------------------------------------
# BibTeX parser & Offline LaTeX-Math-to-HTML Compiler
# ---------------------------------------------------------------------------
def parse_bibtex(bib_path: Path) -> dict[str, dict[str, str]]:
    text = bib_path.read_text(encoding="utf-8")
    entries: dict[str, dict[str, str]] = {}
    pos = 0
    while True:
        m = re.search(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", text[pos:])
        if not m:
            break
        etype = m.group(1).lower()
        key = m.group(2).strip()
        start = pos + m.end()
        depth = 1
        i = start
        while i < len(text) and depth > 0:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[start : i - 1]
        fields: dict[str, str] = {"_type": etype, "_key": key}
        for fm in re.finditer(r"(\w+)\s*=\s*\{((?:[^{}]|\{[^{}]*\})*)\}", body):
            fname = fm.group(1).lower()
            fval = fm.group(2).strip()
            fval = (
                fval.replace("{\\'o}", "ó")
                .replace("\\&", "&")
                .replace("{\\ldots}", "…")
            )
            fval = re.sub(r"^\{(.*)\}$", r"\1", fval)
            fields[fname] = fval
        entries[key] = fields
        pos = i
    return entries


def _short_cite_label(entry: dict[str, str]) -> str:
    author_raw = entry.get("author", "Unknown")
    year = entry.get("year", "n.d.")
    if "Taiwan Stock Exchange" in author_raw:
        return f"TWSE, {year}"
    if "Taiwan Futures Exchange" in author_raw:
        return f"TAIFEX, {year}"
    if "鏡週刊" in author_raw:
        return f"鏡週刊, {year}"
    parts = [p.strip() for p in author_raw.split(" and ") if p.strip()]
    surnames = [p.split(",")[0].strip().strip("{}") for p in parts]
    if len(surnames) == 1:
        return f"{surnames[0]}, {year}"
    if len(surnames) == 2:
        return f"{surnames[0]} & {surnames[1]}, {year}"
    return f"{surnames[0]} et al., {year}"


def _read_brace_group(s: str, idx: int) -> tuple[str, int]:
    if idx >= len(s) or s[idx] != "{":
        return "", idx
    depth = 0
    i = idx
    while i < len(s):
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return s[idx + 1 : i], i + 1
        i += 1
    return s[idx + 1 :], len(s)


def _tex_to_html(tex: str) -> str:
    """Convert LaTeX math snippets to clean, readable HTML without external JS."""
    s = tex.strip()

    # Handle \begin{cases}...\end{cases}
    def repl_cases(m: re.Match[str]) -> str:
        inner = m.group(1).strip()
        rows = [r.strip() for r in inner.split(r"\\") if r.strip()]
        trs = []
        for row in rows:
            cols = [c.strip() for c in row.split("&")]
            c0 = _tex_to_html(cols[0]) if cols else ""
            c1 = _tex_to_html(cols[1]) if len(cols) > 1 else ""
            trs.append(f"<tr><td>{c0}</td><td style='padding-left:14px'>{c1}</td></tr>")
        return (
            "<span class='math-cases'><span class='math-brace'>{</span>"
            "<table>" + "".join(trs) + "</table></span>"
        )

    s = re.sub(r"\\begin\{cases\}(.*?)\\end\{cases\}", repl_cases, s, flags=re.DOTALL)

    # Clean structural helpers (use HTML entities for literal braces/underscores
    # so brace-group parsing and subscript/superscript detection never collide)
    s = (
        s.replace(r"\{", "&#123;")
        .replace(r"\}", "&#125;")
        .replace(r"\_", "&#95;")
        .replace(r"\%", "%")
    )
    s = s.replace(r"\left(", "(").replace(r"\right)", ")")
    s = s.replace(r"\left[", "[").replace(r"\right]", "]")
    s = s.replace(r"\left|", "|").replace(r"\right|", "|")
    s = (
        s.replace(r"\!", "")
        .replace(r"\,", "&#8201;")
        .replace(r"\;", "&#8197;")
        .replace(r"\quad", "&#8195;")
        .replace(r"\qquad", "&#8195;&#8195;")
    )
    s = s.replace(r"\|", "‖")
    s = s.replace(r"\Big(", "(").replace(r"\Big)", ")")
    s = s.replace(r"\big(", "(").replace(r"\big)", ")")

    # Multi-pass command replacement for nested braces
    for _ in range(5):
        idx = 0
        out = []
        changed = False
        while idx < len(s):
            if s.startswith(r"\dfrac{", idx) or s.startswith(r"\frac{", idx):
                cmd_len = 7 if s.startswith(r"\dfrac{", idx) else 6
                num, p1 = _read_brace_group(s, idx + cmd_len - 1)
                den, p2 = _read_brace_group(s, p1)
                out.append(
                    f"<span class='frac'><span class='num'>{_tex_to_html(num)}</span>"
                    f"<span class='den'>{_tex_to_html(den)}</span></span>"
                )
                idx = p2
                changed = True
            elif s.startswith(r"\sqrt{", idx):
                arg, p1 = _read_brace_group(s, idx + 5)
                out.append(f"√<span class='sqrt-arg'>{_tex_to_html(arg)}</span>")
                idx = p1
                changed = True
            elif s.startswith(r"\text{", idx) or s.startswith(r"\mathrm{", idx):
                cmd_len = 6 if s.startswith(r"\text{", idx) else 8
                arg, p1 = _read_brace_group(s, idx + cmd_len - 1)
                raw_txt = (
                    arg.replace("&#95;", "_")
                    .replace("&#123;", "{")
                    .replace("&#125;", "}")
                )
                clean_txt = (
                    html.escape(raw_txt)
                    .replace("_", "&#95;")
                    .replace("{", "&#123;")
                    .replace("}", "&#125;")
                )
                out.append(f"<span class='m-text'>{clean_txt}</span>")
                idx = p1
                changed = True
            elif s.startswith(r"\mathcal{", idx):
                arg, p1 = _read_brace_group(s, idx + 8)
                out.append(f"<span class='m-cal'>{html.escape(arg)}</span>")
                idx = p1
                changed = True
            elif s.startswith(r"\mathbb{", idx):
                arg, p1 = _read_brace_group(s, idx + 7)
                rep = {"R": "ℝ", "E": "𝔼", "I": "𝕀", "N": "ℕ"}.get(arg, arg)
                out.append(f"<span class='m-bb'>{rep}</span>")
                idx = p1
                changed = True
            elif s.startswith(r"\hat{", idx) or s.startswith(r"\widehat{", idx):
                cmd_len = 5 if s.startswith(r"\hat{", idx) else 9
                arg, p1 = _read_brace_group(s, idx + cmd_len - 1)
                out.append(f"<span class='m-hat'>{_tex_to_html(arg)}&#770;</span>")
                idx = p1
                changed = True
            elif s.startswith(r"\bar{", idx) or s.startswith(r"\overline{", idx):
                cmd_len = 5 if s.startswith(r"\bar{", idx) else 10
                arg, p1 = _read_brace_group(s, idx + cmd_len - 1)
                out.append(f"<span class='m-bar'>{_tex_to_html(arg)}</span>")
                idx = p1
                changed = True
            elif s.startswith(r"\tilde{", idx) or s.startswith(r"\widetilde{", idx):
                cmd_len = 7 if s.startswith(r"\tilde{", idx) else 11
                arg, p1 = _read_brace_group(s, idx + cmd_len - 1)
                out.append(f"<span>{_tex_to_html(arg)}&#771;</span>")
                idx = p1
                changed = True
            elif s.startswith(r"\mathbf{", idx):
                arg, p1 = _read_brace_group(s, idx + 7)
                out.append(f"<strong>{_tex_to_html(arg)}</strong>")
                idx = p1
                changed = True
            elif s.startswith("_{", idx) or s.startswith("^{", idx):
                tag = "sub" if s[idx] == "_" else "sup"
                grp, p1 = _read_brace_group(s, idx + 1)
                out.append(f"<{tag}>{_tex_to_html(grp)}</{tag}>")
                idx = p1
                changed = True
            else:
                out.append(s[idx])
                idx += 1
        s = "".join(out)
        if not changed:
            break

    replacements = [
        (r"\le", "≤"),
        (r"\ge", "≥"),
        (r"\neq", "≠"),
        (r"\approx", "≈"),
        (r"\equiv", "≡"),
        (r"\times", "×"),
        (r"\cdot", "·"),
        (r"\pm", "±"),
        (r"\in", "∈"),
        (r"\notin", "∉"),
        (r"\to", "→"),
        (r"\rightarrow", "→"),
        (r"\leftarrow", "←"),
        (r"\Rightarrow", "⇒"),
        (r"\infty", "∞"),
        (r"\nabla", "∇"),
        (r"\top", "⊤"),
        (r"\sum", "∑"),
        (r"\prod", "∏"),
        (r"\max", "max"),
        (r"\min", "min"),
        (r"\arg\min", "arg min"),
        (r"\ln", "ln"),
        (r"\exp", "exp"),
        (r"\log", "log"),
        (r"\floor", "⌊·⌋"),
        (r"\lfloor", "⌊"),
        (r"\rfloor", "⌋"),
        (r"\alpha", "α"),
        (r"\beta", "β"),
        (r"\gamma", "γ"),
        (r"\delta", "δ"),
        (r"\Delta", "Δ"),
        (r"\epsilon", "ε"),
        (r"\varepsilon", "ε"),
        (r"\eta", "η"),
        (r"\theta", "θ"),
        (r"\lambda", "λ"),
        (r"\mu", "μ"),
        (r"\pi", "π"),
        (r"\rho", "ρ"),
        (r"\sigma", "σ"),
        (r"\Sigma", "Σ"),
        (r"\tau", "τ"),
        (r"\phi", "φ"),
        (r"\Psi", "Ψ"),
        (r"\omega", "ω"),
        (r"\Omega", "Ω"),
        (r"\dots", "…"),
        (r"\ldots", "…"),
        (r"\cdots", "⋯"),
    ]
    for pat, rep in sorted(replacements, key=lambda x: -len(x[0])):
        if pat.isalpha() or pat.startswith("\\") and pat[1:].isalpha():
            s = re.sub(re.escape(pat) + r"(?![A-Za-z])", rep, s)
        else:
            s = s.replace(pat, rep)

    # Subscripts and superscripts: _{...}, ^{...}, _x, ^x
    def sub_sup(text: str) -> str:
        # Handle braced first, then single char
        res = []
        i = 0
        while i < len(text):
            if text[i] in ("_", "^") and i + 1 < len(text):
                tag = "sub" if text[i] == "_" else "sup"
                if text[i + 1] == "{":
                    grp, nxt = _read_brace_group(text, i + 1)
                    res.append(f"<{tag}>{sub_sup(grp)}</{tag}>")
                    i = nxt
                    continue
                elif text[i + 1] not in (" ", "<", ">", "=", "+", "-"):
                    res.append(f"<{tag}>{html.escape(text[i + 1])}</{tag}>")
                    i += 2
                    continue
            res.append(text[i])
            i += 1
        return "".join(res)

    # Only apply sub_sup outside HTML tags
    tokens = re.split(r"(<[^>]+>)", s)
    s = "".join(t if t.startswith("<") else sub_sup(t) for t in tokens)
    return s


def _render_inline(text: str, bib: dict[str, dict[str, str]]) -> str:
    # Protect inline math $...$ before escaping HTML
    placeholders: list[str] = []

    def stash_math(m: re.Match[str]) -> str:
        rendered = f"<span class='math-inline'>{_tex_to_html(m.group(1))}</span>"
        placeholders.append(rendered)
        return f"\x00M{len(placeholders) - 1}\x00"

    def stash_code(m: re.Match[str]) -> str:
        rendered = f"<code>{html.escape(m.group(1))}</code>"
        placeholders.append(rendered)
        return f"\x00M{len(placeholders) - 1}\x00"

    def stash_cite(m: re.Match[str]) -> str:
        raw = m.group(1)
        keys = [k.strip().lstrip("@") for k in raw.split(";") if k.strip()]
        labels = []
        for k in keys:
            if k in bib:
                lbl = _short_cite_label(bib[k])
                labels.append(
                    f"<a class='cite' href='#ref-{html.escape(k)}'>{html.escape(lbl)}</a>"
                )
            else:
                labels.append(html.escape(k))
        rendered = "(" + "; ".join(labels) + ")"
        placeholders.append(rendered)
        return f"\x00M{len(placeholders) - 1}\x00"

    s = re.sub(r"`([^`]+)`", stash_code, text)
    s = re.sub(r"\$([^$\n]+?)\$", stash_math, s)
    s = re.sub(r"\[((?:@[A-Za-z0-9_]+(?:\s*;\s*@[A-Za-z0-9_]+)*))\]", stash_cite, s)

    s = html.escape(s)
    # Markdown links [text](url)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', s)
    # Bold & italic
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", s)

    for idx, ph in enumerate(placeholders):
        s = s.replace(f"\x00M{idx}\x00", ph)
    return s


def compile_manuscript_html(md_path: Path, bib_path: Path, out_path: Path) -> str:
    raw = md_path.read_text(encoding="utf-8")
    bib = parse_bibtex(bib_path)

    meta: dict[str, str] = {}
    body = raw
    if raw.startswith("---\n"):
        end_fm = raw.find("\n---\n", 4)
        if end_fm != -1:
            fm_text = raw[4:end_fm]
            body = raw[end_fm + 5 :]
            for line in fm_text.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"').strip("'")

    lines = body.splitlines()
    blocks: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        stripped = ln.strip()
        if not stripped:
            i += 1
            continue

        # Display math $$...$$
        if stripped.startswith("$$"):
            if stripped.endswith("$$") and len(stripped) > 4:
                expr = stripped[2:-2]
                i += 1
            else:
                math_lines = [stripped[2:]]
                i += 1
                while i < len(lines) and not lines[i].strip().endswith("$$"):
                    math_lines.append(lines[i])
                    i += 1
                if i < len(lines):
                    tail = lines[i].strip()[:-2]
                    if tail:
                        math_lines.append(tail)
                    i += 1
                expr = "\n".join(math_lines)
            blocks.append(f"<div class='math-display'>{_tex_to_html(expr)}</div>")
            continue

        # Headings
        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            htext = hm.group(2).strip()
            hid = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]+", "-", htext).strip("-").lower()
            blocks.append(
                f"<h{lvl} id='{html.escape(hid)}'>{_render_inline(htext, bib)}</h{lvl}>"
            )
            i += 1
            continue

        # Horizontal rule
        if stripped in ("---", "***"):
            blocks.append("<hr/>")
            i += 1
            continue

        # Figure ![caption](figures/figN.svg)
        fm = re.match(r"^!\[(.*)\]\((figures/[^)]+\.svg)\)$", stripped)
        if fm:
            cap = fm.group(1)
            svg_rel = fm.group(2)
            svg_file = PAPER_DIR / svg_rel
            svg_markup = svg_file.read_text(encoding="utf-8")
            # Strip XML header if present so inline SVG is valid HTML5
            svg_markup = re.sub(r"<\?xml[^>]+\?>\s*", "", svg_markup)
            blocks.append(
                "<figure class='paper-fig'>"
                f"<div class='svg-wrap'>{svg_markup}</div>"
                f"<figcaption>{_render_inline(cap, bib)}</figcaption>"
                "</figure>"
            )
            i += 1
            continue

        # Blockquote
        if stripped.startswith(">"):
            q_lines = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            blocks.append(
                f"<blockquote>{_render_inline(' '.join(q_lines), bib)}</blockquote>"
            )
            continue

        # Pipe table
        if (
            stripped.startswith("|")
            and i + 1 < len(lines)
            and re.match(r"^\|\s*[-:]+", lines[i + 1].strip())
        ):
            hdr_cells = [c.strip() for c in stripped.strip("|").split("|")]
            align_cells = [
                c.strip() for c in lines[i + 1].strip().strip("|").split("|")
            ]
            aligns = []
            for ac in align_cells:
                if ac.startswith(":") and ac.endswith(":"):
                    aligns.append("center")
                elif ac.endswith(":"):
                    aligns.append("right")
                else:
                    aligns.append("left")
            i += 2
            body_rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                body_rows.append(cells)
                i += 1
            th_html = "".join(
                f"<th style='text-align:{aligns[k] if k < len(aligns) else 'left'}'>{_render_inline(c, bib)}</th>"
                for k, c in enumerate(hdr_cells)
            )
            tb_html = []
            for row in body_rows:
                tds = "".join(
                    f"<td style='text-align:{aligns[k] if k < len(aligns) else 'left'}'>{_render_inline(c, bib)}</td>"
                    for k, c in enumerate(row)
                )
                tb_html.append(f"<tr>{tds}</tr>")
            blocks.append(
                "<div class='table-wrap'><table>"
                f"<thead><tr>{th_html}</tr></thead>"
                f"<tbody>{''.join(tb_html)}</tbody>"
                "</table></div>"
            )
            continue

        # Unordered or ordered list
        if re.match(r"^[-*]\s+", stripped) or re.match(r"^\d+\.\s+", stripped):
            is_ol = bool(re.match(r"^\d+\.\s+", stripped))
            tag = "ol" if is_ol else "ul"
            items = []
            pat = r"^\d+\.\s+(.*)$" if is_ol else r"^[-*]\s+(.*)$"
            while i < len(lines):
                st = lines[i].strip()
                lm = re.match(pat, st)
                if lm:
                    items.append(lm.group(1))
                    i += 1
                elif (
                    st
                    and not st.startswith(("#", "|", ">", "$$"))
                    and not re.match(r"^[-*]\s+", st)
                    and not re.match(r"^\d+\.\s+", st)
                ):
                    if items:
                        items[-1] += " " + st
                    i += 1
                else:
                    break
            lis = "".join(f"<li>{_render_inline(it, bib)}</li>" for it in items)
            blocks.append(f"<{tag}>{lis}</{tag}>")
            continue

        # Reference entry anchor lines like `[ArnottHarveyMarkowitz2019] ...`
        rm = re.match(r"^\[([A-Za-z0-9_]+)\]\s+(.*)$", stripped)
        if rm:
            rkey, rtxt = rm.group(1), rm.group(2)
            blocks.append(
                f"<p class='ref-item' id='ref-{html.escape(rkey)}'><strong>[{html.escape(rkey)}]</strong> {_render_inline(rtxt, bib)}</p>"
            )
            i += 1
            continue

        # Paragraph
        p_lines = []
        while i < len(lines):
            st = lines[i].strip()
            if (
                not st
                or st.startswith(("#", "|", ">", "$$", "---", "***"))
                or re.match(r"^!\[.*\]\(", st)
                or re.match(r"^[-*]\s+", st)
                or re.match(r"^\d+\.\s+", st)
                or re.match(r"^\[([A-Za-z0-9_]+)\]\s+", st)
            ):
                break
            p_lines.append(st)
            i += 1
        blocks.append(f"<p>{_render_inline(' '.join(p_lines), bib)}</p>")

    title = meta.get("title", "ETF Regime Lab 實證研究論文初稿")
    subtitle = meta.get("subtitle", "")
    author = meta.get("author", "[作者姓名]")
    affiliation = meta.get(
        "affiliation", "獨立量化研究（Independent Quantitative Research）"
    )
    date_str = meta.get("date", "2026 年 12 月")
    jel = meta.get("jel", "G11, G12, G14, C53, C58")
    keywords = meta.get("keywords", "")
    ai_disclosure = meta.get("ai_disclosure", "")
    ai_disclosure_html = (
        f'\n  <div class="meta-row ai-note"><strong>AI 輔助聲明：</strong>{html.escape(ai_disclosure)}</div>'
        if ai_disclosure
        else ""
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{html.escape(title)}</title>
<style>
  @page {{
    size: A4;
    margin: 18mm 15mm 20mm 15mm;
    @bottom-center {{
      content: counter(page);
      font-family: {FONT_STACK};
      font-size: 8.5pt;
      color: #475569;
    }}
  }}
  :root {{
    --navy: #1B365D;
    --blue: #2B6CB0;
    --slate: #475569;
    --border: #CBD5E1;
    --panel: #F8FAFC;
  }}
  body {{
    font-family: {SERIF_STACK};
    color: #0F172A;
    line-height: 1.72;
    font-size: 10.5pt;
    max-width: 900px;
    margin: 0 auto;
    padding: 32px 24px 64px 24px;
    background: #FFFFFF;
  }}
  header.paper-header {{
    border-bottom: 2px solid var(--navy);
    padding-bottom: 18px;
    margin-bottom: 24px;
    text-align: center;
  }}
  header.paper-header .doc-type {{
    font-family: {FONT_STACK};
    font-size: 9pt;
    letter-spacing: 0.08em;
    color: var(--blue);
    font-weight: 700;
    text-transform: uppercase;
    margin-bottom: 8px;
  }}
  header.paper-header h1 {{
    font-family: {FONT_STACK};
    font-size: 18.5pt;
    line-height: 1.35;
    color: var(--navy);
    margin: 0 0 8px 0;
  }}
  header.paper-header .en-sub {{
    font-family: 'Times New Roman', Georgia, serif;
    font-style: italic;
    font-size: 11pt;
    color: var(--slate);
    margin: 0 0 14px 0;
  }}
  header.paper-header .meta-row {{
    font-family: {FONT_STACK};
    font-size: 9.5pt;
    color: #1E293B;
    margin: 4px 0;
  }}
  h1, h2, h3, h4 {{
    font-family: {FONT_STACK};
    color: var(--navy);
    page-break-after: avoid;
    break-after: avoid;
  }}
  h2 {{
    font-size: 13.5pt;
    border-bottom: 1px solid var(--border);
    padding-bottom: 4px;
    margin-top: 26px;
  }}
  h3 {{
    font-size: 11.5pt;
    margin-top: 18px;
  }}
  h4 {{
    font-size: 10.5pt;
    margin-top: 14px;
  }}
  p {{
    text-align: justify;
    margin: 0 0 10px 0;
  }}
  blockquote {{
    background: var(--panel);
    border-left: 3.5px solid var(--navy);
    margin: 14px 0;
    padding: 10px 14px;
    font-size: 9.5pt;
    color: #1E293B;
  }}
  code {{
    font-family: 'SFMono-Regular', Menlo, Consolas, monospace;
    font-size: 8.8pt;
    background: #F1F5F9;
    padding: 1px 4px;
    border-radius: 3px;
  }}
  a {{ color: var(--blue); text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  .table-wrap {{
    overflow-x: auto;
    margin: 14px 0 18px 0;
  }}
  thead {{
    display: table-header-group;
  }}
  tr {{
    page-break-inside: avoid;
    break-inside: avoid;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-family: {FONT_STACK};
    font-size: 8.6pt;
    line-height: 1.42;
  }}
  thead th {{
    border-top: 2px solid var(--navy);
    border-bottom: 1.5px solid var(--navy);
    background: var(--panel);
    padding: 6px 6px;
    font-weight: 700;
    color: var(--navy);
  }}
  tbody td {{
    border-bottom: 1px solid #E2E8F0;
    padding: 5px 6px;
    vertical-align: top;
  }}
  tbody tr:last-child td {{
    border-bottom: 2px solid var(--navy);
  }}
  figure.paper-fig {{
    margin: 18px 0 22px 0;
    text-align: center;
    page-break-inside: avoid;
    break-inside: avoid;
  }}
  figure.paper-fig .svg-wrap svg {{
    width: 100%;
    height: auto;
    border: 1px solid #E2E8F0;
    border-radius: 4px;
    background: #FFFFFF;
  }}
  figure.paper-fig figcaption {{
    font-family: {FONT_STACK};
    font-size: 9pt;
    color: var(--slate);
    margin-top: 6px;
    text-align: left;
  }}
  .math-display {{
    margin: 12px 0;
    padding: 8px 12px;
    background: #FAFBFD;
    border-left: 2.5px solid var(--border);
    text-align: center;
    font-family: 'Times New Roman', Georgia, serif;
    font-size: 11pt;
    overflow-x: auto;
  }}
  .math-inline {{
    font-family: 'Times New Roman', Georgia, serif;
    white-space: nowrap;
  }}
  .frac {{
    display: inline-flex;
    flex-direction: column;
    vertical-align: middle;
    text-align: center;
    font-size: 0.9em;
    margin: 0 2px;
  }}
  .frac .num {{
    border-bottom: 1px solid #0F172A;
    padding: 0 3px;
  }}
  .frac .den {{
    padding: 0 3px;
  }}
  .sqrt-arg {{
    border-top: 1px solid #0F172A;
    padding: 0 2px;
    white-space: nowrap;
  }}
  .m-bar {{
    text-decoration: overline;
  }}
  .m-text {{
    font-family: {FONT_STACK};
    font-size: 0.92em;
  }}
  .math-cases {{
    display: inline-flex;
    align-items: center;
    vertical-align: middle;
  }}
  .math-cases .math-brace {{
    font-size: 2.1em;
    line-height: 1;
    margin-right: 4px;
    font-weight: 300;
  }}
  .math-cases table {{
    width: auto;
    font-family: 'Times New Roman', Georgia, serif;
    font-size: 10pt;
  }}
  .math-cases table td {{
    border: none;
    padding: 1px 4px;
    text-align: left;
  }}
  p.ref-item {{
    font-size: 9.2pt;
    line-height: 1.5;
    padding-left: 24px;
    text-indent: -24px;
    margin-bottom: 6px;
  }}
  .paper-header .ai-note {{
    font-size: 8.3pt;
    color: var(--slate);
    margin-top: 6px;
    padding-top: 5px;
    border-top: 1px dashed #CBD5E1;
    line-height: 1.45;
  }}
  @media print {{
    body {{
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
      padding: 0;
      max-width: none;
      font-size: 9.8pt;
      line-height: 1.65;
    }}
    a {{ color: #0F172A; }}
    .table-wrap {{
      overflow: visible;
    }}
    table {{
      font-size: 7.0pt;
      line-height: 1.32;
    }}
    thead th, tbody td {{
      padding: 3px 3px;
      word-break: normal;
      overflow-wrap: normal;
    }}
    figure.paper-fig .svg-wrap svg {{
      max-height: 215mm;
      width: 100%;
      height: auto;
    }}
  }}
</style>
</head>
<body>
<header class="paper-header">
  <div class="doc-type">Working Paper · First Draft · Evidence Tier: CRE_DEVELOPMENT_ONLY</div>
  <h1>{html.escape(title)}</h1>
  <div class="en-sub">{html.escape(subtitle)}</div>
  <div class="meta-row"><strong>作者：</strong>{html.escape(author)} ｜ <strong>機構：</strong>{html.escape(affiliation)} ｜ <strong>日期：</strong>{html.escape(date_str)}</div>
  <div class="meta-row"><strong>JEL 分類：</strong>{html.escape(jel)} ｜ <strong>關鍵詞：</strong>{html.escape(keywords)}</div>{ai_disclosure_html}
</header>
{"".join(blocks)}
</body>
</html>
"""
    out_path.write_text(html_doc, encoding="utf-8")
    return html_doc


# ---------------------------------------------------------------------------
# Automated Numerical, Citation & Hygiene Audit
# ---------------------------------------------------------------------------
def audit_paper(strict_output: bool = True) -> dict[str, object]:
    errors: list[str] = []
    if not MANUSCRIPT_MD.exists():
        raise FileNotFoundError(f"Missing {MANUSCRIPT_MD}")
    if not REFERENCES_BIB.exists():
        raise FileNotFoundError(f"Missing {REFERENCES_BIB}")

    md_text = MANUSCRIPT_MD.read_text(encoding="utf-8")
    bib = parse_bibtex(REFERENCES_BIB)
    cited_keys = set(re.findall(r"@([A-Za-z0-9_]+)", md_text))
    missing_in_bib = sorted(k for k in cited_keys if k not in bib)
    unused_in_bib = sorted(k for k in bib if k not in cited_keys)
    if missing_in_bib:
        errors.append(f"Citations missing from references.bib: {missing_in_bib}")
    if unused_in_bib:
        errors.append(f"Unused entries in references.bib: {unused_in_bib}")

    # Check SVGs
    expected_figs = [
        "fig1_research_architecture.svg",
        "fig2_confirmatory_forest.svg",
        "fig3_volatility_dynamics_txo.svg",
        "fig4_r07b_equity_dd.svg",
        "fig5_r07b_annual_plateau.svg",
        "fig6_r08_oos_2025_2026.svg",
    ]
    for fn in expected_figs:
        fp = FIGURES_DIR / fn
        if not fp.exists():
            errors.append(f"Missing figure: {fp}")
            continue
        svg_txt = fp.read_text(encoding="utf-8")
        if "/Users/" in svg_txt:
            errors.append(f"Absolute /Users/ path leaked in {fn}")
        try:
            ET.fromstring(svg_txt)
        except ET.ParseError as exc:
            errors.append(f"Invalid SVG XML in {fn}: {exc}")

    # Check HTML
    if not MANUSCRIPT_HTML.exists():
        errors.append("Missing manuscript.html")
    else:
        html_txt = MANUSCRIPT_HTML.read_text(encoding="utf-8")
        if "/Users/" in html_txt:
            errors.append("Absolute /Users/ path leaked in manuscript.html")
        body_no_svg = re.sub(r"<svg.*?</svg>", "", html_txt, flags=re.DOTALL)
        if re.search(
            r"<(script|link|img)[^>]+https?://", body_no_svg, flags=re.IGNORECASE
        ):
            errors.append("External HTTP asset reference found in manuscript.html")
        for leaked in (
            r"\frac",
            r"\dfrac",
            r"\sum",
            r"\begin{cases}",
            r"\sqrt",
            r"\overline",
            r"\mathbb",
            r"\leftarrow",
            r"\{",
            r"\}",
            "<sup></sup>",
            "<sub></sub>",
            "</span>}",
        ):
            if leaked in body_no_svg:
                errors.append(
                    f"Unrendered LaTeX or broken math token '{leaked}' found in manuscript.html"
                )
        raw_cmds = re.findall(r"\\[A-Za-z]+", body_no_svg)
        if raw_cmds:
            errors.append(
                f"Raw LaTeX commands found in manuscript.html: {sorted(set(raw_cmds))}"
            )

    # Governance & absolute path checks in manuscript.md
    if "/Users/" in md_text:
        errors.append("Absolute /Users/ path leaked in manuscript.md")
    for req in (
        "CRE_DEVELOPMENT_ONLY",
        "Strict PIT",
        "E09",
        "9ac58eb3c7bedaf39316660d48b90c8a2b76dcda9a766018a7b7a833c0994066",
    ):
        if req not in md_text:
            errors.append(
                f"Required governance disclosure '{req}' missing in manuscript.md"
            )

    # Numerical cross-checks against frozen .output artifacts
    checked_numbers = 0
    if (OUTPUT_DIR / "r08-oos-freeze").exists():
        ret_dir, vol_var, econ = _load_all_29_confirmatory()
        all_29 = ret_dir + vol_var + econ
        if len(all_29) != 29:
            errors.append(f"Expected 29 primary comparisons, got {len(all_29)}")
        for item in all_29:
            s4 = f"{abs(item['pt']):.4f}"
            if item["id"] not in md_text or s4 not in md_text:
                errors.append(
                    f"Missing confirmatory item {item['id']} ({s4}) in manuscript.md"
                )
            checked_numbers += 1

        # Cross-check R07B strategy summary headline figures
        r07b_sum = {
            (r["profile_id"], r["scenario"], r["strategy"]): r
            for r in _open_table(
                OUTPUT_DIR / "r07b-freeze/r07b-artifacts/r07b-strategy-summary.csv"
            )
        }
        for strat, cagr_check, dd_check in [
            ("B1", True, True),
            ("B1_NO_REINV", True, True),
            ("VT_VMX", True, True),
            ("VT_QLIKE_CC", True, True),
            ("VT_QLIKE_CC_IV", True, True),
            ("VT_VMX_IV", True, True),
            ("MODEL_V0", True, True),
        ]:
            row = r07b_sum[("TW_BOARDLOT_5M", "base", strat)]
            if cagr_check:
                cagr_str = f"{float(row['cagr']) * 100:.2f}%"
                if (
                    cagr_str.replace("-", "−") not in md_text
                    and cagr_str not in md_text
                ):
                    errors.append(
                        f"R07B {strat} CAGR {cagr_str} missing from manuscript.md"
                    )
                checked_numbers += 1
            if dd_check:
                dd_str = f"{float(row['max_drawdown']) * 100:.2f}%"
                if dd_str not in md_text:
                    errors.append(
                        f"R07B {strat} MaxDD {dd_str} missing from manuscript.md"
                    )
                checked_numbers += 1

        # Cross-check R08-OOS Track V & Strategy summary
        r08_v = {
            (r["window_id"], r["model_id"]): r
            for r in _open_table(
                OUTPUT_DIR / "r08-oos-freeze/r08-oos-artifacts/r08-oos-track-v.csv"
            )
        }
        for win, mid in [
            ("OOS_2026", "QLIKE_HAR_CC"),
            ("OOS_2026", "VMX"),
            ("OOS_2025_2026", "QLIKE_HAR_OHLC_EXP"),
        ]:
            gain = f"{float(r08_v[(win, mid)]['qlike_gain_vs_vb0']):.4f}"
            if gain not in md_text:
                errors.append(
                    f"R08-OOS {win} {mid} gain {gain} missing from manuscript.md"
                )
            checked_numbers += 1

        r08_s = {
            (r["window_id"], r["profile_id"], r["scenario"], r["strategy"]): r
            for r in _open_table(
                OUTPUT_DIR
                / "r08-oos-freeze/r08-oos-artifacts/r08-oos-strategy-summary.csv"
            )
        }
        for win, strat in [
            ("OOS_2026", "B1"),
            ("OOS_2026", "VT_VMX"),
            ("OOS_2025", "VT_VMX"),
            ("OOS_2025_2026", "VT_VMX"),
            ("OOS_2025_2026", "MODEL_V0"),
        ]:
            row = r08_s[(win, "TW_BOARDLOT_5M", "base", strat)]
            sh_str = f"{float(row['sharpe']):.4f}".replace("-", "−")
            if sh_str not in md_text and f"{float(row['sharpe']):.4f}" not in md_text:
                errors.append(
                    f"R08-OOS {win} {strat} Sharpe {sh_str} missing from manuscript.md"
                )
            checked_numbers += 1
    elif strict_output:
        errors.append(
            "Frozen .output/r08-oos-freeze directory not found for strict numerical audit"
        )

    return {
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "cited_count": len(cited_keys),
        "bib_count": len(bib),
        "checked_numbers": checked_numbers,
    }


def build_all(build_html: bool = True, build_figs: bool = True) -> dict[str, str]:
    hashes: dict[str, str] = {}
    if build_figs:
        FIGURES_DIR.mkdir(parents=True, exist_ok=True)
        builders = {
            "fig1_research_architecture.svg": build_fig1_architecture,
            "fig2_confirmatory_forest.svg": build_fig2_forest,
            "fig3_volatility_dynamics_txo.svg": build_fig3_volatility,
            "fig4_r07b_equity_dd.svg": build_fig4_equity_dd,
            "fig5_r07b_annual_plateau.svg": build_fig5_annual_plateau,
            "fig6_r08_oos_2025_2026.svg": build_fig6_oos,
        }
        for fname, fn in builders.items():
            svg = fn()
            fp = FIGURES_DIR / fname
            fp.write_text(svg, encoding="utf-8")
            hashes[f"figures/{fname}"] = hashlib.sha256(svg.encode("utf-8")).hexdigest()
    if build_html and MANUSCRIPT_MD.exists():
        html_doc = compile_manuscript_html(
            MANUSCRIPT_MD, REFERENCES_BIB, MANUSCRIPT_HTML
        )
        hashes["manuscript.html"] = hashlib.sha256(html_doc.encode("utf-8")).hexdigest()
    return hashes


def check_ast_zero_network() -> None:
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    forbidden = {"urllib", "requests", "http", "socket", "subprocess", "ftplib"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in forbidden:
                    raise AssertionError(f"Forbidden import: {alias.name}")
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module
            and node.module.split(".")[0] in forbidden
        ):
            raise AssertionError(f"Forbidden import: {node.module}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build paper SVGs, HTML, and run audit."
    )
    parser.add_argument(
        "--figs-only", action="store_true", help="Build only SVG figures."
    )
    parser.add_argument(
        "--audit", action="store_true", help="Run full numerical and citation audit."
    )
    args = parser.parse_args()

    check_ast_zero_network()
    hashes = build_all(build_html=not args.figs_only, build_figs=True)
    for k, v in sorted(hashes.items()):
        print(f"SHA256 {k}: {v}")
    if args.audit:
        res = audit_paper(strict_output=(OUTPUT_DIR / "r08-oos-freeze").exists())
        print(
            f"PAPER_AUDIT={res['status']} cited={res['cited_count']}/{res['bib_count']} "
            f"checked_numbers={res['checked_numbers']}"
        )
        if res["errors"]:
            for e in res["errors"]:
                print(f"ERROR: {e}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
