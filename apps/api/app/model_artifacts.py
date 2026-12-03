"""Fail-closed verification of local research model artifacts.

This module verifies only a declared file digest inside an approved artifact
root.  It does not download artifacts, load weights, promote models, or enable
patient inference.  Durable storage and qualified approval remain external
requirements.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re


_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class ArtifactVerification:
    status: str
    artifact_sha256: str | None
    expected_sha256: str | None
    clinical_use_authorized: bool = False


def verify_artifact(
    artifact_path: Path,
    expected_sha256: str,
    *,
    artifact_root: Path,
) -> ArtifactVerification:
    """Verify a declared artifact without ever authorizing its use.

    The resolved artifact must remain inside the configured root. Missing,
    malformed, escaped, and mismatched artifacts all fail closed.
    """
    if not _SHA256.fullmatch(expected_sha256):
        return ArtifactVerification("INVALID_EXPECTED_DIGEST", None, expected_sha256)
    try:
        root = artifact_root.resolve(strict=True)
        resolved = artifact_path.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError):
        return ArtifactVerification("ARTIFACT_UNAVAILABLE", None, expected_sha256)
    if not resolved.is_file():
        return ArtifactVerification("ARTIFACT_UNAVAILABLE", None, expected_sha256)

    digest = sha256()
    try:
        with resolved.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return ArtifactVerification("ARTIFACT_UNAVAILABLE", None, expected_sha256)

    actual = digest.hexdigest()
    status = "VERIFIED" if actual == expected_sha256 else "HASH_MISMATCH"
    return ArtifactVerification(status, actual, expected_sha256)
