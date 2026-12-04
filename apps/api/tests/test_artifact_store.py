"""Local artifact storage regression tests."""
from hashlib import sha256
from io import BytesIO

import pytest

from app.artifact_store import LocalArtifactStore


def test_storage(tmp_path):
    root = tmp_path / "private"
    store = LocalArtifactStore(root, max_bytes=12, max_artifact_bytes=8)
    data = b"fixture"
    digest = sha256(data).hexdigest()
    assert store.put(BytesIO(data), digest) == digest
    reopened = LocalArtifactStore(root, max_bytes=12, max_artifact_bytes=8)
    assert reopened.put(BytesIO(data), digest) == digest
    assert (root / digest).read_bytes() == data
    with pytest.raises(ValueError, match="quota"):
        store.put(BytesIO(b"another"), sha256(b"another").hexdigest())
    with pytest.raises(ValueError, match="digest mismatch"):
        store.put(BytesIO(b"x"), "0" * 64)
    with pytest.raises(ValueError, match="invalid digest"):
        store.put(BytesIO(b"x"), "../escape")
    assert not list(root.glob(".pending-*"))
    (root / digest).chmod(0o600)
    (root / digest).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="corrupted"):
        reopened.put(BytesIO(data), digest)


def test_symlink_rejected(tmp_path):
    root = tmp_path / "private"
    store = LocalArtifactStore(root, max_bytes=100, max_artifact_bytes=50)
    digest = sha256(b"x").hexdigest()
    (root / digest).symlink_to(tmp_path / "outside")
    with pytest.raises(ValueError, match="symlink"):
        store.put(BytesIO(b"x"), digest)
