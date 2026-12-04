"""Large synthetic statistical stress tests; no clinical evidence."""
from random import Random
from math import exp

import pytest

from app.research_evaluation import (
    fit_research_calibrator, apply_research_calibrator, reliability_report,
    research_abstention, subgroup_evaluation, auroc,
)


@pytest.mark.parametrize("seed", [20261204, 20261205, 20261206])
def test_large_independent_calibration_cohorts(seed):
    rng = Random(seed)
    def cohort():
        probabilities, labels = [], []
        for _ in range(2000):
            latent = rng.uniform(-2, 2)
            truth = 1 / (1 + exp(-latent))
            probabilities.append(1 / (1 + exp(-3 * latent)))
            labels.append(int(rng.random() < truth))
        return labels, probabilities
    validation_labels, validation_predictions = cohort()
    test_labels, test_predictions = cohort()
    fitted = fit_research_calibrator(validation_labels, validation_predictions)
    assert fitted["status"] == "RESEARCH_FITTED"
    calibrated = apply_research_calibrator(test_predictions, fitted)
    raw = sum((p-y)**2 for p, y in zip(test_predictions, test_labels))
    adjusted = sum((p-y)**2 for p, y in zip(calibrated, test_labels))
    assert adjusted < raw
    assert reliability_report(test_labels, calibrated)["ece"] < reliability_report(test_labels, test_predictions)["ece"]


def test_shift_and_imbalance_stress():
    rows = [([0.0], 0.9, 1)] * 800 + [([8.0], 0.9, 0)] * 100 + [([0.0], 0.5, 0)] * 100
    report = research_abstention(rows, [0.0], [1.0])
    assert report["coverage"] == pytest.approx(0.8)
    assert report["selective_error"] == 0
    assert report["ood_flagged"] == 100
    assert report["ambiguous"] == 100
    groups = subgroup_evaluation([{"group": "major"}] * 100 + [{"group": "minor"}] * 2,
                                 [0, 1] * 51, [0.2, 0.8] * 51, "group", minimum_n=30)
    assert groups["minor"]["status"] == "INSUFFICIENT_SAMPLE"
    with pytest.raises(ValueError):
        research_abstention([([float("nan")], 0.9, 1)], [0.0], [1.0])


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_rank_auroc_matches_pairwise_reference(seed):
    rng = Random(seed)
    labels = [0, 1] * 100
    probabilities = [rng.randrange(11) / 10 for _ in labels]
    positive = [p for y, p in zip(labels, probabilities) if y]
    negative = [p for y, p in zip(labels, probabilities) if not y]
    expected = sum((p > n) + 0.5 * (p == n) for p in positive for n in negative) / (len(positive) * len(negative))
    assert auroc(labels, probabilities).value == pytest.approx(expected)
    assert auroc(labels[::-1], probabilities[::-1]).value == pytest.approx(expected)
