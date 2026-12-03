"""Fail-closed, token-authenticated synthetic oncology research endpoints.

This router never accepts real patient scans or produces a clinical diagnosis.
All calls require a signed gateway token even in development.
"""
from __future__ import annotations

from typing import Callable
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, field_validator
from .auth import AuthError, verify_bearer_token
from .config import Settings
from .longitudinal_imaging_agent import Study, plan_longitudinal
from .lesion_measurement import diameter_mm, target_response


class StudyReference(BaseModel):
    study_id: str = Field(min_length=1, max_length=200)
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class LongitudinalPlanRequest(BaseModel):
    tenant_id: str = Field(pattern=r"^synthetic-[a-zA-Z0-9_-]+$")
    patient_id: str = Field(pattern=r"^synthetic-[a-zA-Z0-9_-]+$")
    baseline: StudyReference
    followup: StudyReference
    purpose_of_use: str = Field(pattern=r"^RESEARCH$")
    consent_id: str = Field(min_length=1, max_length=200)


class ReviewedMeasurementRequest(LongitudinalPlanRequest):
    endpoint_a: tuple[float, float, float]
    endpoint_b: tuple[float, float, float]
    voxel_spacing_mm: tuple[float, float, float]
    baseline_target_sum_mm: float = Field(gt=0)
    nadir_target_sum_mm: float = Field(ge=0)
    current_target_sum_mm: float = Field(ge=0)
    reviewer_attested: bool = False


def build_oncology_research_router(settings_provider: Callable[[], Settings]) -> APIRouter:
    router = APIRouter(prefix="/v1/research/imaging", tags=["Research imaging"])

    def authenticate(req: LongitudinalPlanRequest, authorization: str | None):
        try:
            principal = verify_bearer_token(authorization, settings_provider(),
                                            tenant_id=req.tenant_id,
                                            patient_id=req.patient_id,
                                            required_scope="imaging:research")
        except AuthError:
            raise HTTPException(status_code=401, detail="Research authorization failed") from None
        if not (principal.roles & {"clinician", "clinical-reviewer", "researcher"}):
            raise HTTPException(status_code=403, detail="Research role required")
        if principal.purpose_of_use != "RESEARCH" or principal.consent_id != req.consent_id:
            raise HTTPException(status_code=403, detail="Purpose or consent mismatch")
        return principal

    @router.post("/longitudinal/plan")
    def create_plan(req: LongitudinalPlanRequest, authorization: str | None = Header(default=None)):
        authenticate(req, authorization)
        try:
            return plan_longitudinal(
                Study(req.patient_id, req.baseline.study_id, req.baseline.digest),
                Study(req.patient_id, req.followup.study_id, req.followup.digest),
            )
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid synthetic study pair") from None

    @router.post("/longitudinal/measurement")
    def review_measurement(req: ReviewedMeasurementRequest, authorization: str | None = Header(default=None)):
        principal = authenticate(req, authorization)
        if not req.reviewer_attested or not (principal.roles & {"clinician", "clinical-reviewer"}):
            raise HTTPException(status_code=403, detail="Attested clinical reviewer required")
        try:
            plan = plan_longitudinal(
                Study(req.patient_id, req.baseline.study_id, req.baseline.digest),
                Study(req.patient_id, req.followup.study_id, req.followup.digest),
            )
            d = diameter_mm(req.endpoint_a, req.endpoint_b, req.voxel_spacing_mm)
            result = target_response(req.baseline_target_sum_mm,
                                     req.nadir_target_sum_mm,
                                     req.current_target_sum_mm)
        except (ValueError, TypeError, OverflowError):
            raise HTTPException(status_code=422, detail="Invalid reviewed geometry or target sums") from None
        return {"schema_version": "wysh-imaging-measurement-v1",
                "input_hash": plan["input_hash"], "diameter_mm": d,
                "target_only": result, "clinical_use_authorized": False,
                "human_review_required": True, "research_only": True}

    return router
