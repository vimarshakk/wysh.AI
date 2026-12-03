"""Isolated zero-download dataset intake and artifact integrity tests."""

from __future__ import annotations

import json
from pathlib import Path
from hashlib import sha256

import pytest

from app.open_dataset_artifact_verifier import (
    assess_local_dataset_artifact,
    checksum_file,
)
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
    ({"source_url": "https://[invalid"}, "https_source_url"),
    ({"checksum_sha256": "not-a-sha"}, "valid_checksum_sha256"),
    ({"license_reviewed": "yes"}, "license_reviewed"),
    ({"research_protocol_id": "../escape"}, "valid_research_protocol_id"),
    ({"contains_patient_data": False}, "patient_data_classification"),
    ({"deidentification_terms_accepted": False}, "deidentification_terms_accepted"),
    ({"clinical_use_authorized": True}, "clinical_use_must_remain_disabled"),
    ({"training_allowed": True}, "training_must_remain_disabled"),
    ({"source_artifact_hash_verified": False}, "source_artifact_hash_verified"),
    ({"independent_license_review_evidence": None}, "independent_license_review_evidence"),
    ({"independent_license_review_evidence": " "}, "independent_license_review_evidence"),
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


def test_checked_in_catalog_matches_policy():
    root = Path(__file__).resolve().parents[3]
    manifest = json.loads(
        (root / "research/datasets/open-research-candidates-v1.json").read_text()
    )
    assert manifest["clinical_use_authorized"] is False
    for item in manifest["datasets"]:
        decision = assess_open_dataset_candidate(item)
        assert decision.status == "QUARANTINED"
        assert "registered_dataset_id" not in decision.missing_requirements
        assert "registered_source_url_match" not in decision.missing_requirements
        assert "registered_license_match" not in decision.missing_requirements
        assert "registered_version_match" not in decision.missing_requirements
        assert decision.training_allowed is False


def test_local_checksum_match_still_requires_independent_review(tmp_path):
    artifact = tmp_path / "synthetic-test-bytes.bin"
    artifact.write_bytes(b"synthetic fixture only")
    declared = sha256(artifact.read_bytes()).hexdigest()
    decision, report = assess_local_dataset_artifact(
        candidate(checksum_sha256=declared), artifact,
    )
    assert report["local_checksum_matches_claim"] is True
    assert report["observed_sha256"] == declared
    assert report["upstream_provenance_independently_verified"] is False
    assert report["license_authorization_verified"] is False
    assert report["clinical_use_authorized"] is False
    assert decision.status == "EVIDENCE_SUBMITTED_UNVERIFIED"
    assert decision.training_allowed is False


def test_checksum_mismatch_quarantines_and_never_unlocks_training(tmp_path):
    artifact = tmp_path / "synthetic-test-bytes.bin"
    artifact.write_bytes(b"synthetic fixture only")
    decision, report = assess_local_dataset_artifact(candidate(), artifact)
    assert report["local_checksum_matches_claim"] is False
    assert "source_artifact_hash_verified" in decision.missing_requirements
    assert decision.status == "QUARANTINED"
    assert decision.training_allowed is False


def test_symlink_artifact_is_not_followed(tmp_path):
    target = tmp_path / "data.bin"
    target.write_bytes(b"synthetic")
    link = tmp_path / "link.bin"
    link.symlink_to(target)
    with pytest.raises(ValueError):
        checksum_file(link)
