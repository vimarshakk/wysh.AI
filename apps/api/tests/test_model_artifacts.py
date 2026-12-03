from __future__ import annotations

from hashlib import sha256

from app.model_artifacts import verify_artifact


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
