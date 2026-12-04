"""Authenticated, synthetic-only IMPACT-Seg research API."""

from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, Header, HTTPException

from .auth import AuthError, verify_bearer_token
from .config import Settings
from .impactseg_research import DisabledImpactSegAdapter, ImpactSegRequest, integration_manifest


def build_impactseg_research_router(settings_provider: Callable[[], Settings]) -> APIRouter:
    router = APIRouter(prefix="/v1/research/imaging/impactseg", tags=["Research imaging"])
    adapter = DisabledImpactSegAdapter()

    def authenticate(req: ImpactSegRequest, authorization: str | None) -> None:
        try:
            principal = verify_bearer_token(
                authorization,
                settings_provider(),
                tenant_id=req.tenant_id,
                patient_id=req.patient_id,
                required_scope="imaging:research",
            )
        except AuthError:
            raise HTTPException(status_code=401, detail="Research authorization failed") from None
        if not (principal.roles & {"clinician", "clinical-reviewer", "researcher"}):
            raise HTTPException(status_code=403, detail="Research role required")
        if principal.purpose_of_use != "RESEARCH":
            raise HTTPException(status_code=403, detail="Research purpose required")

    @router.get("/manifest")
    def manifest():
        return integration_manifest()

    @router.post("/jobs")
    def submit_job(req: ImpactSegRequest, authorization: str | None = Header(default=None)):
        authenticate(req, authorization)
        return adapter.submit(req)

    return router
