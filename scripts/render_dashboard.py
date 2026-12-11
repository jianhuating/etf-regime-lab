"""Render the offline ETF Regime Lab research direction & status dashboard."""

import argparse
import hashlib
import html
import json
from pathlib import Path

DEFAULT_DATA_PATH = Path("research/dashboard-data.json")
DEFAULT_OUTPUT_PATH = Path("research/dashboard.html")
FROZEN_MATRIX_PATH = Path("config/r04a/dataset-admission-matrix.csv")

REQUIRED_TOP_KEYS = {
    "schema_version",
    "meta",
    "kpis",
    "goal",
    "roadmap",
    "experiments",
    "hypotheses",
    "blind_spots",
    "open_questions",
    "update_log",
}

REQUIRED_META_KEYS = {
    "project",
    "subtitle",
    "updated_at",
    "branch",
    "base_commit",
    "active_phase",
    "active_adr",
    "evidence_tier",
    "strict_pit_new",
    "incumbent_model",
    "e09_holdout_status",
    "e09_holdout_untouched",
    "r06b_authorized",
    "frozen_admission_matrix_sha256",
    "offline_tests_passing",
    "update_command",
}

BADGE_GLYPHS = {
    "closed": "✓",
    "closed_reject": "✕",
    "supported": "★",
    "current": "●",
    "active": "●",
    "immediate": "!",
    "fragile": "△",
    "inconclusive": "△",
    "pending": "◷",
    "next": "→",
    "deferred": "◷",
    "standing": "◈",
    "locked": "⊘",
}


def esc(value):
    return html.escape(str(value), quote=True)


def validate_data(data):
    if not isinstance(data, dict):
        raise TypeError("dashboard data must be a JSON object")
    missing = REQUIRED_TOP_KEYS - set(data.keys())
    if missing:
        raise ValueError(f"dashboard data missing required keys: {sorted(missing)}")
    if data["schema_version"] != 1:
        raise ValueError(f"unsupported schema_version: {data['schema_version']}")
    meta = data["meta"]
    if not isinstance(meta, dict):
        raise TypeError("meta must be a JSON object")
    missing_meta = REQUIRED_META_KEYS - set(meta.keys())
    if missing_meta:
        raise ValueError(f"meta missing required keys: {sorted(missing_meta)}")
    for key in (
        "kpis",
        "roadmap",
        "experiments",
        "hypotheses",
        "blind_spots",
        "open_questions",
        "update_log",
    ):
        if not isinstance(data[key], list) or not data[key]:
            raise ValueError(f"{key} must be a non-empty list")
    return data


def badge_html(status_key, label):
    glyph = BADGE_GLYPHS.get(status_key, "•")
    return (
        f'<span class="badge badge-{esc(status_key)}">'
        f'<span class="badge-glyph" aria-hidden="true">{esc(glyph)}</span>'
        f"{esc(label)}</span>"
    )


def render_kpis(kpis):
    cards = []
    for item in kpis:
        tone = esc(item.get("tone", "neutral"))
        cards.append(
            f'<article class="kpi-card tone-{tone}">'
            f'<p class="kpi-label">{esc(item["label"])}</p>'
            f'<p class="kpi-value">{esc(item["value"])}</p>'
            f'<p class="kpi-detail">{esc(item["detail"])}</p>'
            f"</article>"
        )
    return "\n".join(cards)


def render_roadmap(roadmap):
    closed_count = sum(1 for item in roadmap if item["status"] == "closed")
    total_count = len(roadmap)
    pct = round(closed_count / total_count * 100) if total_count else 0
    rows = []
    for idx, step in enumerate(roadmap, 1):
        status = step["status"]
        rows.append(
            f'<li class="timeline-item status-{esc(status)}" '
            f'data-status="{esc(status)}">'
            f'<div class="timeline-rail" aria-hidden="true">'
            f'<span class="timeline-node">{idx:02d}</span>'
            f"</div>"
            f'<div class="timeline-body">'
            f'<div class="timeline-top">'
            f'<span class="phase-tag">{esc(step["phase"])}</span>'
            f"{badge_html(status, step['status_label'])}"
            f'<span class="adr-chip">{esc(step["adr"])}</span>'
            f"</div>"
            f"<h3>{esc(step['title'])}</h3>"
            f"<p>{esc(step['summary'])}</p>"
            f'<p class="artifact-ref">佐證檔案：<code>{esc(step["artifact"])}</code></p>'
            f"</div>"
            f"</li>"
        )
    return closed_count, total_count, pct, "\n".join(rows)


def render_experiments(experiments):
    rows = []
    for exp in experiments:
        verdict = exp["verdict"]
        rows.append(
            f'<tr data-verdict="{esc(verdict)}" '
            f'data-search="{esc((exp["round"] + " " + exp["target"] + " " + exp["models"] + " " + exp["result"] + " " + exp["ci_or_folds"]).lower())}">'
            f'<th scope="row">{esc(exp["round"])}</th>'
            f"<td>{esc(exp['target'])}</td>"
            f"<td>{esc(exp['models'])}</td>"
            f'<td class="num">{esc(exp["sample"])}</td>'
            f'<td class="num"><strong>{esc(exp["metric"])}</strong><br>{esc(exp["result"])}</td>'
            f"<td>{esc(exp['ci_or_folds'])}</td>"
            f"<td>{badge_html(verdict, exp['verdict_label'])}</td>"
            f"<td><code>{esc(exp['source'])}</code></td>"
            f"</tr>"
        )
    return "\n".join(rows)


def render_hypotheses(hypotheses):
    cards = []
    for item in hypotheses:
        cat = item["category"]
        cards.append(
            f'<article class="hyp-card cat-{esc(cat)}" data-category="{esc(cat)}">'
            f'<div class="hyp-head">'
            f'<span class="id-chip">{esc(item["id"])}</span>'
            f"{badge_html(cat, item['category_label'])}"
            f"</div>"
            f"<h3>{esc(item['claim'])}</h3>"
            f'<p class="hyp-evidence"><strong>實證依據：</strong>{esc(item["evidence"])}</p>'
            f'<p class="hyp-implication"><strong>研究處置：</strong>{esc(item["implication"])}</p>'
            f"</article>"
        )
    return "\n".join(cards)


def render_blind_spots(blind_spots):
    items = []
    for idx, spot in enumerate(blind_spots):
        open_attr = " open" if idx < 2 else ""
        items.append(
            f"<details{open_attr}>"
            f"<summary>"
            f'<span class="id-chip">{esc(spot["id"])}</span>'
            f'<span class="summary-text">{esc(spot["title"])}</span>'
            f"</summary>"
            f'<div class="details-body">'
            f"<p><strong>已證實盲點：</strong>{esc(spot['finding'])}</p>"
            f"<p><strong>R07 修正機制：</strong>{esc(spot['r07_fix'])}</p>"
            f"</div>"
            f"</details>"
        )
    return "\n".join(items)


def render_open_questions(questions):
    immediate = []
    other = []
    for q in questions:
        card = (
            f'<article class="gate-card prio-{esc(q["priority"])}">'
            f'<div class="gate-head">'
            f'<span class="id-chip">{esc(q["id"])}</span>'
            f"{badge_html(q['priority'], q['priority_label'])}"
            f"</div>"
            f"<h3>{esc(q['question'])}</h3>"
            f'<div class="gate-options">'
            f'<div class="opt-box opt-rec">'
            f'<span class="opt-title">建議預設方案</span>'
            f"<p>{esc(q['recommended'])}</p>"
            f"</div>"
            f'<div class="opt-box opt-alt">'
            f'<span class="opt-title">替代方案與取捨</span>'
            f"<p>{esc(q['alternatives'])}</p>"
            f"</div>"
            f"</div>"
            f"</article>"
        )
        if q["priority"] == "immediate":
            immediate.append(card)
        else:
            other.append(card)
    return "\n".join(immediate), "\n".join(other)


def render_update_log(entries):
    items = []
    for entry in reversed(entries):
        items.append(
            f'<li class="log-item">'
            f'<time class="log-date">{esc(entry["date"])}</time>'
            f'<div class="log-content">'
            f"<strong>{esc(entry['step'])}</strong>"
            f"<p>{esc(entry['note'])}</p>"
            f"</div>"
            f"</li>"
        )
    return "\n".join(items)


def render_html(data, data_sha256):
    meta = data["meta"]
    goal = data["goal"]
    closed_n, total_n, pct, roadmap_html = render_roadmap(data["roadmap"])
    kpis_html = render_kpis(data["kpis"])
    exp_rows_html = render_experiments(data["experiments"])
    hyp_cards_html = render_hypotheses(data["hypotheses"])
    bs_html = render_blind_spots(data["blind_spots"])
    imm_q_html, other_q_html = render_open_questions(data["open_questions"])
    log_html = render_update_log(data["update_log"])
    reality_lis = "\n".join(f"<li>{esc(x)}</li>" for x in goal["reality_check"])
    inv_lis = "\n".join(f"<li>{esc(x)}</li>" for x in goal["invariants"])

    safe_json = json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/")

    return f"""<!doctype html>
<html lang="zh-Hant-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'">
<title>{esc(meta["project"])} · 研究方向與進度儀表板</title>
<style>
:root {{
  --bg-light: #f3f6f4;
  --bg-dark: #0f1715;
  --surface-light: #ffffff;
  --surface-dark: #16221f;
  --surface-alt-light: #eef3f0;
  --surface-alt-dark: #1d2c28;
  --ink-light: #142622;
  --ink-dark: #e6f0ec;
  --muted-light: #49605b;
  --muted-dark: #9eb3ad;
  --line-light: #cddad3;
  --line-dark: #2c413b;
  --accent-light: #1b5a4a;
  --accent-dark: #6ad3b2;
  --accent-soft-light: #d7efe5;
  --accent-soft-dark: #1b3d33;
  --hero-bg-light: #11352d;
  --hero-bg-dark: #0b241e;
  --good-bg-light: #d4f1e4;
  --good-bg-dark: #163b2d;
  --good-ink-light: #124c38;
  --good-ink-dark: #7de4bc;
  --warn-bg-light: #fcf0d6;
  --warn-bg-dark: #3f2f12;
  --warn-ink-light: #7c4706;
  --warn-ink-dark: #f7c76d;
  --bad-bg-light: #fae3e3;
  --bad-bg-dark: #431d21;
  --bad-ink-light: #8d1f26;
  --bad-ink-dark: #f59ea4;
  --info-bg-light: #dcecf7;
  --info-bg-dark: #193245;
  --info-ink-light: #174a70;
  --info-ink-dark: #8ec9f5;
  --neutral-bg-light: #e6ece9;
  --neutral-bg-dark: #263632;
  --neutral-ink-light: #354b46;
  --neutral-ink-dark: #c0d1cc;

  --bg: var(--bg-light);
  --surface: var(--surface-light);
  --surface-alt: var(--surface-alt-light);
  --ink: var(--ink-light);
  --muted: var(--muted-light);
  --line: var(--line-light);
  --accent: var(--accent-light);
  --accent-soft: var(--accent-soft-light);
  --hero-bg: var(--hero-bg-light);
  --good-bg: var(--good-bg-light);
  --good-ink: var(--good-ink-light);
  --warn-bg: var(--warn-bg-light);
  --warn-ink: var(--warn-ink-light);
  --bad-bg: var(--bad-bg-light);
  --bad-ink: var(--bad-ink-light);
  --info-bg: var(--info-bg-light);
  --info-ink: var(--info-ink-light);
  --neutral-bg: var(--neutral-bg-light);
  --neutral-ink: var(--neutral-ink-light);

  color-scheme: light dark;
}}

@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: var(--bg-dark);
    --surface: var(--surface-dark);
    --surface-alt: var(--surface-alt-dark);
    --ink: var(--ink-dark);
    --muted: var(--muted-dark);
    --line: var(--line-dark);
    --accent: var(--accent-dark);
    --accent-soft: var(--accent-soft-dark);
    --hero-bg: var(--hero-bg-dark);
    --good-bg: var(--good-bg-dark);
    --good-ink: var(--good-ink-dark);
    --warn-bg: var(--warn-bg-dark);
    --warn-ink: var(--warn-ink-dark);
    --bad-bg: var(--bad-bg-dark);
    --bad-ink: var(--bad-ink-dark);
    --info-bg: var(--info-bg-dark);
    --info-ink: var(--info-ink-dark);
    --neutral-bg: var(--neutral-bg-dark);
    --neutral-ink: var(--neutral-ink-dark);
  }}
}}

@supports (color: light-dark(white, black)) {{
  :root {{
    --bg: light-dark(var(--bg-light), var(--bg-dark));
    --surface: light-dark(var(--surface-light), var(--surface-dark));
    --surface-alt: light-dark(var(--surface-alt-light), var(--surface-alt-dark));
    --ink: light-dark(var(--ink-light), var(--ink-dark));
    --muted: light-dark(var(--muted-light), var(--muted-dark));
    --line: light-dark(var(--line-light), var(--line-dark));
    --accent: light-dark(var(--accent-light), var(--accent-dark));
    --accent-soft: light-dark(var(--accent-soft-light), var(--accent-soft-dark));
    --hero-bg: light-dark(var(--hero-bg-light), var(--hero-bg-dark));
    --good-bg: light-dark(var(--good-bg-light), var(--good-bg-dark));
    --good-ink: light-dark(var(--good-ink-light), var(--good-ink-dark));
    --warn-bg: light-dark(var(--warn-bg-light), var(--warn-bg-dark));
    --warn-ink: light-dark(var(--warn-ink-light), var(--warn-ink-dark));
    --bad-bg: light-dark(var(--bad-bg-light), var(--bad-bg-dark));
    --bad-ink: light-dark(var(--bad-ink-light), var(--bad-ink-dark));
    --info-bg: light-dark(var(--info-bg-light), var(--info-bg-dark));
    --info-ink: light-dark(var(--info-ink-light), var(--info-ink-dark));
    --neutral-bg: light-dark(var(--neutral-bg-light), var(--neutral-bg-dark));
    --neutral-ink: light-dark(var(--neutral-ink-light), var(--neutral-ink-dark));
    accent-color: var(--accent);
    scrollbar-color: var(--muted) var(--surface-alt);
  }}
}}

:root[data-theme="light"] {{ color-scheme: light; }}
:root[data-theme="dark"] {{ color-scheme: dark; }}

* {{ box-sizing: border-box; }}
[hidden]:not([hidden="until-found" i]) {{ display: none !important; }}
body {{
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 15px/1.62 system-ui, -apple-system, "PingFang TC", "Noto Sans TC", sans-serif;
  text-rendering: optimizeLegibility;
}}

button, input, select {{ font: inherit; color: inherit; }}
button {{ cursor: pointer; }}
:focus-visible {{ outline: 3px solid var(--accent); outline-offset: 2px; }}

code {{
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.87em;
  background: var(--surface-alt);
  padding: 1px 6px;
  border-radius: 5px;
  overflow-wrap: anywhere;
}}

.wrap {{ width: min(1200px, calc(100% - 36px)); margin-inline: auto; }}

.gov-banner {{
  background: var(--warn-bg);
  color: var(--warn-ink);
  border-block-end: 1px solid var(--line);
  font-size: 13px;
  font-weight: 600;
  padding: 8px 0;
}}
.gov-banner .wrap {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px 18px;
  align-items: center;
  justify-content: space-between;
}}

header.hero {{
  background: var(--hero-bg);
  color: #f0f8f5;
  padding: 28px 0 24px;
  border-block-end: 4px solid #59a88d;
}}
.hero-top {{
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
}}
.brand {{
  font: 600 13px/1.2 ui-monospace, SFMono-Regular, Menlo, monospace;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #9edbc5;
}}
h1 {{
  margin: 6px 0 8px;
  font-size: clamp(24px, 3.2vw, 36px);
  line-height: 1.2;
  letter-spacing: -0.025em;
}}
.hero-sub {{ margin: 0; color: #cce6dc; max-width: 72ch; font-size: 14px; }}
.hero-actions {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
.hero-btn {{
  background: rgba(255, 255, 255, 0.1);
  color: #f3faf7;
  border: 1px solid rgba(255, 255, 255, 0.28);
  border-radius: 8px;
  padding: 6px 12px;
  font-size: 13px;
  font-weight: 600;
}}
.hero-btn:hover {{ background: rgba(255, 255, 255, 0.18); }}
.hero-meta {{
  margin-top: 16px;
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  font-size: 12.5px;
  color: #b7dbd0;
}}
.hero-meta span {{ display: inline-flex; align-items: center; gap: 5px; }}
.hero-meta code {{
  background: rgba(255, 255, 255, 0.12);
  color: #f2fbf8;
}}

main {{ padding: 22px 0 56px; }}

.kpi-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(205px, 1fr));
  gap: 12px;
  margin-block-end: 22px;
}}
.kpi-card {{
  background: var(--surface);
  border: 1px solid var(--line);
  border-inline-start: 4px solid var(--accent);
  border-radius: 12px;
  padding: 14px 15px;
}}
.kpi-card.tone-warn {{ border-inline-start-color: var(--warn-ink); }}
.kpi-card.tone-good {{ border-inline-start-color: var(--good-ink); }}
.kpi-card.tone-neutral {{ border-inline-start-color: var(--muted); }}
.kpi-card.tone-info {{ border-inline-start-color: var(--info-ink); }}
.kpi-label {{ margin: 0; font-size: 12.5px; color: var(--muted); font-weight: 600; }}
.kpi-value {{
  margin: 4px 0 6px;
  font-size: 18px;
  font-weight: 750;
  line-height: 1.25;
  font-variant-numeric: tabular-nums;
}}
.kpi-detail {{ margin: 0; font-size: 12.5px; color: var(--muted); line-height: 1.45; }}

/* Accessible single-row scrolling tabs */
.tabs-shell {{ margin-block-start: 6px; }}
.tablist {{
  display: flex;
  flex-wrap: nowrap;
  overflow-x: auto;
  gap: 4px;
  border-block-end: 1px solid var(--line);
  scroll-snap-type: inline proximity;
  scrollbar-width: thin;
}}
.tablist [role="tab"] {{
  position: relative;
  flex: none;
  scroll-snap-align: start;
  background: transparent;
  border: 0;
  padding: 11px 16px;
  font-size: 14.5px;
  font-weight: 650;
  color: var(--muted);
  white-space: nowrap;
}}
.tablist [role="tab"]:hover {{ color: var(--ink); }}
.tablist [role="tab"][aria-selected="true"] {{
  color: var(--accent);
}}
.tablist [role="tab"][aria-selected="true"]::after {{
  content: "";
  position: absolute;
  inset: auto 8px 0 8px;
  border-block-end: 3px solid var(--accent);
}}

/* IMPORTANT: keep outer tabpanel free of padding/border/margin for hidden="until-found" */
[role="tabpanel"] {{ margin: 0; padding: 0; border: 0; }}
.panel-inner {{ padding-block-start: 20px; display: grid; gap: 22px; }}

.section-card {{
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 20px;
}}
.section-head {{
  display: flex;
  flex-wrap: wrap;
  gap: 10px 16px;
  align-items: baseline;
  justify-content: space-between;
  margin-block-end: 14px;
}}
.section-head h2 {{ margin: 0; font-size: 18px; line-height: 1.3; }}
.section-note {{ margin: 0; font-size: 13px; color: var(--muted); }}

.two-col {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 16px;
}}
.info-box {{
  background: var(--surface-alt);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 14px 16px;
}}
.info-box h3 {{ margin: 0 0 8px; font-size: 15px; color: var(--accent); }}
.info-box p {{ margin: 0; font-size: 14px; }}
.info-box ul {{ margin: 6px 0 0; padding-inline-start: 20px; font-size: 13.8px; }}
.info-box li + li {{ margin-top: 6px; }}

/* Progress meter */
.progress-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 16px;
  margin-block-end: 16px;
}}
.progress-track {{
  flex: 1 1 220px;
  height: 10px;
  border-radius: 999px;
  background: var(--surface-alt);
  border: 1px solid var(--line);
  overflow: hidden;
}}
.progress-fill {{
  height: 100%;
  background: var(--accent);
  width: {pct}%;
}}

/* Filter chips */
.filter-bar {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-block-end: 14px;
}}
.chip-btn {{
  background: var(--surface-alt);
  border: 1px solid var(--line);
  border-radius: 999px;
  padding: 5px 12px;
  font-size: 13px;
  font-weight: 600;
  color: var(--muted);
}}
.chip-btn[aria-pressed="true"] {{
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
}}
.search-input {{
  flex: 1 1 200px;
  max-width: 320px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 6px 11px;
  font-size: 13.5px;
}}

/* Badges */
.badge {{
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 650;
  line-height: 1.4;
  border: 1px solid transparent;
  background: var(--neutral-bg);
  color: var(--neutral-ink);
  white-space: nowrap;
}}
.badge-closed {{ background: var(--neutral-bg); color: var(--neutral-ink); }}
.badge-closed_reject {{ background: var(--bad-bg); color: var(--bad-ink); }}
.badge-supported {{ background: var(--good-bg); color: var(--good-ink); }}
.badge-current, .badge-active, .badge-immediate {{
  background: var(--warn-bg);
  color: var(--warn-ink);
  border-color: currentColor;
}}
.badge-fragile, .badge-inconclusive {{ background: var(--warn-bg); color: var(--warn-ink); }}
.badge-pending, .badge-next, .badge-deferred {{ background: var(--info-bg); color: var(--info-ink); }}
.badge-locked, .badge-standing {{ background: var(--neutral-bg); color: var(--neutral-ink); border-style: dashed; border-color: var(--muted); }}

.id-chip, .adr-chip, .phase-tag {{
  display: inline-block;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
  font-weight: 650;
  padding: 2px 7px;
  border-radius: 6px;
  background: var(--surface-alt);
  border: 1px solid var(--line);
  color: var(--muted);
}}

/* Timeline */
.timeline {{
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 12px;
}}
.timeline-item {{
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}}
.timeline-node {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border-radius: 999px;
  font: 700 12px/1 ui-monospace, SFMono-Regular, Menlo, monospace;
  background: var(--surface-alt);
  border: 2px solid var(--line);
  color: var(--muted);
}}
.timeline-item.status-closed .timeline-node {{
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
}}
.timeline-item.status-current .timeline-node {{
  background: var(--warn-bg);
  border-color: var(--warn-ink);
  color: var(--warn-ink);
}}
.timeline-body {{
  background: var(--surface-alt);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 12px 14px;
}}
.timeline-item.status-current .timeline-body {{
  background: var(--surface);
  border: 2px solid var(--warn-ink);
}}
.timeline-top {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px 8px;
  align-items: center;
  margin-block-end: 6px;
}}
.timeline-body h3 {{ margin: 0 0 4px; font-size: 15.5px; }}
.timeline-body p {{ margin: 0; font-size: 13.8px; color: var(--ink); }}
.artifact-ref {{ margin-top: 6px !important; font-size: 12.5px !important; color: var(--muted) !important; }}

/* Responsive table (container-query stacked fallback) */
.table-wrapper {{
  overflow: auto;
  max-inline-size: 100%;
  max-block-size: min(620px, 76vh);
  border: 1px solid var(--line);
  border-radius: 10px;
  container-type: inline-size;
}}
table.exp-table {{
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 13.5px;
  font-variant-numeric: tabular-nums;
  --label-2: "目標";
  --label-3: "模型與控制組";
  --label-4: "樣本與折次";
  --label-5: "核心指標與實測結果";
  --label-6: "信賴區間／折次一致性";
  --label-7: "判定狀態";
  --label-8: "佐證檔案";
}}
table.exp-table caption {{
  text-align: start;
  padding: 10px 14px;
  font-size: 13px;
  color: var(--muted);
  background: var(--surface-alt);
  border-block-end: 1px solid var(--line);
}}
table.exp-table thead {{
  position: sticky;
  inset-block-start: 0;
  z-index: 2;
}}
table.exp-table thead th {{
  background: var(--surface-alt);
  color: var(--ink);
  text-align: start;
  font-weight: 700;
  padding: 10px 12px;
  border-block-end: 1px solid var(--line);
  white-space: nowrap;
}}
table.exp-table tbody th,
table.exp-table tbody td {{
  padding: 10px 12px;
  border-block-end: 1px solid var(--line);
  vertical-align: top;
}}
table.exp-table tbody th {{
  position: sticky;
  inset-inline-start: 0;
  z-index: 1;
  background: var(--surface);
  text-align: start;
  font-weight: 700;
  white-space: nowrap;
}}
table.exp-table tbody tr:last-child th,
table.exp-table tbody tr:last-child td {{ border-block-end: 0; }}
table.exp-table td.num {{ font-variant-numeric: tabular-nums; }}

@container (width < 700px) {{
  table.exp-table,
  table.exp-table thead,
  table.exp-table tbody,
  table.exp-table tr,
  table.exp-table th,
  table.exp-table td {{ display: block; }}
  table.exp-table thead {{ display: none; }}
  table.exp-table tbody tr {{
    margin: 10px;
    border: 1px solid var(--line);
    border-radius: 10px;
    overflow: hidden;
    background: var(--surface);
  }}
  table.exp-table tbody th {{
    position: sticky;
    inset-block-start: 0;
    z-index: 2;
    background: var(--surface-alt);
    border-block-end: 1px solid var(--line);
  }}
  table.exp-table tbody td {{ border-block-end: 1px solid var(--line); }}
  table.exp-table tbody td::before {{
    display: block;
    font-size: 11.5px;
    font-weight: 700;
    color: var(--muted);
    margin-block-end: 2px;
  }}
  table.exp-table tbody td:nth-child(2)::before {{ content: var(--label-2); }}
  table.exp-table tbody td:nth-child(3)::before {{ content: var(--label-3); }}
  table.exp-table tbody td:nth-child(4)::before {{ content: var(--label-4); }}
  table.exp-table tbody td:nth-child(5)::before {{ content: var(--label-5); }}
  table.exp-table tbody td:nth-child(6)::before {{ content: var(--label-6); }}
  table.exp-table tbody td:nth-child(7)::before {{ content: var(--label-7); }}
  table.exp-table tbody td:nth-child(8)::before {{ content: var(--label-8); }}
}}

/* Hypothesis grid */
.hyp-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(310px, 1fr));
  gap: 14px;
}}
.hyp-card {{
  background: var(--surface-alt);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 15px;
  display: grid;
  gap: 8px;
  align-content: start;
}}
.hyp-card.cat-supported {{ border-inline-start: 4px solid var(--good-ink); }}
.hyp-card.cat-closed_reject {{ border-inline-start: 4px solid var(--bad-ink); }}
.hyp-card.cat-active {{ border-inline-start: 4px solid var(--warn-ink); }}
.hyp-card.cat-fragile, .hyp-card.cat-inconclusive {{ border-inline-start: 4px solid var(--warn-ink); }}
.hyp-card.cat-deferred {{ border-inline-start: 4px solid var(--info-ink); }}
.hyp-head {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between; }}
.hyp-card h3 {{ margin: 0; font-size: 15px; line-height: 1.38; }}
.hyp-card p {{ margin: 0; font-size: 13.5px; }}

/* Native details accordion (no heading inside summary, custom rotated chevron) */
.accordion {{ display: grid; gap: 10px; }}
.accordion-bar {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; margin-block-end: 10px; }}
.toggle-all-btn {{
  background: var(--surface-alt);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 5px 11px;
  font-size: 13px;
  font-weight: 600;
  color: var(--accent);
}}
.toggle-all-btn[aria-expanded="true"] .label-expand,
.toggle-all-btn[aria-expanded="false"] .label-collapse {{ display: none; }}

.accordion details {{
  background: var(--surface-alt);
  border: 1px solid var(--line);
  border-radius: 10px;
}}
.accordion summary {{
  list-style: none;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  font-weight: 700;
  font-size: 14.5px;
  cursor: pointer;
}}
.accordion summary::-webkit-details-marker {{ display: none; }}
.accordion summary::before {{
  content: "";
  inline-size: 0.65em;
  block-size: 0.65em;
  flex-shrink: 0;
  border-inline-end: 2.2px solid currentColor;
  border-block-end: 2.2px solid currentColor;
  transform: rotate(-45deg);
}}
.accordion details[open] > summary::before {{
  transform: rotate(45deg);
}}
@media (prefers-reduced-motion: no-preference) {{
  .accordion summary::before {{ transition: transform 0.2s ease; }}
  .accordion details::details-content {{
    transition: block-size 0.25s ease, content-visibility 0.25s ease;
    transition-behavior: allow-discrete;
  }}
}}
.accordion details::details-content {{
  interpolate-size: allow-keywords;
  overflow: clip;
  contain: layout;
}}
.accordion details:not([open])::details-content {{ block-size: 0; }}
.details-body {{
  padding: 0 16px 14px 36px;
  display: grid;
  gap: 8px;
  font-size: 13.8px;
}}
.details-body p {{ margin: 0; }}

/* Open question gate cards */
.gate-grid {{ display: grid; gap: 14px; }}
.gate-card {{
  background: var(--surface-alt);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 16px;
}}
.gate-card.prio-immediate {{
  background: var(--surface);
  border: 2px solid var(--warn-ink);
}}
.gate-head {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between; margin-block-end: 8px; }}
.gate-card h3 {{ margin: 0 0 12px; font-size: 15.5px; line-height: 1.4; }}
.gate-options {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 10px;
}}
.opt-box {{
  border-radius: 9px;
  padding: 11px 13px;
  border: 1px solid var(--line);
  font-size: 13.5px;
}}
.opt-rec {{ background: var(--good-bg); border-color: var(--good-ink); }}
.opt-alt {{ background: var(--surface-alt); }}
.opt-title {{
  display: block;
  font-size: 12px;
  font-weight: 750;
  margin-block-end: 4px;
  color: var(--muted);
}}
.opt-rec .opt-title {{ color: var(--good-ink); }}
.opt-box p {{ margin: 0; }}

/* Update log */
.log-list {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }}
.log-item {{
  display: grid;
  grid-template-columns: 108px minmax(0, 1fr);
  gap: 12px;
  padding: 10px 12px;
  background: var(--surface-alt);
  border: 1px solid var(--line);
  border-radius: 9px;
  font-size: 13.5px;
}}
.log-date {{
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-weight: 700;
  color: var(--accent);
}}
.log-content p {{ margin: 3px 0 0; color: var(--muted); }}

footer.foot {{
  border-block-start: 1px solid var(--line);
  padding: 18px 0 32px;
  font-size: 12.5px;
  color: var(--muted);
}}
footer.foot .wrap {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px 20px;
  justify-content: space-between;
}}

@media (max-width: 600px) {{
  .log-item {{ grid-template-columns: 1fr; gap: 4px; }}
}}
</style>
</head>
<body>
<div class="gov-banner" role="status">
  <div class="wrap">
    <span>⚠ 僅供個人離線研究與模擬（Research / Simulation Only · 無實盤下單或券商金鑰）</span>
    <span>證據層級：<code>{esc(meta["evidence_tier"])}</code> · 新增 Strict PIT：<code>{esc(meta["strict_pit_new"])}</code> · E09 Holdout：<code>{esc(meta["e09_holdout_status"])}</code></span>
  </div>
</div>

<header class="hero">
  <div class="wrap">
    <div class="hero-top">
      <div>
        <div class="brand">{esc(meta["project"])} · LIVING RESEARCH DASHBOARD</div>
        <h1>{esc(meta["subtitle"])}</h1>
        <p class="hero-sub">即時追蹤研究目標、已完成與否定假說、內生盲點修補及待裁定閘門；每完成一個研究或實作步驟即同步更新資料快照並重繪本頁。</p>
      </div>
      <div class="hero-actions">
        <button type="button" class="hero-btn" id="theme-toggle" aria-label="切換淺色或深色主題">主題：自動</button>
        <button type="button" class="hero-btn" id="export-json">匯出 JSON 快照</button>
      </div>
    </div>
    <div class="hero-meta">
      <span>更新時間：<code>{esc(meta["updated_at"])}</code></span>
      <span>分支：<code>{esc(meta["branch"])}</code></span>
      <span>有效決議：<code>{esc(meta["active_adr"])}</code></span>
      <span>保留基準：<code>{esc(meta["incumbent_model"])}</code></span>
      <span>離線測試：<code>{esc(meta["offline_tests_passing"])} passed</code></span>
      <span>快照雜湊：<code>{esc(data_sha256[:12])}</code></span>
    </div>
  </div>
</header>

<main class="wrap">
  <section aria-label="核心研究指標摘要" class="kpi-grid">
    {kpis_html}
  </section>

  <div class="tabs-shell">
    <div class="tablist" role="tablist" aria-label="研究儀表板分頁">
      <button type="button" role="tab" id="tab-overview" aria-selected="true" tabindex="0">1. 目標與研究路線</button>
      <button type="button" role="tab" id="tab-experiments" aria-selected="false" tabindex="-1">2. 已測試與實作總表</button>
      <button type="button" role="tab" id="tab-hypotheses" aria-selected="false" tabindex="-1">3. 假說結案與盲點稽核</button>
      <button type="button" role="tab" id="tab-gates" aria-selected="false" tabindex="-1">4. 待決開放問題與日誌</button>
    </div>

    <div role="tabpanel" id="panel-overview" aria-labelledby="tab-overview" tabindex="0">
      <div class="panel-inner">
        <section class="section-card">
          <div class="section-head">
            <h2>研究目標與策略方向（Goal &amp; Direction）</h2>
            <p class="section-note">目前階段：{esc(meta["active_phase"])}</p>
          </div>
          <div class="two-col">
            <div class="info-box">
              <h3>核心問題定義</h3>
              <p>{esc(goal["statement"])}</p>
            </div>
            <div class="info-box">
              <h3>現行研究方向（先 A → 後 B，設停損轉 C）</h3>
              <p>{esc(goal["strategic_direction"])}</p>
            </div>
            <div class="info-box">
              <h3>實證現實校準（Reality Check）</h3>
              <ul>{reality_lis}</ul>
            </div>
            <div class="info-box">
              <h3>不可逾越治理護欄（Invariants）</h3>
              <ul>{inv_lis}</ul>
            </div>
          </div>
        </section>

        <section class="section-card">
          <div class="section-head">
            <h2>里程碑與研究進度管線（M0 → R07 → E09）</h2>
            <p class="section-note">已結案 {closed_n} / {total_n} 階段（{pct}%）· 當前停於 R07 實作核准關卡</p>
          </div>
          <div class="progress-row">
            <div class="progress-track" role="progressbar" aria-valuenow="{pct}" aria-valuemin="0" aria-valuemax="100" aria-label="研究階段結案比例">
              <div class="progress-fill"></div>
            </div>
            <div class="filter-bar" role="group" aria-label="依狀態篩選研究路線" style="margin:0">
              <button type="button" class="chip-btn roadmap-filter" data-filter="all" aria-pressed="true">全部 ({total_n})</button>
              <button type="button" class="chip-btn roadmap-filter" data-filter="closed" aria-pressed="false">已結案 ({closed_n})</button>
              <button type="button" class="chip-btn roadmap-filter" data-filter="current" aria-pressed="false">目前關卡</button>
              <button type="button" class="chip-btn roadmap-filter" data-filter="open" aria-pressed="false">後續待決／鎖定</button>
            </div>
          </div>
          <ol class="timeline" id="roadmap-list">
            {roadmap_html}
          </ol>
        </section>
      </div>
    </div>

    <div role="tabpanel" id="panel-experiments" aria-labelledby="tab-experiments" hidden="until-found">
      <div class="panel-inner">
        <section class="section-card">
          <div class="section-head">
            <h2>歷次實證實驗與實作驗證總表</h2>
            <p class="section-note">全數為離線開發驗證數據（嚴格未接觸正式 E09 Holdout）</p>
          </div>
          <div class="filter-bar">
            <button type="button" class="chip-btn exp-filter" data-filter="all" aria-pressed="true">全部</button>
            <button type="button" class="chip-btn exp-filter" data-filter="closed_reject" aria-pressed="false">已否定／未過</button>
            <button type="button" class="chip-btn exp-filter" data-filter="supported" aria-pressed="false">實證支持</button>
            <button type="button" class="chip-btn exp-filter" data-filter="inconclusive,fragile" aria-pressed="false">接近門檻／脆弱</button>
            <button type="button" class="chip-btn exp-filter" data-filter="active" aria-pressed="false">R07 待實作</button>
            <input type="search" class="search-input" id="exp-search" placeholder="關鍵字篩選（如 VMX、除息、00632R、R07…）" aria-label="搜尋實驗紀錄">
          </div>
          <div tabindex="0" role="region" aria-labelledby="exp-table-caption" class="table-wrapper">
            <table class="exp-table">
              <caption id="exp-table-caption">0050 ETF 歷次實證實驗結果、信賴區間與判定狀態（窄螢幕自動轉卡片版面）</caption>
              <thead>
                <tr>
                  <th scope="col">階段／實驗</th>
                  <th scope="col">預測目標</th>
                  <th scope="col">模型與控制組</th>
                  <th scope="col">樣本與折次</th>
                  <th scope="col">核心指標與結果</th>
                  <th scope="col">信賴區間／折次一致性</th>
                  <th scope="col">判定狀態</th>
                  <th scope="col">佐證檔案</th>
                </tr>
              </thead>
              <tbody id="exp-tbody">
                {exp_rows_html}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>

    <div role="tabpanel" id="panel-hypotheses" aria-labelledby="tab-hypotheses" hidden="until-found">
      <div class="panel-inner">
        <section class="section-card">
          <div class="section-head">
            <h2>研究假說證偽與結案帳本（Hypothesis Ledger）</h2>
            <p class="section-note">負向發現與正向發現同等保留，不隱藏失敗實驗</p>
          </div>
          <div class="filter-bar" role="group" aria-label="篩選假說狀態">
            <button type="button" class="chip-btn hyp-filter" data-filter="all" aria-pressed="true">全部假說</button>
            <button type="button" class="chip-btn hyp-filter" data-filter="closed_reject" aria-pressed="false">已否定結案</button>
            <button type="button" class="chip-btn hyp-filter" data-filter="supported" aria-pressed="false">實證支持</button>
            <button type="button" class="chip-btn hyp-filter" data-filter="inconclusive,fragile" aria-pressed="false">接近門檻／脆弱</button>
            <button type="button" class="chip-btn hyp-filter" data-filter="active,deferred" aria-pressed="false">R07 進行／延後</button>
          </div>
          <div class="hyp-grid" id="hyp-grid">
            {hyp_cards_html}
          </div>
        </section>

        <section class="section-card" aria-labelledby="bs-heading">
          <div class="accordion-bar">
            <div>
              <h2 id="bs-heading" style="margin:0;font-size:18px;">七大已診斷內生盲點與 R07 修正對照</h2>
              <p class="section-note" style="margin-top:4px;">由 2026-12-11 跨輪凍結產物唯讀稽核定位；點擊展開各盲點與修正機制</p>
            </div>
            <button type="button" class="toggle-all-btn" id="bs-toggle-all" aria-expanded="false">
              <span class="label-expand">全部展開</span>
              <span class="label-collapse">全部收合</span>
            </button>
          </div>
          <div class="accordion" id="bs-accordion">
            {bs_html}
          </div>
        </section>
      </div>
    </div>

    <div role="tabpanel" id="panel-gates" aria-labelledby="tab-gates" hidden="until-found">
      <div class="panel-inner">
        <section class="section-card">
          <div class="section-head">
            <h2>立即待 Owner 裁定：R07 實作核准關卡（R7-Q1 至 R7-Q4）</h2>
            <p class="section-note">四項全選方案 A 即依獨立審查修訂版 <code>v1.1-draft</code> 啟動離線實作</p>
          </div>
          <div class="gate-grid">
            {imm_q_html}
          </div>
        </section>

        <section class="section-card">
          <div class="section-head">
            <h2>中長期開放關卡與治理條件</h2>
            <p class="section-note">受各自獨立 Owner Gate 管制，禁止未授權跨關</p>
          </div>
          <div class="gate-grid">
            {other_q_html}
          </div>
        </section>

        <section class="section-card">
          <div class="section-head">
            <h2>步驟完成與儀表板更新紀錄（Step Update Log）</h2>
            <p class="section-note">重繪指令：<code>{esc(meta["update_command"])}</code></p>
          </div>
          <ol class="log-list">
            {log_html}
          </ol>
        </section>
      </div>
    </div>
  </div>
</main>

<footer class="foot">
  <div class="wrap">
    <span>原准入矩陣 SHA-256（未變動）：<code>{esc(meta["frozen_admission_matrix_sha256"])}</code></span>
    <span>基底提交：<code>{esc(meta["base_commit"][:12])}</code> · 資料快照 SHA-256：<code>{esc(data_sha256)}</code></span>
  </div>
</footer>

<script id="dashboard-data" type="application/json">
{safe_json}
</script>
<script>
(() => {{
  const root = document.documentElement;
  const themeBtn = document.getElementById("theme-toggle");
  const themes = ["auto", "light", "dark"];
  const themeLabels = {{ auto: "主題：自動", light: "主題：淺色", dark: "主題：深色" }};
  let themeIdx = 0;

  themeBtn.addEventListener("click", () => {{
    themeIdx = (themeIdx + 1) % themes.length;
    const mode = themes[themeIdx];
    if (mode === "auto") {{
      root.removeAttribute("data-theme");
    }} else {{
      root.setAttribute("data-theme", mode);
    }}
    themeBtn.textContent = themeLabels[mode];
  }});

  // Accessible tabs with keyboard navigation + hidden="until-found" beforematch sync
  const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
  const panels = tabs.map((tab) => document.getElementById(tab.id.replace("tab-", "panel-")));

  function selectTab(index, shouldFocus = false) {{
    tabs.forEach((tab, i) => {{
      const active = i === index;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      const panel = panels[i];
      if (active) {{
        panel.hidden = false;
        panel.tabIndex = 0;
      }} else {{
        panel.hidden = "until-found";
        panel.removeAttribute("tabindex");
      }}
    }});
    if (shouldFocus) {{
      tabs[index].focus();
      tabs[index].scrollIntoView({{ block: "nearest", inline: "nearest" }});
    }}
  }}

  tabs.forEach((tab, idx) => {{
    tab.addEventListener("click", () => selectTab(idx, false));
    tab.addEventListener("keydown", (event) => {{
      let next = null;
      if (event.key === "ArrowRight") next = (idx + 1) % tabs.length;
      else if (event.key === "ArrowLeft") next = (idx - 1 + tabs.length) % tabs.length;
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = tabs.length - 1;
      if (next !== null) {{
        event.preventDefault();
        selectTab(next, true);
      }}
    }});
  }});

  panels.forEach((panel, idx) => {{
    panel.addEventListener("beforematch", () => selectTab(idx, false));
  }});

  // Roadmap filter
  const rmButtons = Array.from(document.querySelectorAll(".roadmap-filter"));
  const rmItems = Array.from(document.querySelectorAll("#roadmap-list .timeline-item"));
  rmButtons.forEach((btn) => {{
    btn.addEventListener("click", () => {{
      rmButtons.forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
      const mode = btn.dataset.filter;
      rmItems.forEach((item) => {{
        const st = item.dataset.status;
        const show =
          mode === "all" ||
          (mode === "open" ? ["pending", "deferred", "locked"].includes(st) : st === mode);
        item.hidden = !show;
      }});
    }});
  }});

  // Experiments verdict + search filter
  const expButtons = Array.from(document.querySelectorAll(".exp-filter"));
  const expRows = Array.from(document.querySelectorAll("#exp-tbody tr"));
  const expSearch = document.getElementById("exp-search");
  let activeExpVerdict = "all";

  function applyExpFilters() {{
    const q = (expSearch.value || "").trim().toLowerCase();
    const allowed = activeExpVerdict.split(",");
    expRows.forEach((row) => {{
      const verdictOk = activeExpVerdict === "all" || allowed.includes(row.dataset.verdict);
      const textOk = !q || (row.dataset.search || "").includes(q);
      row.hidden = !(verdictOk && textOk);
    }});
  }}
  expButtons.forEach((btn) => {{
    btn.addEventListener("click", () => {{
      expButtons.forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
      activeExpVerdict = btn.dataset.filter;
      applyExpFilters();
    }});
  }});
  expSearch.addEventListener("input", applyExpFilters);

  // Hypothesis filter
  const hypButtons = Array.from(document.querySelectorAll(".hyp-filter"));
  const hypCards = Array.from(document.querySelectorAll("#hyp-grid .hyp-card"));
  hypButtons.forEach((btn) => {{
    btn.addEventListener("click", () => {{
      hypButtons.forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
      const allowed = btn.dataset.filter.split(",");
      hypCards.forEach((card) => {{
        card.hidden = !(btn.dataset.filter === "all" || allowed.includes(card.dataset.category));
      }});
    }});
  }});

  // Blind spots accordion expand/collapse all
  const acc = document.getElementById("bs-accordion");
  const toggleAll = document.getElementById("bs-toggle-all");
  const detailsList = Array.from(acc.querySelectorAll(":scope > details"));
  function syncToggleAll() {{
    toggleAll.setAttribute("aria-expanded", String(detailsList.every((d) => d.open)));
  }}
  toggleAll.addEventListener("click", () => {{
    const expand = toggleAll.getAttribute("aria-expanded") !== "true";
    detailsList.forEach((d) => {{ d.open = expand; }});
    syncToggleAll();
  }});
  acc.addEventListener("toggle", syncToggleAll, {{ capture: true }});
  syncToggleAll();

  // Client-side JSON snapshot export
  document.getElementById("export-json").addEventListener("click", () => {{
    const raw = document.getElementById("dashboard-data").textContent.trim();
    const blob = new Blob([raw + "\\n"], {{ type: "application/json;charset=utf-8" }});
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "etf-regime-lab-dashboard-data.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }});
}})();
</script>
</body>
</html>
"""


def build_dashboard(data_path=DEFAULT_DATA_PATH, output_path=DEFAULT_OUTPUT_PATH):
    raw_bytes = data_path.read_bytes()
    data = validate_data(json.loads(raw_bytes.decode("utf-8")))
    data_sha = hashlib.sha256(raw_bytes).hexdigest()
    rendered = render_html(data, data_sha)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(".html.tmp")
    tmp_path.write_text(rendered, encoding="utf-8")
    tmp_path.replace(output_path)
    return {
        "data_path": str(data_path),
        "output_path": str(output_path),
        "data_sha256": data_sha,
        "html_sha256": hashlib.sha256(rendered.encode("utf-8")).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    args = parser.parse_args()
    result = build_dashboard(args.data, args.output)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
