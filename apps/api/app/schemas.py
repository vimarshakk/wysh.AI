from enum import Enum
from typing import Literal
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator


_SAFE_REFERENCE_ID = re.compile(r"^[a-z][a-z0-9-]{0,127}$")
_PROHIBITED_TEXT = re.compile(r"(?:\b\d{10}\b|\b\d{12}\b|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,})")

class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1)
    source_type: Literal["observation", "condition", "medication", "encounter", "document"]
    recorded_at: str

    @field_validator("source_id")
    @classmethod
    def source_id_is_non_identifying_reference(cls, value: str) -> str:
        if not _SAFE_REFERENCE_ID.fullmatch(value):
            raise ValueError("source_id must be a synthetic non-identifying reference")
        return value

class ClinicalFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=2000)
    evidence: list[Evidence] = Field(min_length=1)

    @field_validator("statement")
    @classmethod
    def statement_contains_no_identifier_pattern(cls, value: str) -> str:
        if _PROHIBITED_TEXT.search(value):
            raise ValueError("statement contains a prohibited identifier pattern")
        return value

class SnapshotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str = Field(min_length=1)
    patient_id: str = Field(min_length=1)
    synthetic: bool = False
    facts: list[ClinicalFact] = Field(default_factory=list, max_length=100)

class ReviewState(str, Enum):
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"

class SnapshotResponse(BaseModel):
    snapshot_id: str
    patient_id: str
    tenant_id: str
    state: ReviewState = ReviewState.DRAFT
    facts: list[ClinicalFact]
    summary: str
    model_id: str
    human_review_required: bool = True
    clinical_use_authorized: bool = False
