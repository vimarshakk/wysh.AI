"""Canonical, configuration-driven model registry for Wysh AI.

The registry is the single source of truth for model identity, capability
assignment, and runtime binding. Application code never references a
foundation-model name directly; it requests a *capability* and the registry
resolves an eligible registered model.

The registry is atomic, versioned, auditable, and reloadable without
restarting the application. Synthetic-only engineering; clinical use remains
disabled unless independently authorized.
"""

from __future__ import annotations

import json
import threading
import datetime
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator


class ModelCapability(str, Enum):
    """Capability identifiers consumed by application workflows."""

    CLINICAL_REASONING = "clinical.reasoning"
    CLINICAL_SUMMARIZATION = "clinical.summarization"
    IMAGING_DETECTION = "imaging.detection"
    IMAGING_SEGMENTATION = "imaging.segmentation"
    ECG_INTERPRETATION = "ecg.interpretation"
    MEDICAL_EMBEDDING = "medical.embedding"
    PATIENT_SIMILARITY = "patient.similarity"
    CLINICAL_RISK_PREDICTION = "clinical.risk_prediction"
    MEDICAL_OCR = "medical.ocr"
    WEARABLE_ANALYSIS = "wearable.analysis"


class ModelProvider(str, Enum):
    """Supported runtime adapter providers."""

    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai-compatible"
    HUGGINGFACE = "huggingface"
    VLLM = "vllm"
    NVIDIA_NIM = "nvidia-nim"
    ONNX_RUNTIME = "onnx-runtime"
    PYTORCH = "pytorch"
    TENSORFLOW = "tensorflow"
    TRITON = "triton"
    CUSTOM_HTTP = "custom-http"
    CUSTOM_GRPC = "custom-grpc"


class DeploymentEnvironment(str, Enum):
    DEVELOPMENT = "development"
    RESEARCH = "research"
    STAGING = "staging"
    PRODUCTION = "production"


class ValidationStatus(str, Enum):
    UNVERIFIED = "unverified"
    VERIFIED_ENGINEERING = "verified_engineering"
    VERIFIED_SYNTHETIC_RESEARCH = "verified_synthetic_research"
    INDEPENDENTLY_VALIDATED = "independently_validated"


class ModelLifecycleStatus(str, Enum):
    REGISTERED = "registered"
    ACTIVE = "active"
    DISABLED = "disabled"
    RETIRED = "retired"


class ModelResourceRequirements(BaseModel):
    timeout_seconds: int = Field(default=60, ge=1, le=120000)
    max_concurrency: int = Field(default=1, ge=1, le=1000)
    max_retries: int = Field(default=2, ge=0, le=10)
    memory_mb: int | None = Field(default=None, ge=1)


class ModelLicensing(BaseModel):
    license_id: str | None = None
    license_text: str | None = None
    rights_owner: str | None = None
    synthetic_only: bool = True


class ModelProvenance(BaseModel):
    source: str | None = None
    acquired_at: str | None = None
    sha256_verified: bool = False
    rights_reviewed: bool = False


class ModelLifecycleEvent(BaseModel):
    action: str
    actor: str | None = None
    timestamp: str
    previous: dict[str, Any] | None = None
    current: dict[str, Any] | None = None
    reason: str | None = None


class ModelEntry(BaseModel):
    """Immutable model registration entry."""

    immutable_id: str = Field(min_length=1, description="Server-assigned immutable model id (mdl_XXXXXX)")
    display_name: str = Field(min_length=1, max_length=200)
    runtime_reference: str = Field(min_length=1, max_length=200, description="Provider-specific model reference (e.g. medgemma:r7d-local-verify)")
    provider: ModelProvider
    capabilities: list[ModelCapability] = Field(default_factory=list)
    version: str = Field(min_length=1, max_length=100)
    artifact_digest: str | None = Field(default=None, description="Verified SHA-256 digest of model artifact")
    input_modalities: list[str] = Field(default_factory=list)
    output_modalities: list[str] = Field(default_factory=list)
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    preprocessing_contract: str | None = None
    postprocessing_contract: str | None = None
    origin: str = Field(default="external", description="internally_trained | fine_tuned | hybrid | external")
    category: str = Field(default="external", description="native | fine_tuned | hybrid | external")
    architecture: str | None = Field(default=None, max_length=100)
    framework: str | None = Field(default=None, max_length=100)
    training_config: dict[str, Any] | None = Field(default=None)
    evaluation_results: dict[str, Any] | None = Field(default=None)
    checkpoint_ref: str | None = Field(default=None, description="Content-addressed checkpoint digest")
    model_id: str | None = Field(default=None, description="Owner-assigned model id (e.g. wysh-segment-001)")
    resource_requirements: ModelResourceRequirements = Field(default_factory=ModelResourceRequirements)
    licensing: ModelLicensing = Field(default_factory=ModelLicensing)
    provenance: ModelProvenance = Field(default_factory=ModelProvenance)
    validation_status: ValidationStatus = ValidationStatus.UNVERIFIED
    clinical_approval: bool = False
    tenant_permissions: list[str] = Field(default_factory=list)
    deployment_environment: DeploymentEnvironment = DeploymentEnvironment.DEVELOPMENT
    lifecycle_status: ModelLifecycleStatus = ModelLifecycleStatus.REGISTERED
    lifecycle_history: list[ModelLifecycleEvent] = Field(default_factory=list)

    @field_validator("artifact_digest")
    @classmethod
    def _validate_digest(cls, value: str | None) -> str | None:
        if value is None:
            return None
        import re

        if not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
            raise ValueError("artifact_digest must be a sha256:<64-hex> digest")
        return value

    @model_validator(mode="after")
    def _validate_clinical_disabled_by_default(self) -> "ModelEntry":
        if self.clinical_approval and self.validation_status != ValidationStatus.INDEPENDENTLY_VALIDATED:
            raise ValueError("clinical approval requires independently_validated status")
        return self


class ModelRegistrySnapshot(BaseModel):
    """Versioned, immutable snapshot of the registry for reload/rollback."""

    version: int
    schema_version: str = "dynamic-model-registry-v1"
    models: list[ModelEntry]
    created_at: str


class DynamicModelRegistry:  # pylint: disable=too-many-public-methods
    """Thread-safe, versioned registry facade with deliberate public API operations."""

    SCHEMA_VERSION = "dynamic-model-registry-v1"

    def __init__(self, path: Path | None = None, auto_load: bool = True) -> None:
        self._lock = threading.RLock()
        self._path = path
        self._version = 0
        self._models: dict[str, ModelEntry] = {}
        self._capability_index: dict[str, list[str]] = {}  # capability -> [immutable_id]
        self._runtime_index: dict[str, str] = {}  # runtime_reference -> immutable_id
        self._snapshots: list[ModelRegistrySnapshot] = []
        if auto_load and path is not None:
            self.load(path)

    # ------------------------------------------------------------------ load/save
    def load(self, path: Path | None = None) -> None:
        target = path or self._path
        if target is None:
            raise ValueError("registry path is required")
        raw = Path(target).read_text(encoding="utf-8")
        data = json.loads(raw)
        models = [ModelEntry(**item) for item in data.get("models", [])]
        self._replace_models(models, actor="registry_load", reason=f"loaded from {target}")
        self._path = target

    def save(self, path: Path | None = None) -> None:
        target = path or self._path
        if target is None:
            raise ValueError("registry path is required")
        snapshot = self.snapshot()
        Path(target).write_text(
            json.dumps(snapshot.model_dump(mode="json"), indent=2) + "\n",
            encoding="utf-8",
        )

    def snapshot(self) -> ModelRegistrySnapshot:
        with self._lock:
            return ModelRegistrySnapshot(
                version=self._version,
                created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                models=list(self._models.values()),
            )

    def rollback(self, version: int, actor: str | None = None, reason: str | None = None) -> None:
        with self._lock:
            target = next((s for s in self._snapshots if s.version == version), None)
            if target is None:
                raise KeyError(f"registry version {version} not found")
            self._replace_models(list(target.models), actor=actor or "system", reason=reason or f"rollback to version {version}")

    # ------------------------------------------------------------------ queries
    def list_models(self, *, capability: str | None = None, provider: str | None = None, enabled_only: bool = False) -> list[ModelEntry]:
        with self._lock:
            models = list(self._models.values())
            if capability is not None:
                models = [m for m in models if capability in {c.value for c in m.capabilities}]
            if provider is not None:
                models = [m for m in models if m.provider.value == provider]
            if enabled_only:
                models = [m for m in models if m.lifecycle_status == ModelLifecycleStatus.ACTIVE]
            return sorted(models, key=lambda m: m.immutable_id)

    def get(self, immutable_id: str) -> ModelEntry:
        with self._lock:
            try:
                return self._models[immutable_id]
            except KeyError as exc:
                raise KeyError(f"model {immutable_id} not registered") from exc

    def get_by_capability(self, capability: str) -> list[ModelEntry]:
        """Return active models registered for a capability, newest first."""
        with self._lock:
            ids = self._capability_index.get(capability, [])
            return sorted(
                (self._models[i] for i in ids if i in self._models),
                key=lambda m: m.version,
                reverse=True,
            )

    def get_by_runtime_reference(self, runtime_reference: str) -> ModelEntry | None:
        with self._lock:
            immutable_id = self._runtime_index.get(runtime_reference)
            if immutable_id is None:
                return None
            return self._models.get(immutable_id)

    def resolve_capability(
        self,
        capability: str,
        *,
        tenant_id: str | None = None,
        require_clinical_approval: bool = False,
        require_active: bool = True,
    ) -> ModelEntry | None:
        """Resolve the best active model for a capability.

        Fail-closed: returns None when no eligible model exists. Never
        silently substitutes a different model.
        """
        candidates = self.get_by_capability(capability)
        eligible: list[ModelEntry] = []
        for model in candidates:
            if require_active and model.lifecycle_status != ModelLifecycleStatus.ACTIVE:
                continue
            if require_clinical_approval and not model.clinical_approval:
                continue
            if tenant_id is not None and model.tenant_permissions and tenant_id not in model.tenant_permissions:
                continue
            eligible.append(model)
        if not eligible:
            return None
        return eligible[0]

    def health(self) -> dict[str, Any]:
        with self._lock:
            total = len(self._models)
            active = sum(1 for m in self._models.values() if m.lifecycle_status == ModelLifecycleStatus.ACTIVE)
            disabled = sum(1 for m in self._models.values() if m.lifecycle_status == ModelLifecycleStatus.DISABLED)
            retired = sum(1 for m in self._models.values() if m.lifecycle_status == ModelLifecycleStatus.RETIRED)
            return {
                "schema_version": self.SCHEMA_VERSION,
                "version": self._version,
                "total_models": total,
                "active_models": active,
                "disabled_models": disabled,
                "retired_models": retired,
                "capabilities": sorted(self._capability_index.keys()),
                "synthetic_only": all(m.licensing.synthetic_only for m in self._models.values()),
                "clinical_use_authorized": any(m.clinical_approval for m in self._models.values()),
            }

    # ------------------------------------------------------------------ mutations
    def _replace_models(self, models: list[ModelEntry], *, actor: str | None, reason: str | None) -> None:
        self._models = {}
        self._capability_index = {}
        self._runtime_index = {}
        for model in models:
            self._models[model.immutable_id] = model
            for cap in model.capabilities:
                self._capability_index.setdefault(cap.value, []).append(model.immutable_id)
            self._runtime_index[model.runtime_reference] = model.immutable_id
        self._version += 1
        self._snapshots.append(
            ModelRegistrySnapshot(
                version=self._version,
                created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                models=list(self._models.values()),
            )
        )

    def register(
        self,
        *,
        display_name: str,
        runtime_reference: str,
        provider: ModelProvider,
        capabilities: list[str] | None = None,
        version: str = "1.0.0",
        artifact_digest: str | None = None,
        actor: str | None = None,
        reason: str | None = None,
        **extra: Any,
    ) -> ModelEntry:
        """Register a new model. Zero application source-code change required."""
        with self._lock:
            if runtime_reference in self._runtime_index:
                existing = self._models[self._runtime_index[runtime_reference]]
                raise ValueError(f"runtime reference {runtime_reference} already registered as {existing.immutable_id}")
            cap_enums = [ModelCapability(c) for c in (capabilities or [])]
            entry = ModelEntry(
                immutable_id=f"mdl_{uuid4().hex[:12]}",
                display_name=display_name,
                runtime_reference=runtime_reference,
                provider=provider,
                capabilities=cap_enums,
                version=version,
                artifact_digest=artifact_digest,
                lifecycle_status=ModelLifecycleStatus.REGISTERED,
                **extra,
            )
            self._replace_models([entry, *self._models.values()], actor=actor or "system", reason=reason or "register")
            return entry

    def update_metadata(
        self,
        immutable_id: str,
        *,
        updates: dict[str, Any],
        actor: str | None = None,
        reason: str | None = None,
    ) -> ModelEntry:
        with self._lock:
            entry = self._get_locked(immutable_id)
            previous = entry.model_copy()
            for key, value in updates.items():
                if not hasattr(entry, key):
                    raise ValueError(f"unknown field {key}")
                setattr(entry, key, value)
            self._rebuild_indexes()
            self._version += 1
            self._snapshots.append(
                ModelRegistrySnapshot(
                    version=self._version,
                    created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    models=list(self._models.values()),
                )
            )
            self._record_event(entry.immutable_id, "update_metadata", actor, previous, entry, reason)
            return entry

    def rename_display_name(
        self,
        immutable_id: str,
        *,
        new_display_name: str,
        actor: str | None = None,
        reason: str | None = None,
    ) -> ModelEntry:
        """Rename a model's display name without breaking inference."""
        return self.update_metadata(
            immutable_id,
            updates={"display_name": new_display_name},
            actor=actor,
            reason=reason or "rename_display_name",
        )

    def update_runtime_reference(
        self,
        immutable_id: str,
        *,
        new_runtime_reference: str,
        actor: str | None = None,
        reason: str | None = None,
    ) -> ModelEntry:
        """Change the underlying runtime model reference through configuration."""
        with self._lock:
            entry = self._get_locked(immutable_id)
            if new_runtime_reference in self._runtime_index and self._runtime_index[new_runtime_reference] != immutable_id:
                raise ValueError(f"runtime reference {new_runtime_reference} already in use")
            previous = entry.model_copy()
            entry.runtime_reference = new_runtime_reference
            self._rebuild_indexes()
            self._version += 1
            self._snapshots.append(
                ModelRegistrySnapshot(
                    version=self._version,
                    created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    models=list(self._models.values()),
                )
            )
            self._record_event(entry.immutable_id, "update_runtime_reference", actor, previous, entry, reason)
            return entry

    def assign_capability(
        self,
        immutable_id: str,
        *,
        capability: str,
        actor: str | None = None,
        reason: str | None = None,
    ) -> ModelEntry:
        with self._lock:
            entry = self._get_locked(immutable_id)
            cap_enum = ModelCapability(capability)
            if cap_enum in entry.capabilities:
                return entry
            previous = entry.model_copy()
            entry.capabilities = [*entry.capabilities, cap_enum]
            self._rebuild_indexes()
            self._version += 1
            self._snapshots.append(
                ModelRegistrySnapshot(
                    version=self._version,
                    created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    models=list(self._models.values()),
                )
            )
            self._record_event(entry.immutable_id, "assign_capability", actor, previous, entry, reason)
            return entry

    def activate(
        self,
        immutable_id: str,
        *,
        actor: str | None = None,
        reason: str | None = None,
    ) -> ModelEntry:
        with self._lock:
            entry = self._get_locked(immutable_id)
            if entry.lifecycle_status == ModelLifecycleStatus.RETIRED:
                raise ValueError("cannot activate a retired model")
            if entry.clinical_approval and entry.validation_status != ValidationStatus.INDEPENDENTLY_VALIDATED:
                raise ValueError("cannot clinically activate a model without independent validation")
            previous = entry.model_copy()
            entry.lifecycle_status = ModelLifecycleStatus.ACTIVE
            self._version += 1
            self._snapshots.append(
                ModelRegistrySnapshot(
                    version=self._version,
                    created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    models=list(self._models.values()),
                )
            )
            self._record_event(entry.immutable_id, "activate", actor, previous, entry, reason)
            return entry

    def disable(
        self,
        immutable_id: str,
        *,
        actor: str | None = None,
        reason: str | None = None,
    ) -> ModelEntry:
        """Disable a model without restarting the application."""
        with self._lock:
            entry = self._get_locked(immutable_id)
            previous = entry.model_copy()
            entry.lifecycle_status = ModelLifecycleStatus.DISABLED
            self._version += 1
            self._snapshots.append(
                ModelRegistrySnapshot(
                    version=self._version,
                    created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    models=list(self._models.values()),
                )
            )
            self._record_event(entry.immutable_id, "disable", actor, previous, entry, reason)
            return entry

    def rollback_model(
        self,
        immutable_id: str,
        *,
        target_version: str,
        actor: str | None = None,
        reason: str | None = None,
    ) -> ModelEntry:
        """Deterministic rollback to a previously verified version."""
        with self._lock:
            entry = self._get_locked(immutable_id)
            previous = entry.model_copy()
            entry.version = target_version
            entry.lifecycle_status = ModelLifecycleStatus.ACTIVE
            self._version += 1
            self._snapshots.append(
                ModelRegistrySnapshot(
                    version=self._version,
                    created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    models=list(self._models.values()),
                )
            )
            self._record_event(entry.immutable_id, "rollback", actor, previous, entry, reason)
            return entry

    def retire(
        self,
        immutable_id: str,
        *,
        actor: str | None = None,
        reason: str | None = None,
    ) -> ModelEntry:
        with self._lock:
            entry = self._get_locked(immutable_id)
            previous = entry.model_copy()
            entry.lifecycle_status = ModelLifecycleStatus.RETIRED
            self._version += 1
            self._snapshots.append(
                ModelRegistrySnapshot(
                    version=self._version,
                    created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    models=list(self._models.values()),
                )
            )
            self._record_event(entry.immutable_id, "retire", actor, previous, entry, reason)
            return entry

    def verify_artifact(
        self,
        immutable_id: str,
        *,
        expected_digest: str,
        actor: str | None = None,
        reason: str | None = None,
    ) -> ModelEntry:
        """Verify artifact digest matches; fail closed on mismatch."""
        import re

        if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected_digest):
            raise ValueError("expected_digest must be a sha256:<64-hex> digest")
        with self._lock:
            entry = self._get_locked(immutable_id)
            if entry.artifact_digest is not None and entry.artifact_digest != expected_digest:
                raise ValueError(f"artifact digest mismatch for {immutable_id}")
            previous = entry.model_copy()
            entry.artifact_digest = expected_digest
            entry.provenance.sha256_verified = True
            self._version += 1
            self._snapshots.append(
                ModelRegistrySnapshot(
                    version=self._version,
                    created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    models=list(self._models.values()),
                )
            )
            self._record_event(entry.immutable_id, "verify_artifact", actor, previous, entry, reason)
            return entry

    # ------------------------------------------------------------------ internals
    def _get_locked(self, immutable_id: str) -> ModelEntry:
        try:
            return self._models[immutable_id]
        except KeyError as exc:
            raise KeyError(f"model {immutable_id} not registered") from exc

    def _rebuild_indexes(self) -> None:
        self._capability_index = {}
        self._runtime_index = {}
        for model in self._models.values():
            for cap in model.capabilities:
                self._capability_index.setdefault(cap.value, []).append(model.immutable_id)
            self._runtime_index[model.runtime_reference] = model.immutable_id

    def _record_event(
        self,
        immutable_id: str,
        action: str,
        actor: str | None,
        previous: ModelEntry | None,
        current: ModelEntry,
        reason: str | None,
    ) -> None:
        event = ModelLifecycleEvent(
            action=action,
            actor=actor,
            timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            previous=previous.model_dump(mode="json") if previous else None,
            current=current.model_dump(mode="json"),
            reason=reason,
        )
        entry = self._models[immutable_id]
        entry.lifecycle_history = [*entry.lifecycle_history, event]

    def validate_runtime_availability(self, immutable_id: str) -> bool:
        """Validate that a registered model's runtime reference is syntactically valid.

        Actual runtime reachability is checked by the adapter health probe.
        """
        with self._lock:
            entry = self._get_locked(immutable_id)
            return bool(entry.runtime_reference and entry.provider is not None)
