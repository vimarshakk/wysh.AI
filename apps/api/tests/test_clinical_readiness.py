from app.clinical_readiness import (
    REQUIRED_EVIDENCE,
    ClinicalReadinessManifest,
    assess_clinical_readiness,
)


def test_missing_evidence_is_an_explicit_no_go() -> None:
    decision = assess_clinical_readiness(ClinicalReadinessManifest())
    assert decision.status == "NO_GO"
    assert decision.clinical_use_authorized is False
    assert "independently_reviewed_external_evidence_manifest" in decision.missing_evidence


def test_complete_evidence_still_requires_independent_human_authorization() -> None:
    manifest = ClinicalReadinessManifest(
        evidence={item: True for item in REQUIRED_EVIDENCE},
        external_evidence_present=True,
    )
    decision = assess_clinical_readiness(manifest)
    assert decision.status == "REQUIRES_HUMAN_AUTHORIZATION"
    assert decision.clinical_use_authorized is False
    assert decision.patient_inference_enabled is False
