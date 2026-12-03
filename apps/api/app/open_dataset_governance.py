"""Research-only intake policy for openly accessible datasets.

Listing an open dataset does not grant a model training or production-use
right.  Each candidate remains quarantined until an operator records the
exact release, license review, checksum, and intended research protocol.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class OpenDatasetGovernanceError(ValueError):
    pass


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
    """Return a research intake decision that never enables clinical use."""
    dataset_id = candidate.get("dataset_id")
    if not isinstance(dataset_id, str) or not dataset_id:
        raise OpenDatasetGovernanceError("dataset_id is required")
    missing = tuple(field for field in REQUIRED_INTAKE_FIELDS if not candidate.get(field))
    if candidate.get("contains_patient_data") is not True:
        missing += ("patient_data_classification",)
    if candidate.get("deidentification_terms_accepted") is not True:
        missing += ("deidentification_terms_accepted",)
    if candidate.get("clinical_use_authorized") is not False:
        missing += ("clinical_use_must_remain_disabled",)
    status = "RESEARCH_INTAKE_READY" if not missing else "QUARANTINED"
    return OpenDatasetDecision(dataset_id, status, tuple(sorted(set(missing))))
