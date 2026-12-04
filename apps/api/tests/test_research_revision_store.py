"""Offline revision lifecycle regression."""
import json
from hashlib import sha256

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.research_revision_store import ResearchRevisionStore


def test_revision_lifecycle(tmp_path):
    key = Ed25519PrivateKey.generate()
    trust = {"test": key.public_key()}
    store = ResearchRevisionStore(tmp_path / "revisions.db", tmp_path)
    for revision in ("v1", "v2", "v3"):
        data = revision.encode()
        digest = sha256(data).hexdigest()
        (tmp_path / digest).write_bytes(data)
        manifest = {"id": "fixture", "revision": revision, "sha256": digest,
                    "status": "EXPERIMENTAL", "clinical_use_authorized": False, "key_id": "test"}
        signature = key.sign(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                                        ensure_ascii=True).encode("ascii"))
        store.register(manifest, signature, trust)
    options = {"actor": "test-operator", "trusted_keys": trust}
    store.select("fixture", "v1", expected_current=None, **options)
    store.select("fixture", "v2", expected_current="v1", **options)
    with pytest.raises(ValueError, match="conflict"):
        store.select("fixture", "v1", expected_current="v1", rollback=True, **options)
    with pytest.raises(ValueError, match="never selected"):
        store.select("fixture", "v3", expected_current="v2", rollback=True, **options)
    store.select("fixture", "v1", expected_current="v2", rollback=True, **options)
    assert ResearchRevisionStore(tmp_path / "revisions.db", tmp_path).current("fixture") == "v1"
    (tmp_path / sha256(b"v2").hexdigest()).write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="verification failed"):
        store.select("fixture", "v2", expected_current="v1", **options)
    assert store.current("fixture") == "v1"
    store.revoke("fixture", "v1", actor="test-operator")
    assert store.current("fixture") is None
    with pytest.raises(ValueError, match="revoked"):
        store.select("fixture", "v1", expected_current=None, **options)
