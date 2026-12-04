"""Model management API for the canonical dynamic model registry.

Authenticated and authorized administrative operations for model registration,
lifecycle, validation, and health. All registry state lives in
``app.state.model_registry`` (a ``DynamicModelRegistry``); no application
source code references foundation-model names.

RBAC:
- Reads (GET /v1/models, /v1/capabilities, /v1/models/{id}, /v1/models/{id}/health)
  require ``model:read`` scope and any authenticated role.
- Mutations (POST/PATCH and lifecycle actions) require ``model:write`` scope
  and the ``model-admin`` role, plus tenant isolation.
"""

from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .audit import new_event
from .auth import AuthError, verify_bearer_token
from .config import Settings
from .model_registry import (
    DynamicModelRegistry,
    ModelCapability,
    ModelEntry,
    ModelProvider,
    ValidationStatus,
)
from .reliability import ReliabilityController


def _principal(
    settings: Settings,
    authorization: str | None,
    *,
    tenant_id: str,
    required_scope: str,
    required_roles: frozenset[str] | None = None,
):
    try:
        principal = verify_bearer_token(
            authorization, settings, tenant_id=tenant_id, patient_id=None, required_scope=required_scope,
        )
    except (AuthError, AttributeError, TypeError) as exc:
        raise HTTPException(status_code=401, detail="model management authorization failed") from exc
    if required_roles is not None and not principal.roles.intersection(required_roles):
        raise HTTPException(status_code=403, detail="model admin role required")
    return principal


# ------------------------------------------------------------------ schemas

class ModelRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    display_name: str = Field(min_length=1, max_length=200)
    runtime_reference: str = Field(min_length=1, max_length=200)
    provider: str
    capabilities: list[str] = Field(default_factory=list)
    version: str = Field(default="1.0.0", min_length=1, max_length=100)
    artifact_digest: str | None = None
    deployment_environment: str = Field(default="development")
    tenant_permissions: list[str] = Field(default_factory=list)
    synthetic_only: bool = True


class ModelUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    version: str | None = Field(default=None, min_length=1, max_length=100)
    artifact_digest: str | None = None
    validation_status: str | None = None
    deployment_environment: str | None = None
    tenant_permissions: list[str] | None = None
    capabilities: list[str] | None = None


class ModelValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_digest: str | None = None


class ModelLifecycleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reason: str | None = None


class ModelRollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    target_version: str = Field(min_length=1, max_length=100)
    reason: str | None = None


class ModelEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    immutable_id: str
    display_name: str
    runtime_reference: str
    provider: str
    capabilities: list[str]
    version: str
    artifact_digest: str | None
    input_modalities: list[str]
    output_modalities: list[str]
    validation_status: str
    clinical_approval: bool
    lifecycle_status: str
    deployment_environment: str
    tenant_permissions: list[str]


def _entry_to_response(entry: ModelEntry) -> ModelEntryResponse:
    return ModelEntryResponse(
        immutable_id=entry.immutable_id,
        display_name=entry.display_name,
        runtime_reference=entry.runtime_reference,
        provider=entry.provider.value,
        capabilities=[c.value for c in entry.capabilities],
        version=entry.version,
        artifact_digest=entry.artifact_digest,
        input_modalities=entry.input_modalities,
        output_modalities=entry.output_modalities,
        validation_status=entry.validation_status.value,
        clinical_approval=entry.clinical_approval,
        lifecycle_status=entry.lifecycle_status.value,
        deployment_environment=entry.deployment_environment.value,
        tenant_permissions=entry.tenant_permissions,
    )


def build_model_management_router(
    settings_provider: Callable[[], Settings],
    get_registry: Callable[[], DynamicModelRegistry],
    get_reliability: Callable[[], ReliabilityController | None] | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/models", tags=["Model management"])

    @router.get("", response_model=list[ModelEntryResponse])
    def list_models(
        request: Request,
        capability: str | None = Header(default=None, alias="X-Capability"),
        authorization: str | None = Header(default=None),
    ) -> list[ModelEntryResponse]:
        settings = settings_provider()
        _principal(settings, authorization, tenant_id="synthetic-system", required_scope="model:read")
        registry = get_registry()
        models = registry.list_models(capability=capability, enabled_only=False)
        return [_entry_to_response(m) for m in models]

    @router.post("", response_model=ModelEntryResponse, status_code=201)
    def register_model(
        request: Request,
        req: ModelRegisterRequest,
        authorization: str | None = Header(default=None),
    ) -> ModelEntryResponse:
        settings = settings_provider()
        registry = get_registry()
        principal = _principal(
            settings, authorization, tenant_id="synthetic-system",
            required_scope="model:write", required_roles=frozenset({"model-admin"}),
        )
        provider = ModelProvider(req.provider)
        try:
            entry = registry.register(
                display_name=req.display_name,
                runtime_reference=req.runtime_reference,
                provider=provider,
                capabilities=req.capabilities or [],
                version=req.version,
                artifact_digest=req.artifact_digest,
                actor=principal.subject,
                reason=f"registered via API by {principal.subject}",
                deployment_environment=req.deployment_environment,
                tenant_permissions=req.tenant_permissions,
                licensing=__import__("app.model_registry", fromlist=["ModelLicensing"]).ModelLicensing(synthetic_only=req.synthetic_only),
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        request.app.state.audit_sink.append(
            new_event(
                "model.registered", request.state.correlation_id, "synthetic-system", principal.subject,
                "completed", model_id=entry.immutable_id,
            )
        )
        return _entry_to_response(entry)

    @router.get("/capabilities", response_model=list[str])
    def list_capabilities() -> list[str]:
        return [c.value for c in ModelCapability]

    @router.get("/{model_id}", response_model=ModelEntryResponse)
    def get_model(
        model_id: str,
        authorization: str | None = Header(default=None),
    ) -> ModelEntryResponse:
        settings = settings_provider()
        registry = get_registry()
        _principal(settings, authorization, tenant_id="synthetic-system", required_scope="model:read")
        try:
            entry = registry.get(model_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="model not registered") from exc
        return _entry_to_response(entry)

    @router.patch("/{model_id}", response_model=ModelEntryResponse)
    def update_model(
        model_id: str,
        req: ModelUpdateRequest,
        authorization: str | None = Header(default=None),
    ) -> ModelEntryResponse:
        settings = settings_provider()
        registry = get_registry()
        principal = _principal(
            settings, authorization, tenant_id="synthetic-system",
            required_scope="model:write", required_roles=frozenset({"model-admin"}),
        )
        updates: dict[str, object] = {}
        if req.display_name is not None:
            updates["display_name"] = req.display_name
        if req.version is not None:
            updates["version"] = req.version
        if req.artifact_digest is not None:
            updates["artifact_digest"] = req.artifact_digest
        if req.validation_status is not None:
            updates["validation_status"] = ValidationStatus(req.validation_status)
        if req.deployment_environment is not None:
            updates["deployment_environment"] = req.deployment_environment
        if req.tenant_permissions is not None:
            updates["tenant_permissions"] = req.tenant_permissions
        if req.capabilities is not None:
            updates["capabilities"] = req.capabilities
        try:
            entry = registry.update_metadata(model_id, updates=updates, actor=principal.subject, reason="updated via API")
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404 if isinstance(exc, KeyError) else 409, detail=str(exc)) from exc
        return _entry_to_response(entry)

    @router.post("/{model_id}/validate", response_model=dict)
    def validate_model(
        model_id: str,
        req: ModelValidateRequest,
        authorization: str | None = Header(default=None),
    ) -> dict:
        settings = settings_provider()
        registry = get_registry()
        principal = _principal(
            settings, authorization, tenant_id="synthetic-system",
            required_scope="model:write", required_roles=frozenset({"model-admin"}),
        )
        try:
            entry = registry.verify_artifact(model_id, expected_digest=req.expected_digest, actor=principal.subject, reason="validated via API")
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404 if isinstance(exc, KeyError) else 409, detail=str(exc)) from exc
        return {
            "immutable_id": entry.immutable_id,
            "artifact_digest": entry.artifact_digest,
            "sha256_verified": entry.provenance.sha256_verified,
            "validation_status": entry.validation_status.value,
        }

    @router.post("/{model_id}/activate", response_model=ModelEntryResponse)
    def activate_model(
        model_id: str,
        req: ModelLifecycleRequest,
        authorization: str | None = Header(default=None),
    ) -> ModelEntryResponse:
        settings = settings_provider()
        registry = get_registry()
        principal = _principal(
            settings, authorization, tenant_id="synthetic-system",
            required_scope="model:write", required_roles=frozenset({"model-admin"}),
        )
        try:
            entry = registry.activate(model_id, actor=principal.subject, reason=req.reason or "activated via API")
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404 if isinstance(exc, KeyError) else 409, detail=str(exc)) from exc
        return _entry_to_response(entry)

    @router.post("/{model_id}/disable", response_model=ModelEntryResponse)
    def disable_model(
        model_id: str,
        req: ModelLifecycleRequest,
        authorization: str | None = Header(default=None),
    ) -> ModelEntryResponse:
        settings = settings_provider()
        registry = get_registry()
        principal = _principal(
            settings, authorization, tenant_id="synthetic-system",
            required_scope="model:write", required_roles=frozenset({"model-admin"}),
        )
        try:
            entry = registry.disable(model_id, actor=principal.subject, reason=req.reason or "disabled via API")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return _entry_to_response(entry)

    @router.post("/{model_id}/rollback", response_model=ModelEntryResponse)
    def rollback_model(
        model_id: str,
        req: ModelRollbackRequest,
        authorization: str | None = Header(default=None),
    ) -> ModelEntryResponse:
        settings = settings_provider()
        registry = get_registry()
        principal = _principal(
            settings, authorization, tenant_id="synthetic-system",
            required_scope="model:write", required_roles=frozenset({"model-admin"}),
        )
        try:
            entry = registry.rollback_model(model_id, target_version=req.target_version, actor=principal.subject, reason=req.reason or "rolled back via API")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return _entry_to_response(entry)

    @router.get("/{model_id}/health", response_model=dict)
    def model_health(model_id: str, authorization: str | None = Header(default=None)) -> dict:
        settings = settings_provider()
        registry = get_registry()
        _principal(settings, authorization, tenant_id="synthetic-system", required_scope="model:read")
        try:
            entry = registry.get(model_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="model not registered") from exc
        available = registry.validate_runtime_availability(model_id)
        return {
            "immutable_id": model_id,
            "runtime_reference": entry.runtime_reference,
            "provider": entry.provider.value,
            "lifecycle_status": entry.lifecycle_status.value,
            "runtime_available": available,
            "clinical_use_authorized": entry.clinical_approval,
        }

    return router
