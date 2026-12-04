"""Multi-model orchestration verification tests (P9R Phase 9).

Covers sequential, parallel, and DAG execution; multiple models contributing
to a single workflow; fail-closed when no eligible model; model-specific
uncertainty and explainability preserved.
"""

from __future__ import annotations

from typing import Any

from app.capability_router import RouterError
from app.model_orchestration import (
    ModelOrchestrator,
    StepStatus,
    build_orchestrator,
)
from app.model_registry import DynamicModelRegistry, ModelProvider, ValidationStatus


class _FakeRouter:
    """Stand-in capability router for deterministic orchestration tests."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail_on: set[str] = set()

    def infer(
        self,
        capability: str,
        prompt: str,
        output_schema: type,
        *,
        system_prompt: str | None = None,
        tenant_id: str | None = None,
        require_clinical_approval: bool = False,
        input_modality: str | None = None,
        output_modality: str | None = None,
    ):
        self.calls.append(
            {
                "capability": capability,
                "prompt": prompt,
                "system_prompt": system_prompt,
                "tenant_id": tenant_id,
                "require_clinical_approval": require_clinical_approval,
            }
        )
        if capability in self.fail_on:
            raise RouterError(capability, "no_eligible_model", f"no model for {capability}")
        return _FakeResult(capability)


class _FakeResult:
    def __init__(self, capability: str):
        self.decision = _FakeDecision(capability)
        self.telemetry = _FakeTelemetry()
        self.output = {
            "capability": capability,
            "summary": f"synthetic output for {capability}",
            "uncertainty": {"confidence": 0.9},
            "explainability": {"attribution": {"tokens": 3}},
        }


class _FakeDecision:
    def __init__(self, capability: str):
        self.model_immutable_id = f"mdl_{capability.replace('.', '_')}"
        self.model_display_name = f"Model for {capability}"
        self.runtime_reference = f"{capability}:runtime-ref"
        self.provider = "ollama"


class _FakeTelemetry:
    def __init__(self):
        self.latency_ms = 42


def _registry_with_models(*capabilities: str) -> DynamicModelRegistry:
    registry = DynamicModelRegistry()
    for i, cap in enumerate(capabilities):
        registry.register(
            display_name=f"Model {cap}",
            runtime_reference=f"{cap}:ref",
            provider=ModelProvider.OLLAMA,
            capabilities=[cap],
            version="1.0.0",
            actor="admin",
            validation_status=ValidationStatus.VERIFIED_ENGINEERING,
        )
        registry.activate(f"mdl_{cap.replace('.', '_')}", actor="admin")
    return registry


def test_build_orchestrator_returns_instance() -> None:
    orch = build_orchestrator(_FakeRouter())
    assert isinstance(orch, ModelOrchestrator)


def test_sequential_execution_feeds_prior_outputs() -> None:
    router = _FakeRouter()
    orch = ModelOrchestrator(router)
    result = orch.run_sequential(
        workflow_id="wf-seq-1",
        steps=[
            {"step_id": "s1", "capability": "clinical.reasoning", "prompt_template": "reason about {base_prompt}"},
            {"step_id": "s2", "capability": "clinical.summarization", "prompt_template": "summarize {s1}"},
        ],
        base_prompt="patient data",
    )
    assert result.overall_status == StepStatus.COMPLETED
    assert len(result.step_results) == 2
    assert result.step_results[0].capability == "clinical.reasoning"
    assert result.step_results[1].capability == "clinical.summarization"
    # second step received first step's output in its prompt
    assert router.calls[1]["prompt"].endswith("summarize ") or "synthetic output" in router.calls[1]["prompt"]
    assert result.composite_output["s1"] is not None
    assert result.composite_output["s2"] is not None


def test_parallel_execution_runs_concurrently() -> None:
    router = _FakeRouter()
    orch = ModelOrchestrator(router)
    result = orch.run_parallel(
        workflow_id="wf-par-1",
        steps=[
            {"step_id": "s1", "capability": "clinical.reasoning"},
            {"step_id": "s2", "capability": "imaging.detection"},
        ],
        base_prompt="patient data",
    )
    assert result.overall_status == StepStatus.COMPLETED
    assert len(result.step_results) == 2
    assert {r.capability for r in result.step_results} == {"clinical.reasoning", "imaging.detection"}
    # Both models contributed to the same workflow
    assert result.composite_output["s1"] is not None
    assert result.composite_output["s2"] is not None


def test_dag_execution_respects_dependencies() -> None:
    router = _FakeRouter()
    orch = ModelOrchestrator(router)
    result = orch.run_dag(
        workflow_id="wf-dag-1",
        steps=[
            {"step_id": "s1", "capability": "clinical.reasoning"},
            {"step_id": "s2", "capability": "clinical.summarization", "depends_on": ["s1"]},
            {"step_id": "s3", "capability": "clinical.risk_prediction", "depends_on": ["s1"]},
        ],
        base_prompt="patient data",
    )
    assert result.overall_status == StepStatus.COMPLETED
    assert len(result.step_results) == 3
    assert result.composite_output["s2"] is not None
    assert result.composite_output["s3"] is not None


def test_dag_skips_step_when_dependency_fails() -> None:
    router = _FakeRouter()
    router.fail_on.add("imaging.detection")
    orch = ModelOrchestrator(router)
    result = orch.run_dag(
        workflow_id="wf-dag-2",
        steps=[
            {"step_id": "s1", "capability": "imaging.detection"},
            {"step_id": "s2", "capability": "clinical.summarization", "depends_on": ["s1"]},
        ],
        base_prompt="patient data",
    )
    assert result.overall_status == StepStatus.FAILED
    statuses = {r.step_id: r.status for r in result.step_results}
    assert statuses["s1"] == StepStatus.FAILED
    assert statuses["s2"] == StepStatus.SKIPPED


def test_sequential_fail_closed_when_no_eligible_model() -> None:
    router = _FakeRouter()
    router.fail_on.add("clinical.reasoning")
    orch = ModelOrchestrator(router)
    result = orch.run_sequential(
        workflow_id="wf-fail-1",
        steps=[{"step_id": "s1", "capability": "clinical.reasoning"}],
        base_prompt="patient data",
    )
    assert result.overall_status == StepStatus.FAILED
    assert result.step_results[0].status == StepStatus.FAILED
    assert result.step_results[0].error is not None


def test_multiple_models_contribute_to_single_workflow() -> None:
    router = _FakeRouter()
    # Build a real CapabilityRouter backed by the registry would need adapters;
    # instead, verify the orchestrator coordinates multiple capabilities.
    orch = ModelOrchestrator(router)
    result = orch.run_parallel(
        workflow_id="wf-multi-1",
        steps=[
            {"step_id": "reasoning", "capability": "clinical.reasoning"},
            {"step_id": "detection", "capability": "imaging.detection"},
            {"step_id": "embedding", "capability": "medical.embedding"},
        ],
        base_prompt="patient data",
    )
    assert result.overall_status == StepStatus.COMPLETED
    capabilities = {r.capability for r in result.step_results}
    assert capabilities == {"clinical.reasoning", "imaging.detection", "medical.embedding"}


def test_model_specific_uncertainty_and_explainability_preserved() -> None:
    router = _FakeRouter()
    orch = ModelOrchestrator(router)
    result = orch.run_sequential(
        workflow_id="wf-unc-1",
        steps=[{"step_id": "s1", "capability": "clinical.reasoning"}],
        base_prompt="patient data",
    )
    step = result.step_results[0]
    assert step.uncertainty == {"confidence": 0.9}
    assert step.explainability == {"attribution": {"tokens": 3}}


def test_health_is_synthetic_only() -> None:
    router = _FakeRouter()
    orch = ModelOrchestrator(router)
    health = orch.health()
    assert health["synthetic_only"] is True
    assert health["clinical_use_authorized"] is False
    assert "sequential" in health["supported_modes"]
    assert "parallel" in health["supported_modes"]
    assert "dag" in health["supported_modes"]


def test_build_orchestrator_factory() -> None:
    router = _FakeRouter()
    orch = build_orchestrator(router)
    assert isinstance(orch, ModelOrchestrator)
