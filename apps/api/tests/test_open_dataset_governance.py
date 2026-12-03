from __future__ import annotations

from app.open_dataset_governance import assess_open_dataset_candidate


def test_open_dataset_candidates_stay_quarantined_without_intake_evidence() -> None:
    candidate = {
        "dataset_id": "ptb-xl-1.0.3",
        "source_url": "https://physionet.org/content/ptb-xl/1.0.3/",
        "license": "CC-BY-4.0",
        "version": "1.0.3",
        "contains_patient_data": True,
        "clinical_use_authorized": False,
    }
    decision = assess_open_dataset_candidate(candidate)
    assert decision.status == "QUARANTINED"
    assert "checksum_sha256" in decision.missing_requirements
    assert decision.training_allowed is False
    assert decision.clinical_use_authorized is False


def test_open_dataset_requires_explicit_nonclinical_intake_evidence() -> None:
    candidate = {
        "dataset_id": "ptb-xl-1.0.3",
        "source_url": "https://physionet.org/content/ptb-xl/1.0.3/",
        "license": "CC-BY-4.0",
        "version": "1.0.3",
        "license_reviewed": True,
        "checksum_sha256": "a" * 64,
        "research_protocol_id": "research-ecg-benchmark-v1",
        "contains_patient_data": True,
        "deidentification_terms_accepted": True,
        "clinical_use_authorized": False,
    }
    decision = assess_open_dataset_candidate(candidate)
    assert decision.status == "RESEARCH_INTAKE_READY"
    assert decision.training_allowed is False
    assert decision.clinical_use_authorized is False
