"""Clinical-readiness evidence gate.

This module deliberately cannot authorize clinical use. It converts a reviewed
evidence manifest into either a no-go result or a human-authorization request.
Patient-facing activation remains outside this repository and requires formal
governance, independent validation, and applicable regulatory review.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


REQUIRED_EVIDENCE = (
    "intended_use_and_risk_classification_approved",
    "data_protection_impact_assessment_approved",
    "dataset_rights_and_legal_basis_verified",
    "deidentification_and_reidentification_risk_reviewed",
    "independent_security_assessment_complete",
    "clinical_evaluation_protocol_locked",
    "independent_site_and_patient_level_holdout_verified",
    "blinded_clinician_adjudication_complete",
    "subgroup_and_failure_mode_analysis_complete",
    "model_and_preprocessing_provenance_locked",
    "clinical_safety_and_human_factors_review_complete",
    "regulatory_and_quality_management_review_complete",
    "clinical_governance_committee_attestation_complete",
)


class ClinicalReadinessManifest(BaseModel):
    """Human-reviewed evidence facts only; no patient data or free text."""

    schema_version: Literal["wysh-clinical-readiness-v1"] = "wysh-clinical-readiness-v1"
    evidence: dict[str, bool] = Field(default_factory=dict, max_length=64)
    external_evidence_present: bool = False
    synthetic_only_repository: bool = True
    clinical_use_authorized: Literal[False] = False


class ClinicalReadinessDecision(BaseModel):
    status: Literal["NO_GO", "REQUIRES_HUMAN_AUTHORIZATION"]
    missing_evidence: list[str]
    clinical_use_authorized: Literal[False] = False
    patient_inference_enabled: Literal[False] = False
    required_next_authority: str | None


def assess_clinical_readiness(manifest: ClinicalReadinessManifest) -> ClinicalReadinessDecision:
    """Fail closed and never produce clinical authorization automatically."""
    missing = [item for item in REQUIRED_EVIDENCE if manifest.evidence.get(item) is not True]
    if not manifest.external_evidence_present:
        missing.append("independently_reviewed_external_evidence_manifest")
    if manifest.synthetic_only_repository is not True:
        missing.append("synthetic_repository_boundary_confirmation")
    if missing:
        return ClinicalReadinessDecision(
            status="NO_GO",
            missing_evidence=sorted(set(missing)),
            required_next_authority=None,
        )
    return ClinicalReadinessDecision(
        status="REQUIRES_HUMAN_AUTHORIZATION",
        missing_evidence=[],
        required_next_authority="independent clinical governance and regulatory authority",
    )
