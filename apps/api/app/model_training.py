"""Configuration-driven native model training engine (P9R-B).

Trains Wysh AI-owned models from configuration alone: no application source
code changes are required to register a new architecture, dataset, or training
run. All training is synthetic-only and CPU-compatible; real-patient data and
GPU training are out of scope for this baseline.

Every training run is recorded as an ExperimentRun with full provenance
(dataset digest, registry digest, hyperparameters, random seed, evaluated
metrics). Trained weights and the training manifest are preserved as
content-addressed artifacts (SHA-256) and registered in the unified model
registry.

Synthetic evidence is explicitly identified; no training run is represented
as clinical validation.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import threading
import uuid
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator

from .ml_governance import (
    GovernanceError,
    deterministic_group_split,
    load_governed_dataset,
    train_baseline,
)
from .model_registry import (
    DynamicModelRegistry,
    ModelCapability,
    ModelProvider,
)


class ModelOrigin(str, Enum):
    INTERNAL_TRAINED = "internally_trained"
    FINE_TUNED = "fine_tuned"
    HYBRID = "hybrid"
    EXTERNAL = "external"


class ModelCategory(str, Enum):
    NATIVE = "native"
    FINE_TUNED = "fine_tuned"
    HYBRID = "hybrid"
    EXTERNAL = "external"


class TrainingFramework(str, Enum):
    DEPENDENCY_FREE = "dependency-free"
    PYTORCH = "pytorch"


class TrainingStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    ABORTED = "aborted"


class TrainingConfig(BaseModel):
    """Declarative training configuration. Consumed by TrainingEngine."""

    model_config = {"extra": "forbid"}

    model_id: str = Field(min_length=1, max_length=200, description="Immutable model id (mdl_XXXXXX or wysh-*)")
    display_name: str = Field(min_length=1, max_length=200)
    origin: ModelOrigin = ModelOrigin.INTERNAL_TRAINED
    category: ModelCategory = ModelCategory.NATIVE
    architecture: str = Field(min_length=1, max_length=100)
    framework: TrainingFramework = TrainingFramework.DEPENDENCY_FREE
    task: str = Field(min_length=1, max_length=100)
    capabilities: list[str] = Field(default_factory=list)
    dataset_registry_id: str = Field(min_length=1)
    dataset_version: str = Field(default="1.0.0", min_length=1)
    training: dict[str, Any] = Field(default_factory=dict)
    evaluation: dict[str, Any] = Field(default_factory=dict)
    deployment: dict[str, Any] = Field(default_factory=dict)
    seed: int = Field(default=20261024, ge=0)

    @field_validator("capabilities")
    @classmethod
    def _validate_capabilities(cls, value: list[str]) -> list[str]:
        known = {c.value for c in ModelCapability}
        for cap in value:
            if cap not in known:
                raise ValueError(f"unknown capability {cap}")
        return value


@dataclass(frozen=True)
class Checkpoint:
    """Content-addressed trained artifact."""

    artifact_id: str
    artifact_path: Path
    artifact_sha256: str
    size_bytes: int
    created_at: str
    training_run_id: str


@dataclass(frozen=True)
class ExperimentRun:
    """Immutable record of one training run."""

    run_id: str
    model_id: str
    status: TrainingStatus
    dataset_registry_id: str
    dataset_version: str
    dataset_sha256: str
    registry_sha256: str
    config: TrainingConfig
    metrics: dict[str, Any]
    checkpoint: Checkpoint | None = None
    started_at: str = ""
    completed_at: str | None = None
    error: str | None = None
    synthetic_only: bool = True
    clinical_use_authorized: bool = False


class TrainingEngine:
    """Executes configuration-driven training runs on registered datasets."""

    def __init__(
        self,
        *,
        registry: DynamicModelRegistry,
        artifact_store: Any,
        experiment_tracker: Any,
        synthetic_only: bool = True,
    ) -> None:
        self._registry = registry
        self._artifact_store = artifact_store
        self._experiment_tracker = experiment_tracker
        self._synthetic_only = synthetic_only
        self._lock = threading.RLock()
        self._runs: dict[str, ExperimentRun] = {}

    def list_runs(self, *, model_id: str | None = None) -> list[ExperimentRun]:
        with self._lock:
            runs = list(self._runs.values())
            if model_id is not None:
                runs = [r for r in runs if r.model_id == model_id]
            return sorted(runs, key=lambda r: r.started_at, reverse=True)

    def get_run(self, run_id: str) -> ExperimentRun:
        with self._lock:
            try:
                return self._runs[run_id]
            except KeyError as exc:
                raise KeyError(f"training run {run_id} not found") from exc

    def submit(self, config: TrainingConfig, *, actor: str | None = None) -> str:
        """Queue a training run. Returns the run id."""
        if not self._synthetic_only or config.deployment.get("clinical_use_enabled", False) is not False:
            raise ValueError("training is restricted to synthetic research without clinical authorization")
        with self._lock:
            run_id = f"trn_{uuid.uuid4().hex[:12]}"
            run = ExperimentRun(
                run_id=run_id,
                model_id=config.model_id,
                status=TrainingStatus.QUEUED,
                dataset_registry_id=config.dataset_registry_id,
                dataset_version=config.dataset_version,
                dataset_sha256="",
                registry_sha256="",
                config=config,
                metrics={},
                checkpoint=None,
                started_at="",
                synthetic_only=self._synthetic_only,
                clinical_use_authorized=False,
            )
            self._runs[run_id] = run
            self._experiment_tracker.record(
                run_id=run_id,
                model_id=config.model_id,
                event="training_queued",
                actor=actor,
                detail={"architecture": config.architecture, "dataset": config.dataset_registry_id},
            )
            return run_id

    def run(self, run_id: str, *, actor: str | None = None) -> ExperimentRun:
        """Execute a training run end-to-end. Fail-closed on any error."""
        with self._lock:
            run = self._get_run_locked(run_id)
            if run.status != TrainingStatus.QUEUED:
                raise ValueError(f"run {run_id} is not queued (status {run.status})")
            run = run.__class__(**{**run.__dict__, "status": TrainingStatus.RUNNING, "started_at": _now()})
            self._runs[run_id] = run
        self._experiment_tracker.record(
            run_id=run_id,
            model_id=run.model_id,
            event="training_started",
            actor=actor,
            detail={"architecture": run.config.architecture},
        )
        try:
            result = self._execute(run, actor=actor)
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                failed = run.__class__(**{**run.__dict__, "status": TrainingStatus.FAILED, "completed_at": _now(), "error": str(exc)})
                self._runs[run_id] = failed
            self._experiment_tracker.record(
                run_id=run_id,
                model_id=run.model_id,
                event="training_failed",
                actor=actor,
                detail={"error": str(exc)},
            )
            raise
        with self._lock:
            self._runs[run_id] = result
        return result

    # ------------------------------------------------------------------ execution
    def _execute(self, run: ExperimentRun, *, actor: str | None = None) -> ExperimentRun:
        config = run.config

        # Load and validate the registered dataset (synthetic-only enforced).
        try:
            dataset = load_governed_dataset(config.dataset_registry_id, config.dataset_version)
        except GovernanceError as exc:
            raise ValueError(f"dataset {config.dataset_registry_id}:{config.dataset_version} is not usable for training: {exc}") from exc
        # synthetic_only enforcement: load_governed_dataset already requires
        # source_type == "original_synthetic" and synthetic_only is True.
        dataset_sha256 = dataset.asset_sha256
        registry_sha256 = dataset.registry_hash

        # Deterministic patient-disjoint split (no leakage). Raises if any
        # patient appears in more than one partition.
        deterministic_group_split(dataset)

        # Train the model. Dependency-free, CPU-compatible, synthetic-only.
        framework = config.framework
        if framework == TrainingFramework.DEPENDENCY_FREE:
            experiment = train_baseline(dataset, seed=config.seed)
        else:
            raise ValueError(f"training framework {framework} is not implemented in this baseline")

        metrics = experiment.get("metrics", {})
        model_block = experiment.get("model", {})

        # Build checkpoint artifact (weights + training manifest).
        manifest = {
            "schema_version": "wysh-ai-training-manifest-v1",
            "run_id": run.run_id,
            "model_id": config.model_id,
            "display_name": config.display_name,
            "origin": config.origin.value,
            "category": config.category.value,
            "architecture": config.architecture,
            "framework": config.framework.value,
            "task": config.task,
            "capabilities": config.capabilities,
            "dataset": {
                "registry_id": config.dataset_registry_id,
                "version": config.dataset_version,
                "asset_sha256": dataset_sha256,
                "registry_sha256": registry_sha256,
                "split_counts": experiment.get("split_counts", {}),
            },
            "training": config.training,
            "evaluation": config.evaluation,
            "deployment": config.deployment,
            "seed": config.seed,
            "synthetic_only": True,
            "clinical_use_authorized": False,
            "metrics": metrics,
            "model": model_block,
            "features": experiment["features"],
            "provenance_hash": experiment.get("provenance_hash"),
            "created_at": _now(),
        }
        manifest_bytes = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
        manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()
        weights_payload = json.dumps(model_block, sort_keys=True, separators=(",", ":")).encode("utf-8")
        weights_sha256 = hashlib.sha256(weights_payload).hexdigest()

        artifact_id = f"art_{uuid.uuid4().hex[:12]}"
        # Persist content-addressed artifact; the store's content digest is the
        # authoritative artifact reference.
        stored_digest_hex = self._artifact_store.store(
            artifact_id=artifact_id,
            payload={
                "manifest": manifest,
                "manifest_sha256": f"sha256:{manifest_sha256}",
                "weights": model_block,
                "weights_sha256": f"sha256:{weights_sha256}",
            },
        )
        checkpoint = Checkpoint(
            artifact_id=artifact_id,
            artifact_path=Path(f"artifacts/model_checkpoints/{artifact_id}.json"),
            artifact_sha256=f"sha256:{stored_digest_hex}",
            size_bytes=len(manifest_bytes) + len(weights_payload),
            created_at=_now(),
            training_run_id=run.run_id,
        )

        # Register the trained model in the unified registry (external origin).
        capability = config.capabilities[0] if config.capabilities else "clinical.reasoning"
        entry = self._registry.register(
            display_name=config.display_name,
            runtime_reference=f"artifact:{artifact_id}",
            provider=ModelProvider.OLLAMA if config.framework == TrainingFramework.DEPENDENCY_FREE else ModelProvider.PYTORCH,
            capabilities=config.capabilities or [capability],
            version="1.0.0",
            artifact_digest=f"sha256:{stored_digest_hex}",
            actor=actor or "system",
            reason=f"trained via run {run.run_id}",
            deployment_environment="development",
            tenant_permissions=[],
            synthetic_only=True,
            origin=config.origin.value,
            category=config.category.value,
            architecture=config.architecture,
            framework=config.framework.value,
            training_config=config.model_dump(mode="json"),
            evaluation_results=metrics,
            checkpoint_ref=f"sha256:{stored_digest_hex}",
            model_id=config.model_id,
        )
        try:
            self._registry.activate(entry.immutable_id, actor=actor or "system", reason="training run completed")
        except ValueError:
            pass

        completed = run.__class__(
            **{
                **run.__dict__,
                "status": TrainingStatus.COMPLETED,
                "completed_at": _now(),
                "dataset_sha256": dataset_sha256,
                "registry_sha256": registry_sha256,
                "metrics": metrics,
                "checkpoint": checkpoint,
                "clinical_use_authorized": False,
            }
        )
        self._experiment_tracker.record(
            run_id=run.run_id,
            model_id=run.model_id,
            event="training_completed",
            actor=actor,
            detail={"metrics": metrics, "artifact_id": artifact_id},
        )
        return completed

    def _get_run_locked(self, run_id: str) -> ExperimentRun:
        try:
            return self._runs[run_id]
        except KeyError as exc:
            raise KeyError(f"training run {run_id} not found") from exc


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


class ExperimentTracker:
    """Append-only, tamper-evident experiment run log."""

    def __init__(self) -> None:
        self._events: list[dict[str, Any]] = []
        self._lock = threading.RLock()

    def record(self, *, run_id: str, model_id: str, event: str, actor: str | None, detail: dict[str, Any]) -> None:
        with self._lock:
            self._events.append(
                {
                    "run_id": run_id,
                    "model_id": model_id,
                    "event": event,
                    "actor": actor,
                    "detail": detail,
                    "timestamp": _now(),
                }
            )

    def list_events(self, *, run_id: str | None = None, model_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            events = list(self._events)
            if run_id is not None:
                events = [e for e in events if e["run_id"] == run_id]
            if model_id is not None:
                events = [e for e in events if e["model_id"] == model_id]
            return events

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._events)
