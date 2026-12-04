"""Synthetic fixture tests; no external dataset is downloaded."""
from hashlib import sha256

from app.dataset_integrity import verify_dataset_release


def test_dataset_release_integrity(tmp_path):
    data = b"synthetic test fixture, not PTB-XL"
    digest = sha256(data).hexdigest()
    artifact = tmp_path / "fixture.bin"
    artifact.write_bytes(data)
    candidate = {
        "dataset_id": "ptb-xl-1.0.3", "source_url": "https://physionet.org/content/ptb-xl/1.0.3/",
        "license": "CC-BY-4.0", "version": "1.0.3", "license_reviewed": True,
        "checksum_sha256": digest, "research_protocol_id": "research-test",
        "contains_patient_data": True, "deidentification_terms_accepted": True,
        "clinical_use_authorized": False, "training_allowed": False,
        "independent_license_review_evidence": "synthetic-test-attestation",
    }
    options = {"quarantine_root": tmp_path, "trusted_release_digest": digest}
    result = verify_dataset_release(candidate, artifact, **options)
    assert result.status == "BYTES_VERIFIED_REVIEW_PENDING"
    assert not result.training_allowed and not result.clinical_use_authorized
    assert verify_dataset_release({**candidate, "version": "wrong"}, artifact,
                                  **options).status == "METADATA_QUARANTINED"
    assert verify_dataset_release(candidate, artifact, **{
        **options, "trusted_release_digest": "0" * 64}).status == "RELEASE_DIGEST_MISMATCH"
    artifact.write_bytes(b"tampered")
    assert verify_dataset_release(candidate, artifact, **options).status == "HASH_MISMATCH"
    artifact.unlink()
    assert verify_dataset_release(candidate, artifact, **options).status == "ARTIFACT_UNAVAILABLE"
