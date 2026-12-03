from enum import Enum
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str = Field(min_length=1)
    source_type: Literal["observation", "condition", "medication", "encounter", "document"]
    recorded_at: str

    @field_validator('source_id')
    @classmethod
    def reject_identifier_markers(cls, value: str) -> str:
        if re.search(r'(?i)(?:^|[^a-z0-9])(?:mrn|aadhaar|aadhar|abha|ssn)(?:[^a-z0-9]|$)', value) or '@' in value:
            raise ValueError('Identifier marker not permitted in synthetic evidence')
        return value

class ClinicalFact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    statement: str = Field(min_length=1, max_length=2000)
    evidence: list[Evidence] = Field(min_length=1)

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
