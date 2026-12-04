"""Integrated local artifact lifecycle with ephemeral signing keys."""
import json
from hashlib import sha256
from io import BytesIO

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.artifact_store import LocalArtifactStore
from app.research_revision_store import ResearchRevisionStore


def test_integrated_artifact_lifecycle(tmp_path):
    root = tmp_path / "artifacts"
    blobs = LocalArtifactStore(root, max_bytes=1024, max_artifact_bytes=512)
    database = tmp_path / "revisions.db"
    revisions = ResearchRevisionStore(database, root)
    key = Ed25519PrivateKey.generate()
    trust = {"test": key.public_key()}
    data = b"synthetic checkpoint"
    digest = sha256(data).hexdigest()
    blobs.put(BytesIO(data), digest)
    manifest = {"id": "fixture", "revision": "v1", "sha256": digest,
                "status": "EXPERIMENTAL", "clinical_use_authorized": False, "key_id": "test"}
    signature = key.sign(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=True).encode("ascii"))
    revisions.register(manifest, signature, trust)
    revisions.select("fixture", "v1", expected_current=None, actor="test", trusted_keys=trust)
    restarted = ResearchRevisionStore(database, root)
    assert restarted.current("fixture") == "v1"
    report = restarted.reconcile(trust)
    assert report == [{"model_id": "fixture", "revision": "v1", "selected": True,
                       "status": "VERIFIED", "clinical_use_authorized": False,
                       "serving_authorized": False}]
    assert restarted.reconcile({})[0]["status"] == "VERIFICATION_FAILED"
    (root / digest).unlink()
    assert restarted.reconcile(trust)[0]["status"] == "VERIFICATION_FAILED"
    blobs.put(BytesIO(data), digest)
    assert restarted.reconcile(trust)[0]["status"] == "VERIFIED"
    restarted.revoke("fixture", "v1", actor="test")
    assert restarted.reconcile(trust)[0]["status"] == "REVOKED"
    assert restarted.current("fixture") is None
