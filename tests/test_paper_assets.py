"""Tests for deterministic paper figure generation, HTML compilation, and audit."""

from __future__ import annotations

import ast
import hashlib
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts import build_paper_assets as bpa


def test_build_paper_assets_ast_zero_network():
    bpa.check_ast_zero_network()
    tree = ast.parse(Path(bpa.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= {
        "__future__",
        "argparse",
        "ast",
        "csv",
        "gzip",
        "hashlib",
        "html",
        "json",
        "math",
        "pathlib",
        "re",
        "xml",
    }


def test_paper_files_and_svg_xml_integrity():
    assert bpa.MANUSCRIPT_MD.exists()
    assert bpa.REFERENCES_BIB.exists()
    assert bpa.MANUSCRIPT_HTML.exists()
    expected_figs = [
        "fig1_research_architecture.svg",
        "fig2_confirmatory_forest.svg",
        "fig3_volatility_dynamics_txo.svg",
        "fig4_r07b_equity_dd.svg",
        "fig5_r07b_annual_plateau.svg",
        "fig6_r08_oos_2025_2026.svg",
    ]
    for fn in expected_figs:
        fp = bpa.FIGURES_DIR / fn
        assert fp.exists(), f"Missing {fp}"
        text = fp.read_text(encoding="utf-8")
        assert "/Users/" not in text
        root = ET.fromstring(text)
        assert root.tag.endswith("svg")


def test_paper_html_self_contained_and_clean():
    html_text = bpa.MANUSCRIPT_HTML.read_text(encoding="utf-8")
    assert "/Users/" not in html_text
    body_no_svg = re.sub(r"<svg.*?</svg>", "", html_text, flags=re.DOTALL)
    assert not re.search(
        r"<(script|link|img)[^>]+https?://", body_no_svg, flags=re.IGNORECASE
    )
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
        assert leaked not in body_no_svg
    assert re.findall(r"\\[A-Za-z]+", body_no_svg) == []
    assert "$" not in body_no_svg.split("<body>", 1)[1]
    assert "CRE_DEVELOPMENT_ONLY" in html_text
    assert "E09" in html_text


def test_bibtex_citation_closure():
    md_text = bpa.MANUSCRIPT_MD.read_text(encoding="utf-8")
    bib = bpa.parse_bibtex(bpa.REFERENCES_BIB)
    cited = set(re.findall(r"@([A-Za-z0-9_]+)", md_text))
    assert cited == set(bib.keys())
    assert len(bib) == 31
    for key, entry in bib.items():
        has_id = "doi" in entry or "url" in entry or "isbn" in entry
        has_book_chapter = (
            entry.get("_type") == "incollection"
            and "booktitle" in entry
            and "pages" in entry
        )
        assert has_id or has_book_chapter, f"Missing identifier for {key}"


def test_deterministic_html_and_svg_replay(tmp_path):
    out_html = tmp_path / "manuscript.html"
    compiled = bpa.compile_manuscript_html(
        bpa.MANUSCRIPT_MD, bpa.REFERENCES_BIB, out_html
    )
    assert (
        hashlib.sha256(compiled.encode("utf-8")).hexdigest()
        == hashlib.sha256(bpa.MANUSCRIPT_HTML.read_bytes()).hexdigest()
    )

    if (bpa.OUTPUT_DIR / "r08-oos-freeze").exists():
        svg1_a = bpa.build_fig1_architecture()
        svg1_b = bpa.build_fig1_architecture()
        assert svg1_a == svg1_b
        assert svg1_a == (bpa.FIGURES_DIR / "fig1_research_architecture.svg").read_text(
            encoding="utf-8"
        )


def test_automated_paper_numerical_audit():
    has_frozen = (bpa.OUTPUT_DIR / "r08-oos-freeze").exists()
    res = bpa.audit_paper(strict_output=has_frozen)
    assert res["status"] == "PASS", f"Audit errors: {res['errors']}"
    assert res["errors"] == []
    if has_frozen:
        assert res["checked_numbers"] >= 50
