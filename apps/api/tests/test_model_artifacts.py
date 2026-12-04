from __future__ import annotations

from hashlib import sha256

from app.model_artifacts import verify_artifact, verify_registered_research_checkpoint


def test_artifact_verification_is_digest_bound_and_non_clinical(tmp_path) -> None:
    artifact = tmp_path / "synthetic-model.json"
    artifact.write_bytes(b"synthetic-model-v1")
    expected = sha256(b"synthetic-model-v1").hexdigest()

    result = verify_artifact(artifact, expected, artifact_root=tmp_path)

    assert result.status == "VERIFIED"
    assert result.artifact_sha256 == expected
    assert result.clinical_use_authorized is False


def test_artifact_verification_fails_closed_for_bad_digest_or_path_escape(tmp_path) -> None:
    artifact = tmp_path / "synthetic-model.json"
    artifact.write_bytes(b"synthetic-model-v1")

    malformed = verify_artifact(artifact, "not-a-digest", artifact_root=tmp_path)
    escaped = verify_artifact(artifact, "a" * 64, artifact_root=tmp_path / "other-root")
    mismatched = verify_artifact(artifact, "a" * 64, artifact_root=tmp_path)

    assert malformed.status == "INVALID_EXPECTED_DIGEST"
    assert escaped.status == "ARTIFACT_UNAVAILABLE"
    assert mismatched.status == "HASH_MISMATCH"
    assert all(result.clinical_use_authorized is False for result in (malformed, escaped, mismatched))


def test_registered_checkpoint_requires_experimental_nonclinical_registry_entry(tmp_path) -> None:
    artifact = tmp_path / "fixture.bin"
    artifact.write_bytes(b"fixture")
    entry = {
        "id": "synthetic-fixture",
        "sha256": sha256(b"fixture").hexdigest(),
        "status": "EXPERIMENTAL",
        "clinical_use_authorized": False,
    }

    verified = verify_registered_research_checkpoint(artifact, entry, artifact_root=tmp_path)
    promoted = verify_registered_research_checkpoint(
        artifact, {**entry, "clinical_use_authorized": True}, artifact_root=tmp_path
    )
    wrong_status = verify_registered_research_checkpoint(
        artifact, {**entry, "status": "ENGINEERING_VERIFIED"}, artifact_root=tmp_path
    )

    assert verified.status == "VERIFIED"
    assert promoted.status == "REGISTRY_POLICY_REJECTED"
    assert wrong_status.status == "REGISTRY_POLICY_REJECTED"
    assert all(item.clinical_use_authorized is False for item in (verified, promoted, wrong_status))


def test_registered_checkpoint_rejects_symlink(tmp_path) -> None:
    artifact = tmp_path / "fixture.bin"
    artifact.write_bytes(b"fixture")
    link = tmp_path / "fixture-link.bin"
    link.symlink_to(artifact)
    entry = {
        "id": "synthetic-fixture",
        "sha256": sha256(b"fixture").hexdigest(),
        "status": "EXPERIMENTAL",
        "clinical_use_authorized": False,
    }
    result = verify_registered_research_checkpoint(link, entry, artifact_root=tmp_path)
    assert result.status == "ARTIFACT_UNAVAILABLE"
