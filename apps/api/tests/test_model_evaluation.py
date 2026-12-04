"""Model evaluation engine verification tests (P9R-C).

Covers classification metrics (sensitivity, specificity, PPV, NPV, accuracy,
brier) and segmentation metrics (Dice, IoU). All evaluations use explicitly
synthetic data; no clinical validation is claimed.
"""

from __future__ import annotations

import pytest

from app.model_evaluation import (
    EvaluationEngine,
    EvaluationType,
    EvaluationStatus,
    ClassificationMetrics,
    SegmentationMetrics,
)


def test_classification_evaluation_perfect(tmp_path):
    engine = EvaluationEngine(synthetic_only=True)
    labels = [0, 1, 0, 1, 0, 1, 0, 1]
    probs = [0.1, 0.9, 0.2, 0.8, 0.3, 0.7, 0.4, 0.6]
    result = engine.evaluate_classification(
        model_id="mdl-test",
        dataset_registry_id="wysh.synthetic.diabetes.review.v1",
        dataset_version="1.0.0",
        dataset_sha256="sha256:" + "a" * 64,
        labels=labels,
        probabilities=probs,
        threshold=0.5,
        actor="engineer-1",
    )
    assert result.status == EvaluationStatus.COMPLETED
    assert result.evaluation_type == EvaluationType.CLASSIFICATION
    assert result.synthetic_only is True
    assert result.clinical_use_authorized is False
    m = result.classification
    assert isinstance(m, ClassificationMetrics)
    assert m.count == 8
    assert m.accuracy == 1.0
    assert m.sensitivity == 1.0
    assert m.specificity == 1.0
    assert m.ppv == 1.0
    assert m.npv == 1.0
    assert m.tp == 4 and m.tn == 4 and m.fp == 0 and m.fn == 0


def test_classification_evaluation_imperfect(tmp_path):
    engine = EvaluationEngine(synthetic_only=True)
    labels = [0, 1, 0, 1]
    probs = [0.9, 0.1, 0.9, 0.1]  # all wrong at threshold 0.5
    result = engine.evaluate_classification(
        model_id="mdl-test",
        dataset_registry_id="wysh.synthetic.diabetes.review.v1",
        dataset_version="1.0.0",
        dataset_sha256="sha256:" + "a" * 64,
        labels=labels,
        probabilities=probs,
        actor="engineer-1",
    )
    m = result.classification
    assert m.accuracy == 0.0
    assert m.sensitivity == 0.0
    assert m.specificity == 0.0
    assert m.fp == 2 and m.fn == 2


def test_classification_rejects_invalid_labels(tmp_path):
    engine = EvaluationEngine(synthetic_only=True)
    with pytest.raises(ValueError, match="binary"):
        engine.evaluate_classification(
            model_id="mdl-test",
            dataset_registry_id="wysh.synthetic.diabetes.review.v1",
            dataset_version="1.0.0",
            dataset_sha256="sha256:" + "a" * 64,
            labels=[0, 1, 2],
            probabilities=[0.1, 0.2, 0.3],
        )


def test_classification_rejects_length_mismatch(tmp_path):
    engine = EvaluationEngine(synthetic_only=True)
    with pytest.raises(ValueError, match="equal length"):
        engine.evaluate_classification(
            model_id="mdl-test",
            dataset_registry_id="wysh.synthetic.diabetes.review.v1",
            dataset_version="1.0.0",
            dataset_sha256="sha256:" + "a" * 64,
            labels=[0, 1],
            probabilities=[0.1],
        )


def test_segmentation_evaluation(tmp_path):
    engine = EvaluationEngine(synthetic_only=True)
    gts = [[[1, 0], [0, 1]], [[1, 1], [0, 0]]]
    preds = [[[1, 0], [0, 1]], [[1, 0], [0, 0]]]
    result = engine.evaluate_segmentation(
        model_id="mdl-seg",
        dataset_registry_id="wysh.synthetic.validation.v1",
        dataset_version="1.0.0",
        dataset_sha256="sha256:" + "b" * 64,
        ground_truth_masks=gts,
        predicted_masks=preds,
        actor="engineer-1",
    )
    assert result.status == EvaluationStatus.COMPLETED
    assert result.evaluation_type == EvaluationType.SEGMENTATION
    s = result.segmentation
    assert isinstance(s, SegmentationMetrics)
    assert s.count == 2
    assert 0.0 <= s.mean_dice <= 1.0
    assert 0.0 <= s.mean_iou <= 1.0


def test_segmentation_rejects_length_mismatch(tmp_path):
    engine = EvaluationEngine(synthetic_only=True)
    with pytest.raises(ValueError, match="equal length"):
        engine.evaluate_segmentation(
            model_id="mdl-seg",
            dataset_registry_id="wysh.synthetic.validation.v1",
            dataset_version="1.0.0",
            dataset_sha256="sha256:" + "b" * 64,
            ground_truth_masks=[[[1, 0], [0, 1]]],
            predicted_masks=[[[1, 0], [0, 1]], [[0, 0], [0, 0]]],
        )


def test_list_and_get_results(tmp_path):
    engine = EvaluationEngine(synthetic_only=True)
    r1 = engine.evaluate_classification(
        model_id="mdl-a",
        dataset_registry_id="wysh.synthetic.diabetes.review.v1",
        dataset_version="1.0.0",
        dataset_sha256="sha256:" + "a" * 64,
        labels=[0, 1],
        probabilities=[0.1, 0.9],
    )
    engine.evaluate_classification(
        model_id="mdl-b",
        dataset_registry_id="wysh.synthetic.diabetes.review.v1",
        dataset_version="1.0.0",
        dataset_sha256="sha256:" + "a" * 64,
        labels=[0, 1],
        probabilities=[0.2, 0.8],
    )
    all_results = engine.list_results()
    assert len(all_results) == 2
    mdl_a = engine.list_results(model_id="mdl-a")
    assert len(mdl_a) == 1
    assert mdl_a[0].evaluation_id == r1.evaluation_id
    assert engine.get(r1.evaluation_id).evaluation_id == r1.evaluation_id


def test_get_missing_result_raises(tmp_path):
    engine = EvaluationEngine(synthetic_only=True)
    with pytest.raises(KeyError):
        engine.get("ev_missing")
