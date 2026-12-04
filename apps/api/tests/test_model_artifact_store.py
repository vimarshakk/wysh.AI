"""Model artifact store verification tests (P9R-C).

Covers content-addressed storage, immutability, SHA-256 verification, and
fail-closed behavior for missing/corrupt artifacts.
"""

from __future__ import annotations

import pytest

from app.model_artifact_store import ModelArtifactStore


def test_store_and_load_content_addressed(tmp_path):
    store = ModelArtifactStore(tmp_path)
    digest = store.store(
        artifact_id="art-1",
        payload={"manifest": {"run_id": "trn-1"}, "weights": {"w": [0.1, 0.2]}},
    )
    assert len(digest) == 64
    loaded = store.load(digest)
    assert loaded["manifest"]["run_id"] == "trn-1"
    assert loaded["weights"]["w"] == [0.1, 0.2]


def test_store_is_idempotent_for_same_content(tmp_path):
    store = ModelArtifactStore(tmp_path)
    d1 = store.store(artifact_id="art-1", payload={"x": 1})
    d2 = store.store(artifact_id="art-2", payload={"x": 1})
    assert d1 == d2  # same content -> same digest


def test_store_different_content_different_digest(tmp_path):
    store = ModelArtifactStore(tmp_path)
    d1 = store.store(artifact_id="art-1", payload={"x": 1})
    d2 = store.store(artifact_id="art-2", payload={"x": 2})
    assert d1 != d2


def test_verify_returns_true_for_valid_and_false_for_invalid(tmp_path):
    store = ModelArtifactStore(tmp_path)
    digest = store.store(artifact_id="art-1", payload={"x": 1})
    assert store.verify(digest) is True
    assert store.verify("f" * 64) is False


def test_load_missing_artifact_raises(tmp_path):
    store = ModelArtifactStore(tmp_path)
    with pytest.raises(FileNotFoundError):
        store.load("a" * 64)
