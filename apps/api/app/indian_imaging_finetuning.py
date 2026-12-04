"""Governed eligibility checks for proposed Indian-population imaging fine-tuning.

No model weights, PHI, training loop or clinical promotion are handled here.
Actual fine-tuning requires independently reviewed consent, rights and GPU execution.
"""
from __future__ import annotations
import re

REQUIRED = (
    "institutional_ethics_approval",
    "hospital_data_use_agreement",
    "documented_patient_consent_or_valid_legal_basis",
    "de_identification_verified",
    "dataset_license_allows_model_training",
    "commercial_weight_license_verified",
    "dataset_provenance_and_hashes_verified",
    "site_and_patient_level_independence",
    "radiologist_annotation_quality_review",
    "external_holdout_locked",
    "security_and_data_localization_approved",
)

def plan_indian_finetuning(manifest: dict) -> dict:
    missing = [item for item in REQUIRED if manifest.get(item) is not True]
    dataset = manifest.get("dataset_identifier")
    model = manifest.get("source_checkpoint_sha256")
    if not isinstance(dataset, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{3,128}", dataset):
        missing.append("dataset_identifier")
    if not isinstance(model, str) or not re.fullmatch(r"[a-f0-9]{64}", model):
        missing.append("source_checkpoint_sha256")
    if manifest.get("source_checkpoint_noncommercial") is not False:
        missing.append("noncommercial_checkpoint_prohibited")
    if manifest.get("trained_on_patient_data_in_repo") is not False:
        missing.append("repository_must_not_contain_patient_data")
    return {
        "status": "BLOCKED" if missing else "REQUIRES_SEPARATE_HUMAN_APPROVAL",
        "missing_evidence": missing,
        "training_executed": False,
        "clinical_use_authorized": False,
        "fine_tuned_model_available": False,
    }
