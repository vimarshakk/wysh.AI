"""Local, streaming checksum verification for quarantined open research data.

Never downloads a dataset, validates licensing rights, starts training,
or enables clinical inference. This confirms only local bytes match a
submitted digest; trusted provenance and review require a separate gate.
"""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any

from .open_dataset_governance import (
    OpenDatasetDecision,
    assess_open_dataset_candidate,
)


def checksum_file(path: Path) -> str:
    """Hash a regular, non-symlink local file without loading it into memory."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("A regular local dataset artifact file is required")
    digest = sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def assess_local_dataset_artifact(
    candidate: dict[str, Any], artifact_path: Path,
) -> tuple[OpenDatasetDecision, dict[str, Any]]:
    """Check bytes against the claim, never upgrading authorization."""
    observed_sha256 = checksum_file(artifact_path)
    declared = candidate.get("checksum_sha256")
    match = (
        isinstance(declared, str)
        and observed_sha256 == declared.lower()
    )
    reviewed = dict(candidate)
    # This flag records a byte-level match only, NOT independent provenance.
    reviewed["source_artifact_hash_verified"] = match
    decision = assess_open_dataset_candidate(reviewed)
    return decision, {
        "dataset_id": decision.dataset_id,
        "local_checksum_matches_claim": match,
        "observed_sha256": observed_sha256,
        "status": decision.status,
        "missing_requirements": list(decision.missing_requirements),
        "upstream_provenance_independently_verified": False,
        "license_authorization_verified": False,
        "training_allowed": False,
        "clinical_use_authorized": False,
    }
