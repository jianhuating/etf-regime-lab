"""Tests for the offline research progress & direction dashboard."""

import hashlib
import json
import re

import pytest

from scripts.render_dashboard import (
    DEFAULT_DATA_PATH,
    DEFAULT_OUTPUT_PATH,
    FROZEN_MATRIX_PATH,
    build_dashboard,
    validate_data,
)


def test_dashboard_data_invariants():
    data = json.loads(DEFAULT_DATA_PATH.read_text(encoding="utf-8"))
    validate_data(data)
    meta = data["meta"]
    assert meta["evidence_tier"] == "CRE_DEVELOPMENT_ONLY"
    assert meta["strict_pit_new"] == 0
    assert meta["e09_holdout_untouched"] is True
    assert isinstance(meta["r06b_authorized"], bool)
    expected_sha = hashlib.sha256(FROZEN_MATRIX_PATH.read_bytes()).hexdigest()
    assert meta["frozen_admission_matrix_sha256"] == expected_sha
    gate_ids = {q["id"] for q in data["open_questions"]}
    assert "GATE-PIT-E09" in gate_ids
    assert any(q["priority"] == "immediate" for q in data["open_questions"])


def test_dashboard_deterministic_and_synced(tmp_path):
    out_a = tmp_path / "dash-a.html"
    out_b = tmp_path / "dash-b.html"
    res_a = build_dashboard(DEFAULT_DATA_PATH, out_a)
    res_b = build_dashboard(DEFAULT_DATA_PATH, out_b)
    assert res_a["html_sha256"] == res_b["html_sha256"]
    assert out_a.read_bytes() == out_b.read_bytes()
    assert DEFAULT_OUTPUT_PATH.read_bytes() == out_a.read_bytes()


def test_dashboard_security_and_accessibility_contract():
    html_text = DEFAULT_OUTPUT_PATH.read_text(encoding="utf-8")
    assert "default-src 'none'" in html_text
    assert 'name="color-scheme" content="light dark"' in html_text
    assert 'role="tablist"' in html_text
    assert 'hidden="until-found"' in html_text
    assert "CRE_DEVELOPMENT_ONLY" in html_text
    assert "LOCKED · UNTOUCHED" in html_text
    assert "http://" not in html_text
    assert "https://" not in html_text


def test_validate_data_rejects_missing_keys():
    with pytest.raises(ValueError, match="missing required keys"):
        validate_data({"schema_version": 1})


def test_dashboard_filters_hide_elements_and_cover_all_hypothesis_categories():
    html_text = DEFAULT_OUTPUT_PATH.read_text(encoding="utf-8")
    assert (
        '[hidden]:not([hidden="until-found" i]) { display: none !important; }'
        in html_text
    )

    data = json.loads(DEFAULT_DATA_PATH.read_text(encoding="utf-8"))
    filter_values = re.findall(
        r'class="chip-btn hyp-filter"[^>]*data-filter="([^"]+)"', html_text
    )
    covered = set()
    for val in filter_values:
        if val != "all":
            covered.update(val.split(","))
    categories = {item["category"] for item in data["hypotheses"]}
    assert categories <= covered
