"""Unified model evaluation engine (P9R-C).

Computes classification and segmentation metrics from model outputs and
ground-truth labels. Synthetic-only: explicitly identified, never represented
as clinical validation. All metrics are deterministic and dependency-free.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum


class EvaluationType(str, Enum):
    CLASSIFICATION = "classification"
    SEGMENTATION = "segmentation"


class EvaluationStatus(str, Enum):
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True)
class ClassificationMetrics:
    count: int
    accuracy: float
    brier: float
    positive_count: int
    negative_count: int
    sensitivity: float | None
    specificity: float | None
    ppv: float | None
    npv: float | None
    tp: int
    tn: int
    fp: int
    fn: int


@dataclass(frozen=True)
class SegmentationMetrics:
    count: int
    mean_dice: float
    mean_iou: float
    dice_scores: list[float]
    iou_scores: list[float]


@dataclass(frozen=True)
class EvaluationResult:
    evaluation_id: str
    model_id: str
    evaluation_type: EvaluationType
    status: EvaluationStatus
    dataset_registry_id: str
    dataset_version: str
    dataset_sha256: str
    classification: ClassificationMetrics | None = None
    segmentation: SegmentationMetrics | None = None
    synthetic_only: bool = True
    clinical_use_authorized: bool = False
    created_at: str = ""
    error: str | None = None


class EvaluationEngine:
    """Deterministic evaluation engine for registered models."""

    def __init__(self, *, synthetic_only: bool = True) -> None:
        self._synthetic_only = synthetic_only
        self._results: dict[str, EvaluationResult] = {}

    def list_results(self, *, model_id: str | None = None) -> list[EvaluationResult]:
        results = list(self._results.values())
        if model_id is not None:
            results = [r for r in results if r.model_id == model_id]
        return sorted(results, key=lambda r: r.created_at, reverse=True)

    def get(self, evaluation_id: str) -> EvaluationResult:
        try:
            return self._results[evaluation_id]
        except KeyError as exc:
            raise KeyError(f"evaluation {evaluation_id} not found") from exc

    def evaluate_classification(
        self,
        *,
        model_id: str,
        dataset_registry_id: str,
        dataset_version: str,
        dataset_sha256: str,
        labels: list[int],
        probabilities: list[float],
        threshold: float = 0.5,
        actor: str | None = None,
    ) -> EvaluationResult:
        if len(labels) != len(probabilities) or not labels:
            raise ValueError("labels and probabilities must be non-empty and equal length")
        if any(label not in {0, 1} for label in labels):
            raise ValueError("labels must be binary (0/1)")
        if any(p < 0.0 or p > 1.0 for p in probabilities):
            raise ValueError("probabilities must be in [0, 1]")

        evaluation_id = f"ev_{hashlib.sha256(json.dumps({'model': model_id, 'dataset': dataset_registry_id, 'n': len(labels)}).encode()).hexdigest()[:12]}"
        metrics = _classification_metrics(labels, probabilities, threshold)
        result = EvaluationResult(
            evaluation_id=evaluation_id,
            model_id=model_id,
            evaluation_type=EvaluationType.CLASSIFICATION,
            status=EvaluationStatus.COMPLETED,
            dataset_registry_id=dataset_registry_id,
            dataset_version=dataset_version,
            dataset_sha256=dataset_sha256,
            classification=metrics,
            synthetic_only=self._synthetic_only,
            clinical_use_authorized=False,
            created_at=_now(),
        )
        self._results[evaluation_id] = result
        return result

    def evaluate_segmentation(
        self,
        *,
        model_id: str,
        dataset_registry_id: str,
        dataset_version: str,
        dataset_sha256: str,
        ground_truth_masks: list[list[list[int]]],
        predicted_masks: list[list[list[int]]],
        actor: str | None = None,
    ) -> EvaluationResult:
        if len(ground_truth_masks) != len(predicted_masks) or not ground_truth_masks:
            raise ValueError("masks must be non-empty and equal length")
        dice_scores: list[float] = []
        iou_scores: list[float] = []
        for gt, pred in zip(ground_truth_masks, predicted_masks):
            dice_scores.append(_dice(gt, pred))
            iou_scores.append(_iou(gt, pred))
        mean_dice = sum(dice_scores) / len(dice_scores)
        mean_iou = sum(iou_scores) / len(iou_scores)
        evaluation_id = f"ev_{hashlib.sha256(json.dumps({'model': model_id, 'dataset': dataset_registry_id, 'n': len(ground_truth_masks)}).encode()).hexdigest()[:12]}"
        result = EvaluationResult(
            evaluation_id=evaluation_id,
            model_id=model_id,
            evaluation_type=EvaluationType.SEGMENTATION,
            status=EvaluationStatus.COMPLETED,
            dataset_registry_id=dataset_registry_id,
            dataset_version=dataset_version,
            dataset_sha256=dataset_sha256,
            segmentation=SegmentationMetrics(
                count=len(ground_truth_masks),
                mean_dice=mean_dice,
                mean_iou=mean_iou,
                dice_scores=dice_scores,
                iou_scores=iou_scores,
            ),
            synthetic_only=self._synthetic_only,
            clinical_use_authorized=False,
            created_at=_now(),
        )
        self._results[evaluation_id] = result
        return result


def _classification_metrics(
    labels: list[int], probabilities: list[float], threshold: float
) -> ClassificationMetrics:
    predictions = [1 if p >= threshold else 0 for p in probabilities]
    n = len(labels)
    tp = sum(1 for label, p in zip(labels, predictions) if label == 1 and p == 1)
    tn = sum(1 for label, p in zip(labels, predictions) if label == 0 and p == 0)
    fp = sum(1 for label, p in zip(labels, predictions) if label == 0 and p == 1)
    fn = sum(1 for label, p in zip(labels, predictions) if label == 1 and p == 0)
    accuracy = (tp + tn) / n if n else 0.0
    brier = sum((p - label) ** 2 for p, label in zip(probabilities, labels)) / n if n else 0.0
    positives = sum(labels)
    negatives = n - positives
    sensitivity = tp / positives if positives else None
    specificity = tn / negatives if negatives else None
    ppv = tp / (tp + fp) if (tp + fp) else None
    npv = tn / (tn + fn) if (tn + fn) else None
    return ClassificationMetrics(
        count=n,
        accuracy=round(accuracy, 6),
        brier=round(brier, 6),
        positive_count=positives,
        negative_count=negatives,
        sensitivity=round(sensitivity, 6) if sensitivity is not None else None,
        specificity=round(specificity, 6) if specificity is not None else None,
        ppv=round(ppv, 6) if ppv is not None else None,
        npv=round(npv, 6) if npv is not None else None,
        tp=tp,
        tn=tn,
        fp=fp,
        fn=fn,
    )


def _dice(ground_truth: list[list[int]], predicted: list[list[int]]) -> float:
    intersection = 0
    union = 0
    for row_gt, row_pred in zip(ground_truth, predicted):
        for a, b in zip(row_gt, row_pred):
            if a == 1 and b == 1:
                intersection += 1
            if a == 1 or b == 1:
                union += 1
    if union == 0:
        return 1.0
    return 2.0 * intersection / (intersection + union)


def _iou(ground_truth: list[list[int]], predicted: list[list[int]]) -> float:
    intersection = 0
    union = 0
    for row_gt, row_pred in zip(ground_truth, predicted):
        for a, b in zip(row_gt, row_pred):
            if a == 1 and b == 1:
                intersection += 1
            if a == 1 or b == 1:
                union += 1
    if union == 0:
        return 1.0
    return intersection / union


def _now() -> str:
    import datetime

    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
