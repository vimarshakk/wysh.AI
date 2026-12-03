"""Adversarial checks for zero-download, nonclinical dataset governance."""

from __future__ import annotations

import pytest

from app.open_dataset_governance import (
    OpenDatasetGovernanceError,
    assess_open_dataset_candidate,
)


def candidate(**changes):
    data = {
        "dataset_id": "ptb-xl-1.0.3",
        "source_url": "https://physionet.org/content/ptb-xl/1.0.3/",
        "license": "CC-BY-4.0",
        "version": "1.0.3",
        "license_reviewed": True,
        "checksum_sha256": "ab" * 32,
        "research_protocol_id": "research-ecg-benchmark-v1",
        "contains_patient_data": True,
        "deidentification_terms_accepted": True,
        "clinical_use_authorized": False,
        "source_artifact_hash_verified": True,
        "independent_license_review_evidence": "review-record-123",
    }
    data.update(changes)
    return data


def test_missing_evidence_stays_quarantined():
    data = candidate()
    del data["checksum_sha256"]
    result = assess_open_dataset_candidate(data)
    assert result.status == "QUARANTINED"
    assert "checksum_sha256" in result.missing_requirements
    assert result.training_allowed is False


@pytest.mark.parametrize("change,expected", [
    ({"dataset_id": "unregistered-dataset"}, "registered_dataset_id"),
    ({"license": "CC0"}, "registered_license_match"),
    ({"version": "1.0.2"}, "registered_version_match"),
    ({"source_url": "http://physionet.org/content/ptb-xl/1.0.3/"}, "https_source_url"),
    ({"checksum_sha256": "not-a-sha"}, "valid_checksum_sha256"),
    ({"license_reviewed": "yes"}, "license_reviewed"),
    ({"research_protocol_id": "../escape"}, "valid_research_protocol_id"),
    ({"contains_patient_data": False}, "patient_data_classification"),
    ({"deidentification_terms_accepted": False}, "deidentification_terms_accepted"),
    ({"clinical_use_authorized": True}, "clinical_use_must_remain_disabled"),
    ({"training_allowed": True}, "training_must_remain_disabled"),
    ({"source_artifact_hash_verified": False}, "source_artifact_hash_verified"),
    ({"independent_license_review_evidence": None}, "independent_license_review_evidence"),
])
def test_invalid_or_unauthorized_evidence_is_quarantined(change, expected):
    result = assess_open_dataset_candidate(candidate(**change))
    assert result.status == "QUARANTINED"
    assert expected in result.missing_requirements
    assert result.training_allowed is False
    assert result.clinical_use_authorized is False


def test_complete_attestation_does_not_activate_training():
    result = assess_open_dataset_candidate(candidate())
    assert result.status == "EVIDENCE_SUBMITTED_UNVERIFIED"
    assert result.training_allowed is False
    assert result.clinical_use_authorized is False


def test_nonempty_dataset_id_is_required():
    with pytest.raises(OpenDatasetGovernanceError):
        assess_open_dataset_candidate({"dataset_id": ""})
