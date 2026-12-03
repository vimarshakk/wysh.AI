"""Research checkpoint integrity checks; never deserialize or authorize models."""
from hashlib import sha256
from pathlib import Path
import re


def verify_checkpoint(path: Path, entry: dict) -> dict:
    """Verify local bytes against a trusted registry entry, without loading code."""
    expected = entry.get("sha256")
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Invalid registry digest")
    if entry.get("status") != "EXPERIMENTAL" or entry.get("clinical_use_authorized") is not False:
        raise ValueError("Only experimental checkpoints are supported")
    if path.is_symlink() or not path.is_file():
        raise ValueError("Regular checkpoint file required")
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "model_id": entry.get("id"),
        "checksum_matches": digest.hexdigest() == expected,
        "observed_sha256": digest.hexdigest(),
        "deserialized": False,
        "inference_allowed": False,
        "clinical_use_authorized": False,
    }
