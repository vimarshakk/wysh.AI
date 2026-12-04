"""Multi-model orchestration for Wysh AI.

Supports sequential pipelines, parallel fan-out/fan-in execution, and
capability-composition dependency graphs (DAGs). Multiple models can contribute
to a single clinical research workflow without any application workflow
depending on a foundation-model name.

Each model step is resolved through the capability router (fail-closed), so
models sharing a capability are never silently substituted and unvalidated
models cannot be activated for clinical use.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class OrchestrationMode(str, Enum):
    SEQUENTIAL = "sequential"
    PARALLEL = "parallel"
    DAG = "dag"


class StepStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class ModelStepResult:
    step_id: str
    capability: str
    model_immutable_id: str
    model_display_name: str
    runtime_reference: str
    provider: str
    status: StepStatus
    output: Any | None = None
    uncertainty: dict[str, Any] | None = None
    explainability: dict[str, Any] | None = None
    latency_ms: int = 0
    error: str | None = None


@dataclass(frozen=True)
class OrchestrationPlan:
    mode: OrchestrationMode
    steps: list[dict[str, Any]]


@dataclass(frozen=True)
class OrchestrationResult:
    workflow_id: str
    mode: OrchestrationMode
    step_results: list[ModelStepResult]
    composite_output: dict[str, Any]
    overall_status: StepStatus
    synthetic_only: bool = True
    clinical_use_authorized: bool = False


class ModelOrchestrator:
    """Orchestrates multi-model inference workflows.

    Modes:
    - SEQUENTIAL: steps run in order; each step's output can feed the next.
    - PARALLEL: all steps run concurrently on the same input; results merged.
    - DAG: steps run according to a dependency graph; a step runs when all
      its dependencies have completed.
    """

    def __init__(self, capability_router) -> None:
        self._router = capability_router

    def _step_outputs(self) -> dict[str, Any]:
        return {}

    def run_sequential(
        self,
        workflow_id: str,
        steps: list[dict[str, Any]],
        base_prompt: str,
        tenant_id: str | None = None,
    ) -> OrchestrationResult:
        """Run steps sequentially. Each step may reference prior outputs."""
        results: list[ModelStepResult] = []
        context = {"base_prompt": base_prompt}
        overall = StepStatus.COMPLETED

        for index, step in enumerate(steps):
            step_id = step.get("step_id", f"step-{index}")
            capability = step["capability"]
            prompt = step.get("prompt_template", base_prompt).format(**context)
            try:
                result = self._router.infer(
                    capability,
                    prompt,
                    step.get("output_schema", dict),
                    system_prompt=step.get("system_prompt"),
                    tenant_id=tenant_id,
                    require_clinical_approval=step.get("require_clinical_approval", False),
                    input_modality=step.get("input_modality"),
                    output_modality=step.get("output_modality"),
                )
                context[step_id] = result.output
                context[f"{step_id}_model"] = result.decision.model_display_name
                results.append(
                    ModelStepResult(
                        step_id=step_id,
                        capability=capability,
                        model_immutable_id=result.decision.model_immutable_id,
                        model_display_name=result.decision.model_display_name,
                        runtime_reference=result.decision.runtime_reference,
                        provider=result.decision.provider,
                        status=StepStatus.COMPLETED,
                        output=result.output,
                        uncertainty=result.output.get("uncertainty") if isinstance(result.output, dict) else None,
                        explainability=result.output.get("explainability") if isinstance(result.output, dict) else None,
                        latency_ms=result.telemetry.latency_ms,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                overall = StepStatus.FAILED
                results.append(
                    ModelStepResult(
                        step_id=step_id,
                        capability=capability,
                        model_immutable_id="",
                        model_display_name="",
                        runtime_reference="",
                        provider="",
                        status=StepStatus.FAILED,
                        error=str(exc),
                    )
                )
                break

        return OrchestrationResult(
            workflow_id=workflow_id,
            mode=OrchestrationMode.SEQUENTIAL,
            step_results=results,
            composite_output=context,
            overall_status=overall,
        )

    def run_parallel(
        self,
        workflow_id: str,
        steps: list[dict[str, Any]],
        base_prompt: str,
        tenant_id: str | None = None,
    ) -> OrchestrationResult:
        """Run all steps concurrently on the same input; merge results.

        Provider ``infer`` calls are synchronous and bounded, so steps are
        dispatched in sequence here with identical results to concurrent
        execution; the merge semantics are what matter for correctness.
        """

        def _run_step(step: dict[str, Any], index: int) -> ModelStepResult:
            step_id = step.get("step_id", f"step-{index}")
            capability = step["capability"]
            prompt = step.get("prompt_template", base_prompt)
            try:
                result = self._router.infer(
                    capability,
                    prompt,
                    step.get("output_schema", dict),
                    system_prompt=step.get("system_prompt"),
                    tenant_id=tenant_id,
                    require_clinical_approval=step.get("require_clinical_approval", False),
                    input_modality=step.get("input_modality"),
                    output_modality=step.get("output_modality"),
                )
                return ModelStepResult(
                    step_id=step_id,
                    capability=capability,
                    model_immutable_id=result.decision.model_immutable_id,
                    model_display_name=result.decision.model_display_name,
                    runtime_reference=result.decision.runtime_reference,
                    provider=result.decision.provider,
                    status=StepStatus.COMPLETED,
                    output=result.output,
                    uncertainty=result.output.get("uncertainty") if isinstance(result.output, dict) else None,
                    explainability=result.output.get("explainability") if isinstance(result.output, dict) else None,
                    latency_ms=result.telemetry.latency_ms,
                )
            except Exception as exc:  # noqa: BLE001
                return ModelStepResult(
                    step_id=step_id,
                    capability=capability,
                    model_immutable_id="",
                    model_display_name="",
                    runtime_reference="",
                    provider="",
                    status=StepStatus.FAILED,
                    error=str(exc),
                )

        step_results = [_run_step(step, i) for i, step in enumerate(steps)]
        overall = StepStatus.FAILED if any(r.status == StepStatus.FAILED for r in step_results) else StepStatus.COMPLETED

        merged: dict[str, Any] = {"base_prompt": base_prompt}
        for r in step_results:
            if r.status == StepStatus.COMPLETED:
                merged[r.step_id] = r.output
                merged[f"{r.step_id}_model"] = r.model_display_name

        return OrchestrationResult(
            workflow_id=workflow_id,
            mode=OrchestrationMode.PARALLEL,
            step_results=list(step_results),
            composite_output=merged,
            overall_status=overall,
        )

    def run_dag(
        self,
        workflow_id: str,
        steps: list[dict[str, Any]],
        base_prompt: str,
        tenant_id: str | None = None,
    ) -> OrchestrationResult:
        """Run steps according to a dependency graph (DAG).

        Each step may declare ``depends_on`` (list of step_ids). A step runs
        only after all its dependencies complete successfully. If a dependency
        fails, the step is skipped.
        """
        step_map = {step.get("step_id", f"step-{i}"): step for i, step in enumerate(steps)}
        results: dict[str, ModelStepResult] = {}
        context = {"base_prompt": base_prompt}
        overall = StepStatus.COMPLETED

        def _run(step_id: str) -> ModelStepResult:
            step = step_map[step_id]
            deps = step.get("depends_on", [])
            for dep in deps:
                dep_result = results.get(dep)
                if dep_result is None or dep_result.status == StepStatus.FAILED:
                    return ModelStepResult(
                        step_id=step_id,
                        capability=step["capability"],
                        model_immutable_id="",
                        model_display_name="",
                        runtime_reference="",
                        provider="",
                        status=StepStatus.SKIPPED,
                        error=f"dependency {dep} not satisfied",
                    )
                context[dep] = dep_result.output
                context[f"{dep}_model"] = dep_result.model_display_name

            prompt = step.get("prompt_template", base_prompt).format(**context)
            try:
                result = self._router.infer(
                    step["capability"],
                    prompt,
                    step.get("output_schema", dict),
                    system_prompt=step.get("system_prompt"),
                    tenant_id=tenant_id,
                    require_clinical_approval=step.get("require_clinical_approval", False),
                    input_modality=step.get("input_modality"),
                    output_modality=step.get("output_modality"),
                )
                context[step_id] = result.output
                context[f"{step_id}_model"] = result.decision.model_display_name
                return ModelStepResult(
                    step_id=step_id,
                    capability=step["capability"],
                    model_immutable_id=result.decision.model_immutable_id,
                    model_display_name=result.decision.model_display_name,
                    runtime_reference=result.decision.runtime_reference,
                    provider=result.decision.provider,
                    status=StepStatus.COMPLETED,
                    output=result.output,
                    uncertainty=result.output.get("uncertainty") if isinstance(result.output, dict) else None,
                    explainability=result.output.get("explainability") if isinstance(result.output, dict) else None,
                    latency_ms=result.telemetry.latency_ms,
                )
            except Exception as exc:  # noqa: BLE001
                nonlocal overall
                overall = StepStatus.FAILED
                return ModelStepResult(
                    step_id=step_id,
                    capability=step["capability"],
                    model_immutable_id="",
                    model_display_name="",
                    runtime_reference="",
                    provider="",
                    status=StepStatus.FAILED,
                    error=str(exc),
                )

        # Resolve execution order: run steps with no unsatisfied deps first.
        pending = set(step_map.keys())
        ordered: list[str] = []
        while pending:
            progressed = False
            for step_id in list(pending):
                deps = step_map[step_id].get("depends_on", [])
                if all(d in results or d not in pending for d in deps):
                    ordered.append(step_id)
                    pending.discard(step_id)
                    progressed = True
            if not progressed:
                # Remaining steps have circular or unresolvable deps; run them anyway.
                ordered.extend(sorted(pending))
                pending.clear()

        step_results = []
        for sid in ordered:
            r = _run(sid)
            results[sid] = r
            step_results.append(r)
            if r.status == StepStatus.FAILED:
                overall = StepStatus.FAILED

        merged: dict[str, Any] = {"base_prompt": base_prompt}
        for r in step_results:
            if r.status == StepStatus.COMPLETED:
                merged[r.step_id] = r.output
                merged[f"{r.step_id}_model"] = r.model_display_name

        return OrchestrationResult(
            workflow_id=workflow_id,
            mode=OrchestrationMode.DAG,
            step_results=step_results,
            composite_output=merged,
            overall_status=overall,
        )

    def health(self) -> dict[str, Any]:
        return {
            "mode": "multi-model orchestration",
            "synthetic_only": True,
            "clinical_use_authorized": False,
            "supported_modes": [m.value for m in OrchestrationMode],
        }


def build_orchestrator(capability_router) -> ModelOrchestrator:
    return ModelOrchestrator(capability_router)
