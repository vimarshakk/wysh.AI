"""Fail-closed IMPACT-Seg research integration boundary.

This is deliberately an adapter contract, not an in-process inference
integration.  IMPACT-Seg weights, upstream datasets, and GPU execution stay
outside the API process until they have passed artifact verification, dataset
license review, independent validation, and a clinical release gate.

Only de-identified synthetic CT references are accepted here.  A successful
request records an *abstention*, never an anatomical or diagnostic finding.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Literal, Protocol
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


_SHA256 = re.compile(r"^[0-9a-f]{64}$")
IMPACTSEG_LICENSE = "Apache-2.0 code; upstream data and weights require separate license review"
IMPACTSEG_UPSTREAM_STATUS = "RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"
IMPACTSEG_MODELS = frozenset({"coarse", "fine-2.5d", "fine-3d"})


class ImpactSegRequest(BaseModel):
    """Reference-only request for the CT-first IMPACT-Seg research lane."""

    tenant_id: str = Field(pattern=r"^synthetic-[A-Za-z0-9_-]+$")
    patient_id: str = Field(pattern=r"^synthetic-[A-Za-z0-9_-]+$")
    study_id: str = Field(min_length=1, max_length=200)
    source_sha256: str = Field(min_length=64, max_length=64)
    modality: Literal["CT"] = "CT"
    input_format: Literal["application/nifti", "application/gzip"]
    requested_model: Literal["coarse", "fine-2.5d", "fine-3d"] = "fine-3d"
    purpose_of_use: Literal["RESEARCH"] = "RESEARCH"
    de_identification_attested: bool = False
    synthetic: bool = True

    @field_validator("source_sha256")
    @classmethod
    def source_hash_is_sha256(cls, value: str) -> str:
        value = value.lower()
        if not _SHA256.fullmatch(value):
            raise ValueError("source_sha256 must be a SHA-256 digest")
        return value

    @field_validator("synthetic")
    @classmethod
    def synthetic_only(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("IMPACT-Seg research accepts synthetic studies only")
        return value


class ImpactSegProvenance(BaseModel):
    integration_version: Literal["impactseg-research-contract-v1"] = "impactseg-research-contract-v1"
    source_sha256: str
    request_sha256: str
    model_id: Literal["impactseg"] = "impactseg"
    requested_model: Literal["coarse", "fine-2.5d", "fine-3d"]
    model_artifact_sha256: None = None
    license_status: Literal["RESEARCH_ONLY"] = "RESEARCH_ONLY"
    upstream_status: Literal["RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"] = IMPACTSEG_UPSTREAM_STATUS


class ImpactSegJobResponse(BaseModel):
    job_id: str
    status: Literal["ABSTAINED"] = "ABSTAINED"
    reason: str
    modality: Literal["CT"] = "CT"
    expected_structure_count: Literal[126] = 126
    label_map_reference: None = None
    structure_measurements: list[dict[str, str]] = Field(default_factory=list)
    provenance: ImpactSegProvenance
    human_review_required: bool = True
    clinical_use_authorized: bool = False
    diagnostic_use_authorized: bool = False


def request_sha256(request: ImpactSegRequest) -> str:
    payload = request.model_dump(mode="json")
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_request_boundary(request: ImpactSegRequest) -> tuple[bool, str]:
    """Validate prerequisites without inspecting image bytes or executing code."""
    if request.requested_model not in IMPACTSEG_MODELS:
        return False, "Requested model is not in the allowlist."
    if not request.de_identification_attested:
        return False, "De-identification attestation is required."
    if not request.study_id.startswith("synthetic-"):
        return False, "Only synthetic study references are allowed."
    return False, (
        "IMPACT-Seg execution is disabled: no verified model artifact, independent validation, "
        "or clinical release authorization is present."
    )


class ImpactSegAdapter(Protocol):
    adapter_id: str

    def submit(self, request: ImpactSegRequest) -> ImpactSegJobResponse: ...


@dataclass(frozen=True)
class DisabledImpactSegAdapter:
    """The only adapter registered by default; it never loads a model."""

    adapter_id: str = "impactseg-disabled-research-adapter"

    def submit(self, request: ImpactSegRequest) -> ImpactSegJobResponse:
        _, reason = validate_request_boundary(request)
        digest = request_sha256(request)
        return ImpactSegJobResponse(
            job_id=f"impactseg-{uuid4()}",
            reason=reason,
            provenance=ImpactSegProvenance(
                source_sha256=request.source_sha256,
                request_sha256=digest,
                requested_model=request.requested_model,
            ),
        )


def integration_manifest() -> dict[str, object]:
    """Public non-secret integration status; intentionally exposes no artifact path."""
    return {
        "adapter_id": DisabledImpactSegAdapter.adapter_id,
        "model_id": "impactseg",
        "allowed_models": sorted(IMPACTSEG_MODELS),
        "ct_first_only": True,
        "expected_structure_count": 126,
        "license": IMPACTSEG_LICENSE,
        "upstream_status": IMPACTSEG_UPSTREAM_STATUS,
        "model_execution": "DISABLED",
        "clinical_use_authorized": False,
        "diagnostic_use_authorized": False,
    }
