import json
import os
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from scripts.m1a_inputs import Action, Bar
from scripts.m1a_ledger import signals
from scripts.m2_features import Settings, feature_rows, load_panel, point_in_time_panel
from scripts.m3a import simulation_config
from scripts.m3b import CSV_FIELDS, decision_for, evaluate_fold, policies
from scripts.m3b_model import CLASSES, classify, fit, scaler, softmax
from scripts.m3b_policy import SCENARIOS, execute, performance, scenario_config
from scripts.m3b_validation import (
    classification,
    fixed_class,
    forward_rows,
    paired_bootstrap,
    percentile,
    probability_diagnostics,
    select_rows,
    training_reason,
)

ROOT = Path(__file__).resolve().parents[1]
LAB = Path(os.environ.get("ETF_LAB_ROOT", ROOT.parent))
M2_FIXTURE = LAB / "datasets/dev/m2-v2"


@pytest.fixture
def oracle():
    return json.loads((LAB / "datasets/dev/m3b-v1/oracle.json").read_text())


def dates(n):
    return [date(2026, 1, 5) + timedelta(days=i) for i in range(n)]


def synthetic_rows(calendar):
    return [
        {
            "symbol": "0050",
            "signal_at": d,
            "feature_available_at": d,
            "score": Fraction((i % 3 - 1) * 3, 100),
            "label": CLASSES[i % 3] if i + 5 < len(calendar) else None,
            "confirmed_at": calendar[i + 5] if i + 5 < len(calendar) else None,
            "label_available_through": calendar[i + 5]
            if i + 5 < len(calendar)
            else None,
        }
        for i, d in enumerate(calendar)
    ]


def test_frozen_fold_gap_and_balanced_accuracy_oracle(oracle):
    fold = oracle["fold"]
    for gap in (0, 5):
        assert [
            i
            for i, confirmed in fold["candidates"]
            if training_reason(i, confirmed, fold["validation_start"], gap) is None
        ] == fold[f"eligible_gap_{gap}"]
    case = oracle["balanced_accuracy_case"]
    accuracy, counts = classification(case["truth"], case["predicted"])
    assert accuracy == pytest.approx(float(Fraction(case["expected"])))
    assert all(row["actual"] == 2 for row in counts.values())
    assert classification(["BULL"], ["BULL"])[0] is None


def test_frozen_scaler_ties_and_zero_variance(oracle):
    case = oracle["training_only_scaler"]
    assert scaler(case["train"])[:2] == (
        case["train_mean"],
        case["train_population_variance"],
    )
    result = fit(case["train"], ["BEAR", "BEAR", "FLAT", "BULL", "BULL"])
    assert result.status == "converged"
    assert (
        result.center == case["train_mean"]
        and result.variance == case["train_population_variance"]
    )
    assert sum(result.probabilities(case["validation"][0])) == pytest.approx(1)
    assert result == fit(case["train"], ["BEAR", "BEAR", "FLAT", "BULL", "BULL"])
    assert scaler([4, 4, 4]) == (4, 0, 1)
    tie = oracle["equal_logits"]
    assert CLASSES == tuple(tie["priority"])
    assert softmax((1000, 1000, 1000)) == tuple(
        float(Fraction(p)) for p in tie["probabilities"]
    )
    assert classify(softmax((1000, 1000, 1000))) == tie["expected"]
    assert classify((0.5 - 5e-13, 0, 0.5)) == "FLAT"
    assert classify((0.5 - 2e-12, 0, 0.5)) == "BULL"


def test_regularization_convergence_and_missing_train_class():
    samples, labels = [-2, -1, 0, 1, 2], ["BEAR", "BEAR", "FLAT", "BULL", "BULL"]
    model = fit(samples, labels)
    assert model.status == "converged" and model.max_gradient <= 1e-7
    assert classify(model.probabilities(-2)) == "BEAR"
    assert classify(model.probabilities(2)) == "BULL"
    assert model.objective < 1.0986122886681098
    assert fit(samples, ["FLAT"] * len(samples)).status == "missing_train_class"
    stalled = fit(samples, labels, max_updates=0)
    assert stalled.status == "not_converged"
    assert stalled.weights == stalled.intercepts == (0.0, 0.0, 0.0)
    with pytest.raises(ValueError, match="not_converged"):
        stalled.probabilities(0)


def test_label_window_contiguity_and_point_in_time_split():
    settings = Settings.parse(
        json.loads((ROOT / "config/m2/synthetic.json").read_text())
    )
    calendar, bars, actions = load_panel(M2_FIXTURE, settings)
    symbol = "SYN-GAP"
    panel = list(point_in_time_panel(symbol, calendar, bars, actions))
    features = list(feature_rows(symbol, calendar, panel, settings))
    rows = list(forward_rows(features))
    assert rows[5]["score"] == 0
    split = next(i for i, d in enumerate(calendar) if (symbol, d, "split") in actions)
    assert rows[split]["score"] == 0
    assert rows[14]["label"] is None and rows[15]["label"] == "FLAT"
    assert (
        rows[15]["confirmed_at"] == rows[15]["label_available_through"] == calendar[20]
    )
    gap = panel.index(None)
    assert rows[gap - 5]["unknown_reason"] == "gap_to_confirmation"
    assert all(row["score"] is None for row in rows[gap : gap + 6])
    assert all(row["label"] is None for row in rows[-5:])
    for cutoff in range(len(calendar)):
        subset = list(forward_rows(features[: cutoff + 1]))
        assert [r["score"] for r in subset] == [r["score"] for r in rows[: cutoff + 1]]
        assert [r for r in subset if r["label"]] == [
            r
            for r in rows
            if r["label"] and r["label_available_through"] <= calendar[cutoff]
        ]
    for boundary in (Fraction(-1, 50), Fraction(1, 50)):
        assert fixed_class(boundary, inclusive=False) == "FLAT"
        assert fixed_class(boundary, inclusive=True) != "FLAT"


def test_fold_causality_and_matched_validation_rows():
    calendar = dates(50)
    rows = synthetic_rows(calendar)
    fold = {
        "id": 1,
        "train_start": calendar[0],
        "validation_start": calendar[27],
        "validation_end": calendar[40],
    }
    values = {"min_train_per_class": 1, "min_validation_per_class": 1}
    evidence = {key: [] for key in CSV_FIELDS}
    before, fit_before, _, pairs = evaluate_fold(
        rows, calendar, fold, 0, values, evidence
    )
    assert before["eligible"] and len(pairs) == 9
    stricter = {key: [] for key in CSV_FIELDS}
    _, _, _, _ = evaluate_fold(rows, calendar, fold, 5, values, stricter)
    assert [row["signal_at"] for row in evidence["predictions.csv"]] == [
        row["signal_at"] for row in stricter["predictions.csv"]
    ]
    assert "purge_gap" in [row["status"] for row in stricter["fold-evidence.csv"]]
    changed = [
        row | {"score": 1000, "label": "FLAT"} if 27 <= i <= 35 else row
        for i, row in enumerate(rows)
    ]
    after, fit_after, _, _ = evaluate_fold(
        changed, calendar, fold, 0, values, {key: [] for key in CSV_FIELDS}
    )
    assert fit_before == fit_after
    assert before["eligible"] and after["reason"] == "insufficient_validation_classes"
    bad = rows.copy()
    bad[0] = bad[0] | {"feature_available_at": calendar[1]}
    bad[1] = bad[1] | {"label_available_through": calendar[1]}
    _, rows_out = select_rows(bad, calendar, (0, 27, 41), 0)
    assert [row["status"] for row in rows_out[:2]] == [
        "late_or_invalid_feature",
        "invalid_availability",
    ]
    assert (
        Counter(row["status"] for row in rows_out)["validation_label_after_fold"] == 5
    )


def test_execution_counts_eligible_opens_and_replaces_pending_target():
    calendar = dates(7)
    values = {
        "starting_cash": 1000,
        "commission_per_fill": 20,
        "slippage": "0.001",
        "b2_sma_window": 5,
    }
    config = simulation_config(values, "0050")
    bars = {
        ("0050", d): Bar(Decimal(10), Decimal(10), i != 1)
        for i, d in enumerate(calendar)
    }
    targets = [True, True, True, False, False, False, False]
    for scenario, expected in (("zero", [2, 4]), ("extra_delay", [3, 5])):
        costs, delay = scenario_config(config, scenario)
        rows, fills = execute(calendar, targets, bars, {}, costs, "rule", delay)
        assert [fill["date"] for fill in fills] == [
            calendar[i].isoformat() for i in expected
        ]
        assert all(fill["eligible_opens"] == delay for fill in fills)
        assert not rows[0]["shares"]
        assert performance(rows, fills, costs.starting_cash)["net_return"] <= 0
    _, canceled = execute(
        calendar,
        [True, True, False, False, False, False, False],
        bars,
        {},
        config,
        "rule",
        2,
    )
    assert canceled == []


def test_paired_bootstrap_probability_diagnostics_and_rejection():
    assert percentile([0, 2, 4, 6], 0.25) == 1.5
    paired = [(name, "FLAT", name) for name in CLASSES] * 10
    first = paired_bootstrap([paired])
    assert first == paired_bootstrap([paired])
    assert first["valid_draws"] == 2000
    assert first["lower_95"] == first["upper_95"] == pytest.approx(2 / 3)
    absent = paired_bootstrap([[("BULL", "FLAT", "BULL")] * 20])
    assert (
        absent["valid_draws"] == 0 and absent["reason"] == "fewer_than_1000_valid_draws"
    )
    brier, bins = probability_diagnostics(["FLAT", "BEAR"], [(1, 0, 0), (0, 0, 1)])
    assert brier == 1 and bins[-1]["accuracy"] == 0.5


def test_decision_gates_and_cost_reversal():
    folds = [
        {
            "fold": i,
            "eligible": True,
            "balanced_accuracy_exact": {"rule": "0.68", "logistic": "0.70"},
        }
        for i in range(3)
    ]
    uncertainty = {"reason": None, "lower_95": 0.01}
    economics = [
        {
            "fold": i,
            "scenario": scenario,
            "strategy": method,
            "net_return": Decimal("0.05") if method == "logistic" else Decimal("0.03"),
            "max_drawdown": Decimal("0.01"),
        }
        for i in range(3)
        for scenario in SCENARIOS
        for method in ("rule", "logistic")
    ]
    assert (
        decision_for("historical", folds, uncertainty, economics)["decision"]
        == "upgrade"
    )
    assert (
        decision_for("synthetic", folds, uncertainty, economics)["decision"]
        == "inconclusive"
    )
    for row in economics:
        if row["strategy"] == "logistic" and row["scenario"] == "extra_delay":
            row["net_return"] = Decimal("0.02")
    decision = decision_for("historical", folds, uncertainty, economics)
    assert decision["decision"] == "retain_rule"
    assert decision["failed_gates"] == ["extra_delay_net_gain_reversal"]


def test_shared_economic_window_and_b2_uses_warmed_sma_from_cash():
    calendar = dates(22)
    config = simulation_config(
        {
            "starting_cash": 1000,
            "commission_per_fill": 20,
            "slippage": "0.001",
            "b2_sma_window": 5,
        },
        "0050",
    )
    bars = {
        ("0050", session): Bar(Decimal(i + 10), Decimal(i + 10), True)
        for i, session in enumerate(calendar)
    }
    sma = list(signals(calendar, bars, {}, config))
    assert sma[:5] == [0, 0, 0, 0, 1]
    outputs = {name: [] for name in CSV_FIELDS}
    results = policies(
        calendar,
        bars,
        {},
        config,
        synthetic_rows(calendar),
        sma,
        (0, 5, 20),
        None,
        {"symbol": "0050", "fold": 1, "gap": 0},
        outputs,
    )
    assert {r["start"] for r in results} == {calendar[5]}
    assert {r["end"] for r in results} == {calendar[14]}
    assert {r["sessions"] for r in results} == {10}
    assert {r["starting_cash"] for r in results} == {Decimal(1000)}
    assert [
        row["date"]
        for row in outputs["policy-fills.csv"]
        if row["strategy"] == "B2" and row["scenario"] == "zero"
    ] == [calendar[6].isoformat()]


def test_dividend_without_payment_time_cannot_fund_payment_day_open():
    calendar = dates(4)
    config = simulation_config(
        {
            "starting_cash": 1000,
            "commission_per_fill": 0,
            "slippage": "0",
            "b2_sma_window": 5,
        },
        "0050",
    )
    bars = {("0050", day): Bar(Decimal(10), Decimal(10), True) for day in calendar}
    actions = {
        ("0050", calendar[2], "dividend"): Action(
            "0050", "dividend", calendar[2], calendar[3], Decimal(1)
        )
    }
    rows, fills = execute(
        calendar, [True, False, True, True], bars, actions, config, "rule", 1
    )
    assert [fill["quantity"] for fill in fills] == [100, 100, 100]
    assert rows[-1]["dividend_paid"] == 100
    assert rows[-1]["cash"] == 100


def test_drawdown_gate_uses_largest_within_fold_increase():
    folds = [
        {
            "fold": i,
            "eligible": True,
            "balanced_accuracy_exact": {"rule": "0.50", "logistic": "0.60"},
        }
        for i in range(3)
    ]
    economics = [
        {
            "fold": i,
            "scenario": scenario,
            "strategy": method,
            "net_return": Decimal("0.05" if method == "logistic" else "0.03"),
            "max_drawdown": Decimal(
                "0.12" if i == 1 else "0.10" if method == "logistic" else "0.06"
            ),
        }
        for i in range(3)
        for scenario in SCENARIOS
        for method in ("rule", "logistic")
    ]
    decision = decision_for(
        "historical", folds, {"reason": None, "lower_95": 0.01}, economics
    )
    assert decision["failed_gates"] == ["base_cost_drawdown_increase_above_2pp"]
    assert decision["cost_sensitivity"]["base"][
        "worst_fold_drawdown_increase"
    ] == Decimal("0.04")
