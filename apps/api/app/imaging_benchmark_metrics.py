"""Dependency-free research metrics for externally supplied, *approved* model outputs.

These functions never train a model or independently verify the labels.
The calling evaluation runner owns dataset governance and patient-level splits.
"""
from __future__ import annotations
from math import dist, isfinite

def dice_score(reference_voxels: set[int], predicted_voxels: set[int]) -> float:
    if not all(isinstance(i, int) and i >= 0 for i in reference_voxels | predicted_voxels):
        raise ValueError("Invalid nonnegative voxel indices")
    if not reference_voxels and not predicted_voxels:
        return 1.0
    return 2.0 * len(reference_voxels & predicted_voxels) / (len(reference_voxels) + len(predicted_voxels))

def target_registration_error_mm(pairs: list[tuple[tuple[float, float, float], tuple[float, float, float]]]) -> float:
    if not pairs:
        raise ValueError("No registered landmark pairs")
    errors = []
    for expected, observed in pairs:
        if len(expected) != 3 or len(observed) != 3 or not all(isfinite(v) for v in (*expected,*observed)):
            raise ValueError("Invalid landmark coordinates")
        errors.append(dist(expected,observed))
    return sum(errors)/len(errors)

def diameter_mae_mm(pairs: list[tuple[float, float]]) -> float:
    if not pairs or any(not all(isfinite(v) and v >= 0 for v in pair) for pair in pairs):
        raise ValueError("Missing or invalid diameter pairs")
    return sum(abs(reference - predicted) for reference, predicted in pairs) / len(pairs)

def response_agreement(pairs: list[tuple[str,str]]) -> dict:
    if not pairs:
        raise ValueError("Missing independent reference responses")
    classes = {"CR","PR","SD","PD","NE"}
    if any(reference not in classes or predicted not in classes for reference,predicted in pairs):
        raise ValueError("Invalid response category")
    return {"n": len(pairs),
            "agreement": sum(a == b for a, b in pairs) / len(pairs),
            "missed_pd": sum(a == "PD" and b != "PD" for a, b in pairs),
            "false_pd": sum(a != "PD" and b == "PD" for a, b in pairs),
            "clinical_use_authorized": False}

def segmentation_calibration_note() -> dict:
    return {"hd95_status":"NOT_COMPUTED",
            "reason":"Requires 3D physical-space surface distance implementation and DICOM geometry QA",
            "clinical_use_authorized":False}
