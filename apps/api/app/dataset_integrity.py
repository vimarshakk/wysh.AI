"""Offline dataset byte verification; never downloads or authorizes training."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .model_artifacts import verify_artifact
from .open_dataset_governance import assess_open_dataset_candidate


@dataclass(frozen=True)
class DatasetIntegrity:
    dataset_id: str
    status: str
    artifact_sha256: str | None = None
    training_allowed: bool = False
    clinical_use_authorized: bool = False


def verify_dataset_release(candidate: dict, artifact: Path, *, quarantine_root: Path,
                           trusted_release_digest: str) -> DatasetIntegrity:
    """Digest must be independently pinned by the operator, not the candidate.

    A matching digest establishes byte integrity only, not source authenticity,
    license approval, de-identification or eligibility for training.
    """
    decision = assess_open_dataset_candidate(candidate)
    # Byte verification is performed before asserting the byte-verification field.
    unresolved = set(decision.missing_requirements) - {"source_artifact_hash_verified"}
    if unresolved:
        return DatasetIntegrity(decision.dataset_id, "METADATA_QUARANTINED")
    claimed = candidate.get("checksum_sha256")
    if not isinstance(claimed, str) or claimed.lower() != trusted_release_digest:
        return DatasetIntegrity(decision.dataset_id, "RELEASE_DIGEST_MISMATCH")
    if artifact.is_symlink():
        return DatasetIntegrity(decision.dataset_id, "ARTIFACT_UNAVAILABLE")
    result = verify_artifact(artifact, trusted_release_digest, artifact_root=quarantine_root)
    status = "BYTES_VERIFIED_REVIEW_PENDING" if result.status == "VERIFIED" else result.status
    return DatasetIntegrity(decision.dataset_id, status, result.artifact_sha256)
