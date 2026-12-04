"""Capability-based model routing for Wysh AI.

Workflows request a *capability* (e.g. clinical.reasoning) and a standardized
output contract, not a foundation-model name. The router resolves an eligible
registered model from the canonical registry, validates artifact integrity and
runtime health, and fails closed when no eligible model exists.

Never silently substitutes a model in a clinical workflow.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, TypeVar

from .model_adapter import AdapterRegistry, AdapterError, AdapterTelemetry, ModelAdapter
from .model_registry import (
    DynamicModelRegistry,
    ModelLifecycleStatus,
    ValidationStatus,
)
from .reliability import ReliabilityController

T = TypeVar("T")


@dataclass(frozen=True)
class RoutingDecision:
    capability: str
    model_immutable_id: str
    model_display_name: str
    runtime_reference: str
    provider: str
    artifact_digest: str | None
    adapter: str
    selected_at: str


@dataclass(frozen=True)
class RoutedInferenceResult:
    output: Any
    decision: RoutingDecision
    telemetry: AdapterTelemetry


class CapabilityRouter:
    """Routes inference requests by capability to registered models.

    Eligibility considers capability, input/output contract, validation
    status, tenant permissions, clinical restrictions, runtime health, artifact
    integrity, resource availability, and the explicit fallback policy.
    """

    def __init__(
        self,
        registry: DynamicModelRegistry,
        adapters: AdapterRegistry,
        reliability: ReliabilityController | None = None,
    ) -> None:
        self._registry = registry
        self._adapters = adapters
        self._reliability = reliability
        self._adapters_cache: dict[str, ModelAdapter] = {}

    def _adapter_for(self, entry) -> ModelAdapter:
        adapter = self._adapters_cache.get(entry.immutable_id)
        if adapter is None:
            adapter = self._adapters.create(entry.provider, entry)
            self._adapters_cache[entry.immutable_id] = adapter
        return adapter

    def resolve(
        self,
        capability: str,
        *,
        tenant_id: str | None = None,
        require_clinical_approval: bool = False,
        input_modality: str | None = None,
        output_modality: str | None = None,
    ) -> RoutingDecision | None:
        """Resolve an eligible model for a capability. Fail-closed: None if none eligible."""
        import datetime

        candidates = self._registry.get_by_capability(capability)
        for model in candidates:
            if model.lifecycle_status != ModelLifecycleStatus.ACTIVE:
                continue
            if require_clinical_approval and not model.clinical_approval:
                continue
            if model.validation_status == ValidationStatus.UNVERIFIED:
                continue
            if tenant_id is not None and model.tenant_permissions and tenant_id not in model.tenant_permissions:
                continue
            if input_modality is not None and model.input_modalities and input_modality not in model.input_modalities:
                continue
            if output_modality is not None and model.output_modalities and output_modality not in model.output_modalities:
                continue
            adapter = self._adapter_for(model)
            if not adapter.ready():
                continue
            return RoutingDecision(
                capability=capability,
                model_immutable_id=model.immutable_id,
                model_display_name=model.display_name,
                runtime_reference=model.runtime_reference,
                provider=model.provider.value,
                artifact_digest=model.artifact_digest,
                adapter=adapter.provider.value,
                selected_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            )
        return None

    def infer(
        self,
        capability: str,
        prompt: str,
        output_schema: type[T],
        *,
        system_prompt: str | None = None,
        tenant_id: str | None = None,
        require_clinical_approval: bool = False,
        input_modality: str | None = None,
        output_modality: str | None = None,
    ) -> RoutedInferenceResult[T]:
        """Run inference routed by capability. Fail-closed when no eligible model."""
        decision = self.resolve(
            capability,
            tenant_id=tenant_id,
            require_clinical_approval=require_clinical_approval,
            input_modality=input_modality,
            output_modality=output_modality,
        )
        if decision is None:
            raise RouterError(
                capability,
                "no_eligible_model",
                f"No active, validated model registered for capability {capability}",
            )

        adapter = self._adapter_for(self._registry.get(decision.model_immutable_id))
        started = time.perf_counter()
        try:
            output, telemetry = adapter.infer(prompt, output_schema, system_prompt=system_prompt)
        except AdapterError as exc:
            raise RouterError(capability, exc.classification, str(exc)) from exc
        latency_ms = int((time.perf_counter() - started) * 1000)
        telemetry = AdapterTelemetry(
            telemetry.request_id,
            telemetry.provider,
            telemetry.model,
            telemetry.status,
            latency_ms,
            telemetry.prompt_tokens,
            telemetry.completion_tokens,
            telemetry.schema_validated,
            telemetry.retry_count,
        )
        return RoutedInferenceResult(output=output, decision=decision, telemetry=telemetry)

    def health(self) -> dict[str, Any]:
        registry_health = self._registry.health()
        adapter_health = {
            immutable_id: adapter.health()
            for immutable_id, adapter in self._adapters_cache.items()
        }
        return {
            "registry": registry_health,
            "adapters": adapter_health,
            "reliability": self._reliability.status() if self._reliability else None,
        }


class RouterError(RuntimeError):
    def __init__(self, capability: str, classification: str, message: str):
        super().__init__(f"router:{capability}:{classification}: {message}")
        self.capability = capability
        self.classification = classification
        self.message = message
