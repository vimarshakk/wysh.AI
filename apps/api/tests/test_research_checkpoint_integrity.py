"""Checkpoint integrity regression tests."""
from hashlib import sha256

import pytest

from app.research_checkpoint_integrity import verify_checkpoint


def test_integrity_does_not_authorize_inference(tmp_path):
    path = tmp_path / "fixture.bin"
    path.write_bytes(b"fixture")
    entry = {"id": "fixture", "sha256": sha256(b"fixture").hexdigest(),
             "status": "EXPERIMENTAL", "clinical_use_authorized": False}
    result = verify_checkpoint(path, entry)
    assert result["checksum_matches"]
    assert not result["deserialized"]
    assert not result["inference_allowed"]
    path.write_bytes(b"changed")
    assert not verify_checkpoint(path, entry)["checksum_matches"]
    with pytest.raises(ValueError):
        verify_checkpoint(path, {**entry, "clinical_use_authorized": True})
    with pytest.raises(ValueError):
        verify_checkpoint(path, {**entry, "sha256": "invalid"})
