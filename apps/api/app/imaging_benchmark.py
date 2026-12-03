"""Deterministic imaging benchmark evaluator. Synthetic fixtures only.

Do not report these statistics as clinical model performance.
"""
from __future__ import annotations
from hashlib import sha256
from math import isfinite
import json

def evaluate_detection(cases: list[dict]) -> dict:
    if not cases:
        raise ValueError("Empty benchmark")
    tp = fp = fn = 0
    groups = set()
    for case in cases:
        if case.get("synthetic") is not True or not str(case.get("patient_id", "")).startswith("synthetic-"):
            raise ValueError("Only synthetic benchmark cases allowed")
        group = case["patient_id"]
        if group in groups:
            raise ValueError("Duplicate patient benchmark group")
        groups.add(group)
        truth, predictions = case["truth_ids"], case["predicted_ids"]
        if not isinstance(truth, list) or not isinstance(predictions, list) or (
            len(truth) != len(set(truth)) or len(predictions) != len(set(predictions))
        ) or not all(isinstance(s,str) and s for s in truth+predictions):
            raise ValueError("Invalid lesion identifiers")
        a, b = set(truth), set(predictions)
        tp += len(a & b)
        fp += len(b - a)
        fn += len(a - b)
    precision = tp/(tp+fp) if tp+fp else 0.
    recall = tp/(tp+fn) if tp+fn else 0.
    return {"schema_version":"imaging-detection-benchmark-v1",
            "tp":tp,"fp":fp,"fn":fn,"precision":precision,"sensitivity":recall,
            "f1":2*precision*recall/(precision+recall) if precision+recall else 0.,
            "false_positives_per_scan":fp/len(cases),
            "n_cases":len(cases), "synthetic_only":True,
            "clinical_use_authorized":False,"evidence_level":"ENGINEERING_FIXTURE_ONLY",
            "input_hash":sha256(json.dumps(cases,sort_keys=True).encode()).hexdigest()}

def validation_gate(manifest: dict) -> dict:
    """No clinical claim without independently reviewed, licensed dataset evidence."""
    required = ("dataset_license_verified","commercial_weights_permitted",
                "patient_split_independent","radiologist_ground_truth",
                "external_indian_cohort","independent_site_validation",
                "regulatory_review_complete")
    missing = [field for field in required if manifest.get(field) is not True]
    return {"status":"BLOCKED" if missing else "REQUIRES_HUMAN_APPROVAL",
            "missing_evidence":missing,"clinical_use_authorized":False}
