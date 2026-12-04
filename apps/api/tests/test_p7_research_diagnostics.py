"""Regression coverage for research-only evaluation diagnostics."""
import pytest

from app.research_evaluation import (
    auprc, bootstrap_ci, reliability_report, research_abstention, subgroup_evaluation,
    fit_research_calibrator, apply_research_calibrator,
)


def test_tied_average_precision_is_order_invariant():
    labels = [0, 1] * 20
    probabilities = [0.5] * 40
    assert auprc(labels, probabilities).value == pytest.approx(0.5)
    assert auprc(labels[::-1], probabilities).value == pytest.approx(0.5)


def test_reliability_and_failure_counts():
    report = reliability_report([0, 1, 1, 0], [0.1, 0.9, 0.2, 0.8])
    assert report["confusion"] == {"tp": 1, "tn": 1, "fp": 1, "fn": 1}
    assert report["ece"] == pytest.approx(0.45)
    assert report["clinical_use_authorized"] is False
    with pytest.raises(ValueError):
        reliability_report([1], [float("nan")])


def test_abstention_reports_coverage_and_selective_error():
    report = research_abstention([([0], 0.9, 1), ([9], 0.9, 1), ([0], 0.5, 0)], [0], [1])
    assert report["ood_flagged"] == 1
    assert report["ambiguous"] == 1
    assert report["coverage"] == pytest.approx(1 / 3)
    assert report["selective_error"] == 0
    assert report["clinical_use_authorized"] is False


def test_invalid_evaluation_alignment():
    assert bootstrap_ci([0, 1] * 20, [0.5])["status"] == "INVALID_DATA"
    assert subgroup_evaluation([], [1], [0.5], "group")["status"] == "INVALID_DATA"


def test_calibration_fit_and_frozen_application():
    labels = [0, 1] * 60
    probabilities = [0.3, 0.7] * 60
    fitted = fit_research_calibrator(labels, probabilities)
    assert fitted["status"] == "RESEARCH_FITTED"
    assert fitted["clinical_use_authorized"] is False
    calibrated = apply_research_calibrator(probabilities, fitted)
    assert sum((p-y)**2 for p, y in zip(calibrated, labels)) < sum((p-y)**2 for p, y in zip(probabilities, labels))
    assert fit_research_calibrator([0, 1], [0.3, 0.7])["status"] == "INSUFFICIENT_SAMPLE"
    with pytest.raises(ValueError):
        apply_research_calibrator([float("nan")], fitted)
