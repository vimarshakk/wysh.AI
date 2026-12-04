"""Signed artifact verification uses ephemeral test keys only."""
import json
from hashlib import sha256

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.signed_model_artifacts import verify_signed_checkpoint


def test_signed_checkpoint(tmp_path):
    artifact = tmp_path / "fixture.bin"
    artifact.write_bytes(b"fixture")
    key = Ed25519PrivateKey.generate()
    manifest = {"id": "fixture", "revision": "v1", "sha256": sha256(b"fixture").hexdigest(),
                "status": "EXPERIMENTAL", "clinical_use_authorized": False, "key_id": "test"}
    signature = key.sign(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=True).encode("ascii"))
    options = {"artifact_root": tmp_path, "trusted_keys": {"test": key.public_key()},
               "expected_model_id": "fixture", "expected_revision": "v1"}
    result = verify_signed_checkpoint(artifact, manifest, signature, **options)
    assert result.status == "VERIFIED"
    assert result.clinical_use_authorized is False
    for changes in ({"sha256": "0" * 64}, {"clinical_use_authorized": True}, {"key_id": "unknown"}):
        assert verify_signed_checkpoint(artifact, {**manifest, **changes}, signature,
                                        **options).status == "SIGNATURE_POLICY_REJECTED"
    assert verify_signed_checkpoint(artifact, manifest, signature, **{
        **options, "expected_revision": "v2"}).status == "SIGNATURE_POLICY_REJECTED"
    assert verify_signed_checkpoint(artifact, manifest, b"invalid",
                                    **options).status == "SIGNATURE_POLICY_REJECTED"
    artifact.write_bytes(b"changed")
    assert verify_signed_checkpoint(artifact, manifest, signature, **options).status == "HASH_MISMATCH"
