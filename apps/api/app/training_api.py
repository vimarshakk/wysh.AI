"""Authenticated training and evaluation API (P9R-B / P9R-C).

Endpoints for submitting and executing configuration-driven training runs and
for running deterministic model evaluations. All state lives in app state
(DynamicModelRegistry, TrainingEngine, EvaluationEngine, ModelArtifactStore);
no application source code references foundation-model names.

RBAC:
- Reads require ``model:read`` scope.
- Training runs and evaluations require ``model:write`` scope and the
  ``model-admin`` role.
- All mutations are synthetic-only; clinical use remains disabled.
"""

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .audit import new_event
from .auth import AuthError, verify_bearer_token
from .config import Settings
from .model_evaluation import EvaluationEngine
from .model_registry import DynamicModelRegistry
from .model_training import TrainingEngine, TrainingConfig
from .model_artifact_store import ModelArtifactStore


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
        raise HTTPException(status_code=401, detail="training authorization failed") from exc
    if required_roles is not None and not principal.roles.intersection(required_roles):
        raise HTTPException(status_code=403, detail="model admin role required")
    return principal


class TrainingRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    config: TrainingConfig


class TrainingRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    run_id: str
    model_id: str
    status: str
    dataset_registry_id: str
    dataset_version: str
    synthetic_only: bool
    clinical_use_authorized: bool


class TrainingRunDetail(TrainingRunResponse):
    metrics: dict[str, Any]
    checkpoint: dict[str, Any] | None = None
    started_at: str
    completed_at: str | None = None
    error: str | None = None


class EvaluationClassificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model_id: str = Field(min_length=1)
    dataset_registry_id: str = Field(min_length=1)
    dataset_version: str = Field(default="1.0.0", min_length=1)
    dataset_sha256: str
    labels: list[int]
    probabilities: list[float]
    threshold: float = Field(default=0.5, ge=0.0, le=1.0)


class EvaluationSegmentationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model_id: str = Field(min_length=1)
    dataset_registry_id: str = Field(min_length=1)
    dataset_version: str = Field(default="1.0.0", min_length=1)
    dataset_sha256: str
    ground_truth_masks: list[list[list[int]]]
    predicted_masks: list[list[list[int]]]


class EvaluationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    evaluation_id: str
    model_id: str
    evaluation_type: str
    status: str
    dataset_registry_id: str
    dataset_version: str
    synthetic_only: bool
    clinical_use_authorized: bool


def _run_to_response(run) -> TrainingRunDetail:
    checkpoint = None
    if run.checkpoint is not None:
        checkpoint = {
            "artifact_id": run.checkpoint.artifact_id,
            "artifact_sha256": run.checkpoint.artifact_sha256,
            "size_bytes": run.checkpoint.size_bytes,
            "created_at": run.checkpoint.created_at,
            "training_run_id": run.checkpoint.training_run_id,
        }
    return TrainingRunDetail(
        run_id=run.run_id,
        model_id=run.model_id,
        status=run.status.value,
        dataset_registry_id=run.dataset_registry_id,
        dataset_version=run.dataset_version,
        synthetic_only=run.synthetic_only,
        clinical_use_authorized=run.clinical_use_authorized,
        metrics=run.metrics,
        checkpoint=checkpoint,
        started_at=run.started_at,
        completed_at=run.completed_at,
        error=run.error,
    )


def _eval_to_response(result) -> EvaluationResponse:
    return EvaluationResponse(
        evaluation_id=result.evaluation_id,
        model_id=result.model_id,
        evaluation_type=result.evaluation_type.value,
        status=result.status.value,
        dataset_registry_id=result.dataset_registry_id,
        dataset_version=result.dataset_version,
        synthetic_only=result.synthetic_only,
        clinical_use_authorized=result.clinical_use_authorized,
    )


def build_training_api(
    settings_provider: Callable[[], Settings],
    get_training_engine: Callable[[], TrainingEngine],
    get_evaluation_engine: Callable[[], EvaluationEngine],
    get_registry: Callable[[], DynamicModelRegistry],
    get_artifact_store: Callable[[], ModelArtifactStore],
) -> APIRouter:
    router = APIRouter(prefix="/v1/training", tags=["Model training"])

    @router.post("/runs", response_model=TrainingRunResponse, status_code=201)
    def submit_run(
        request: Request,
        req: TrainingRunRequest,
        authorization: str | None = Header(default=None),
    ) -> TrainingRunResponse:
        settings = settings_provider()
        engine = get_training_engine()
        principal = _principal(
            settings, authorization, tenant_id="synthetic-system",
            required_scope="model:write", required_roles=frozenset({"model-admin"}),
        )
        run_id = engine.submit(req.config, actor=principal.subject)
        run = engine.get_run(run_id)
        request.app.state.audit_sink.append(
            new_event(
                "training.run.submitted", request.state.correlation_id, "synthetic-system", principal.subject,
                "completed", model_id=run.model_id,
            )
        )
        return TrainingRunResponse(
            run_id=run.run_id,
            model_id=run.model_id,
            status=run.status.value,
            dataset_registry_id=run.dataset_registry_id,
            dataset_version=run.dataset_version,
            synthetic_only=run.synthetic_only,
            clinical_use_authorized=run.clinical_use_authorized,
        )

    @router.post("/runs/{run_id}/execute", response_model=TrainingRunDetail)
    def execute_run(
        run_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> TrainingRunDetail:
        settings = settings_provider()
        engine = get_training_engine()
        principal = _principal(
            settings, authorization, tenant_id="synthetic-system",
            required_scope="model:write", required_roles=frozenset({"model-admin"}),
        )
        try:
            run = engine.run(run_id, actor=principal.subject)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="training run not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _run_to_response(run)

    @router.get("/runs/{run_id}", response_model=TrainingRunDetail)
    def get_run(run_id: str, authorization: str | None = Header(default=None)) -> TrainingRunDetail:
        settings = settings_provider()
        engine = get_training_engine()
        _principal(settings, authorization, tenant_id="synthetic-system", required_scope="model:read")
        try:
            run = engine.get_run(run_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="training run not found") from exc
        return _run_to_response(run)

    @router.get("/runs", response_model=list[TrainingRunResponse])
    def list_runs(
        authorization: str | None = Header(default=None),
        model_id: str | None = Header(default=None, alias="X-Model-Id"),
    ) -> list[TrainingRunResponse]:
        settings = settings_provider()
        engine = get_training_engine()
        _principal(settings, authorization, tenant_id="synthetic-system", required_scope="model:read")
        runs = engine.list_runs(model_id=model_id)
        return [
            TrainingRunResponse(
                run_id=r.run_id,
                model_id=r.model_id,
                status=r.status.value,
                dataset_registry_id=r.dataset_registry_id,
                dataset_version=r.dataset_version,
                synthetic_only=r.synthetic_only,
                clinical_use_authorized=r.clinical_use_authorized,
            )
            for r in runs
        ]

    @router.post("/evaluation/classification", response_model=EvaluationResponse)
    def evaluate_classification(
        request: Request,
        req: EvaluationClassificationRequest,
        authorization: str | None = Header(default=None),
    ) -> EvaluationResponse:
        settings = settings_provider()
        eval_engine = get_evaluation_engine()
        principal = _principal(
            settings, authorization, tenant_id="synthetic-system",
            required_scope="model:write", required_roles=frozenset({"model-admin"}),
        )
        try:
            result = eval_engine.evaluate_classification(
                model_id=req.model_id,
                dataset_registry_id=req.dataset_registry_id,
                dataset_version=req.dataset_version,
                dataset_sha256=req.dataset_sha256,
                labels=req.labels,
                probabilities=req.probabilities,
                threshold=req.threshold,
                actor=principal.subject,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _eval_to_response(result)

    @router.post("/evaluation/segmentation", response_model=EvaluationResponse)
    def evaluate_segmentation(
        request: Request,
        req: EvaluationSegmentationRequest,
        authorization: str | None = Header(default=None),
    ) -> EvaluationResponse:
        settings = settings_provider()
        eval_engine = get_evaluation_engine()
        principal = _principal(
            settings, authorization, tenant_id="synthetic-system",
            required_scope="model:write", required_roles=frozenset({"model-admin"}),
        )
        try:
            result = eval_engine.evaluate_segmentation(
                model_id=req.model_id,
                dataset_registry_id=req.dataset_registry_id,
                dataset_version=req.dataset_version,
                dataset_sha256=req.dataset_sha256,
                ground_truth_masks=req.ground_truth_masks,
                predicted_masks=req.predicted_masks,
                actor=principal.subject,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _eval_to_response(result)

    @router.get("/evaluation/{evaluation_id}", response_model=EvaluationResponse)
    def get_evaluation(evaluation_id: str, authorization: str | None = Header(default=None)) -> EvaluationResponse:
        settings = settings_provider()
        eval_engine = get_evaluation_engine()
        _principal(settings, authorization, tenant_id="synthetic-system", required_scope="model:read")
        try:
            result = eval_engine.get(evaluation_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="evaluation not found") from exc
        return _eval_to_response(result)

    return router
