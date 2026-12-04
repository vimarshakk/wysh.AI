"""Offline research manifest verification; never grants serving permission."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .model_artifacts import ArtifactVerification, verify_registered_research_checkpoint


def verify_signed_checkpoint(
    artifact_path: Path,
    manifest: dict[str, object],
    signature: bytes,
    *,
    artifact_root: Path,
    trusted_keys: Mapping[str, Ed25519PublicKey],
    expected_model_id: str,
    expected_revision: str,
) -> ArtifactVerification:
    """Require caller-pinned identity, revision and independently trusted key.

    Keys must come from operator configuration, never from the manifest.
    Successful verification is byte-level evidence only.
    """
    rejected = ArtifactVerification("SIGNATURE_POLICY_REJECTED", None, None)
    required = {"id", "revision", "sha256", "status", "clinical_use_authorized", "key_id"}
    if set(manifest) != required:
        return rejected
    if not all(isinstance(manifest[field], str) and manifest[field]
               for field in required - {"clinical_use_authorized"}):
        return rejected
    if (manifest["id"] != expected_model_id or manifest["revision"] != expected_revision
            or manifest["clinical_use_authorized"] is not False
            or manifest["status"] != "EXPERIMENTAL"):
        return rejected
    key = trusted_keys.get(str(manifest["key_id"]))
    if not isinstance(key, Ed25519PublicKey):
        return rejected
    payload = json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True).encode("ascii")
    try:
        key.verify(signature, payload)
    except (InvalidSignature, ValueError, TypeError):
        return rejected
    return verify_registered_research_checkpoint(
        artifact_path, manifest, artifact_root=artifact_root,
    )
