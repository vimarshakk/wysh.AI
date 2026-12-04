"""Fixed-fixture research execution; no patient payload or clinical inference."""
from __future__ import annotations

from hashlib import sha256
from typing import Callable, Literal

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .audit import new_event
from .auth import AuthError, verify_bearer_token
from .config import Settings


class ResearchRequest(BaseModel):
    """Only server-owned synthetic fixtures may be executed."""

    model_config = ConfigDict(extra="forbid", strict=True)
    tenant_id: str = Field(pattern=r"^synthetic-[a-z0-9-]{1,48}$")
    model_id: Literal["synthetic-arithmetic-v1"]
    fixture_id: Literal["fixture-v1"]
    mode: Literal["shadow"]


def build_research_inference_router(settings_provider: Callable[[], Settings]) -> APIRouter:
    """Expose an isolated engineering fixture, not a trained model."""
    router = APIRouter(prefix="/v1/research/inference", tags=["Research inference"])

    @router.post("/execute")
    def execute(request: Request, req: ResearchRequest,
                authorization: str | None = Header(default=None)):
        settings = settings_provider()
        if settings.environment != "development":
            raise HTTPException(status_code=503, detail="Research execution disabled")
        try:
            principal = verify_bearer_token(
                authorization, settings, tenant_id=req.tenant_id,
                patient_id=None, required_scope="research:execute",
            )
        except (AuthError, AttributeError, TypeError):
            raise HTTPException(status_code=401, detail="Research authorization failed") from None
        if "researcher" not in principal.roles or principal.purpose_of_use != "RESEARCH":
            raise HTTPException(status_code=403, detail="Research purpose and role required")
        if req.model_id not in settings.enabled_model_ids:
            raise HTTPException(status_code=403, detail="Fixture adapter disabled")
        entries = [entry for entry in request.app.state.model_registry.models
                   if entry.id == req.model_id]
        if len(entries) != 1:
            raise HTTPException(status_code=403, detail="Fixture registry policy denied")
        entry = entries[0]
        if (not entry.enabled or entry.clinical_approved
                or entry.provider != "internal" or entry.task != "synthetic_research_fixture"):
            raise HTTPException(status_code=403, detail="Fixture registry policy denied")
        values = (1, 2, 3)
        digest = sha256(b"fixture-v1:1,2,3").hexdigest()
        request.app.state.audit_sink.append(new_event(
            "research.fixture_executed", request.state.correlation_id,
            req.tenant_id, principal.subject, "completed",
            model_id=req.model_id, policy_version="research-shadow-v1",
            input_hash=digest,
        ))
        return {
            "model_id": req.model_id, "fixture_id": req.fixture_id,
            "fixture_sha256": digest, "result": sum(values),
            "mode": "shadow", "synthetic_only": True,
            "trained_model_executed": False, "clinical_use_authorized": False,
            "writeback_allowed": False,
            "correlation_id": request.state.correlation_id,
        }

    return router
