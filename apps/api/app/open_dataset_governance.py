"""Fail-closed, catalog-bound research dataset intake policy.

A metadata attestation is not proof of dataset integrity. This gate checks
release identity, asserted licensing and evidence shape only; it never
downloads data, unlocks training, or authorizes clinical use.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any
from urllib.parse import urlsplit


_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_PROTOCOL = re.compile(r"^research-[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
_ALLOWED_CATALOG = {
    "ptb-xl-1.0.3": {
        "source_url": "https://physionet.org/content/ptb-xl/1.0.3/",
        "license": "CC-BY-4.0",
        "version": "1.0.3",
    },
    "lidc-idri": {
        "source_url": "https://www.cancerimagingarchive.net/collection/lidc-idri/",
        "license": "CC-BY-3.0",
        "version": "tcia-collection",
    },
    "medical-segmentation-decathlon": {
        "source_url": "https://medicaldecathlon.com/",
        "license": "CC-BY-SA-4.0",
        "version": "static-release",
    },
}


def catalogued_dataset(dataset_id: str) -> dict[str, str]:
    """Return an immutable copy of a source-pinned research candidate."""
    try:
        return dict(_ALLOWED_CATALOG[dataset_id])
    except KeyError as exc:
        raise OpenDatasetGovernanceError("dataset is not registered in the research catalogue") from exc


class OpenDatasetGovernanceError(ValueError):
    """Invalid registry input that cannot be associated with a dataset."""


@dataclass(frozen=True)
class OpenDatasetDecision:
    dataset_id: str
    status: str
    missing_requirements: tuple[str, ...]
    training_allowed: bool = False
    clinical_use_authorized: bool = False


REQUIRED_INTAKE_FIELDS = (
    "source_url",
    "license",
    "version",
    "license_reviewed",
    "checksum_sha256",
    "research_protocol_id",
)


def assess_open_dataset_candidate(candidate: dict[str, Any]) -> OpenDatasetDecision:
    """Assess submitted metadata, never treating self-attestation as verification."""
    if not isinstance(candidate, dict):
        raise OpenDatasetGovernanceError("candidate must be an object")
    dataset_id = candidate.get("dataset_id")
    if not isinstance(dataset_id, str) or not dataset_id.strip():
        raise OpenDatasetGovernanceError("dataset_id is required")

    missing = {
        field for field in REQUIRED_INTAKE_FIELDS
        if candidate.get(field) is None or candidate.get(field) == ""
    }
    expected = _ALLOWED_CATALOG.get(dataset_id)
    if expected is None:
        missing.add("registered_dataset_id")
    else:
        for field in ("source_url", "license", "version"):
            if candidate.get(field) != expected[field]:
                missing.add(f"registered_{field}_match")

    source = candidate.get("source_url")
    if not isinstance(source, str):
        missing.add("https_source_url")
    else:
        try:
            parts = urlsplit(source)
        except ValueError:
            missing.add("https_source_url")
        else:
            if (
                parts.scheme != "https"
                or not parts.hostname
                or parts.username is not None
                or parts.password is not None
            ):
                missing.add("https_source_url")

    checksum = candidate.get("checksum_sha256")
    if not isinstance(checksum, str) or not _SHA256.fullmatch(checksum):
        missing.add("valid_checksum_sha256")

    protocol = candidate.get("research_protocol_id")
    if not isinstance(protocol, str) or not _PROTOCOL.fullmatch(protocol):
        missing.add("valid_research_protocol_id")

    if candidate.get("license_reviewed") is not True:
        missing.add("license_reviewed")
    if candidate.get("contains_patient_data") is not True:
        missing.add("patient_data_classification")
    if candidate.get("deidentification_terms_accepted") is not True:
        missing.add("deidentification_terms_accepted")
    if candidate.get("clinical_use_authorized") is not False:
        missing.add("clinical_use_must_remain_disabled")
    if candidate.get("training_allowed") is True:
        missing.add("training_must_remain_disabled")
    if candidate.get("source_artifact_hash_verified") is not True:
        missing.add("source_artifact_hash_verified")
    review_evidence = candidate.get("independent_license_review_evidence")
    if not isinstance(review_evidence, str) or not review_evidence.strip():
        missing.add("independent_license_review_evidence")

    # Even fully populated attestations remain pending a separate, trusted
    # evidence verifier. Callers cannot self-authorize research data access.
    status = "EVIDENCE_SUBMITTED_UNVERIFIED" if not missing else "QUARANTINED"
    return OpenDatasetDecision(
        dataset_id=dataset_id,
        status=status,
        missing_requirements=tuple(sorted(missing)),
    )
