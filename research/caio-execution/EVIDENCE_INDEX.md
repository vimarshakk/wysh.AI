# Wysh AI — CAIO Evidence Index

Sanitized evidence references for completed and in-progress work. No PHI, credentials, scans, or patient identifiers stored here. Synthetic evidence is explicitly identified.

Current integration branch: `feat/p0-p8-consolidation` @ `4cb3770`

## CI and regression evidence

| Artifact | Path | Status | Notes |
|----------|------|--------|-------|
| Backend test suite | `apps/api/tests/` | 559 passed | Local run on `4cb3770` |
| Objective gate | `artifacts/objective-gate/objective-gate.json` | `PASS_WITH_BOUNDARIES` | `scripts/run_objective_gate.py` |
| WyshCare AI bridge gate | `artifacts/integration/wyshcare-ai-bridge-gate.json` | PASS | `scripts/run_bridge_contract_gate.py` |
| WyshCare emulator lane | `artifacts/integration/wyshcare-emulator-lane.json` | PASS | `scripts/run_wyshcare_emulator_lane.py` |
| Authorization parity gate | `artifacts/integration/wyshcare-authorization-parity.json` | PASS | `scripts/run_wyshcare_authorization_parity_gate.py` |
| World-class synthetic E2E | inline (worldclass-synthetic-e2e) | PASS | `scripts/run_worldclass_synthetic_e2e.py` |
| MedGemma live gate (R7D) | `artifacts/r7-test-evidence/r7d-live-medgemma-gate.json` | PASS | Real MedGemma inference on synthetic clinical inputs; no fallback; digest verified before/after |

## P0–P8 closure evidence

| Phase | Key evidence files |
|-------|-------------------|
| P0–P4 | `apps/api/tests/`, `docs/SECURITY.md`, `docs/PLATFORM_ARCHITECTURE.md`, `.github/workflows/ci.yml` |
| P5 | `app/signed_model_artifacts.py`, `app/model_artifacts.py`, `tests/test_signed_model_artifacts.py`, `tests/test_model_artifacts.py`, `tests/test_artifact_lifecycle.py`, `tests/test_artifact_store.py` |
| P6 | `app/dataset_foundation/`, `app/dataset_integrity.py`, `tests/test_dataset_integrity.py`, `research/datasets/` |
| P7 | `tests/test_p7_research_diagnostics.py`, `tests/test_p7_statistical_stress.py`, `tests/test_supervised_baseline_v2.py`, `artifacts/`, `research/models/real-world-evidence-v1.json` |
| P8 | `app/research_inference_api.py`, `tests/test_research_inference_api.py`, `app/research_revision_store.py` |

## P9–P20 evidence (in progress / planned)

| Phase | Key evidence files | Status |
|-------|-------------------|--------|
| P9 | `tests/test_p9_runtime_identity.py`, `scripts/run_r7d_live_medgemma_gate.py`, `docs/R7D_REAL_LOCAL_MEDGEMMA.md`, `artifacts/r7-test-evidence/r7d-live-medgemma-gate.json` | VERIFIED_SYNTHETIC_RESEARCH |
| P9R | `app/model_registry.py`, `app/model_adapter.py`, `app/capability_router.py`, `app/model_orchestration.py`, `app/model_management_api.py`, `tests/test_model_registry.py`, `tests/test_model_orchestration.py`, `tests/test_model_management_api.py`, `tests/test_architecture_guard.py` | IMPLEMENTED_UNVERIFIED |
| P9R-B | `app/model_training.py`, `app/model_artifact_store.py`, `app/training_api.py`, `tests/test_model_training.py`, `tests/test_model_artifact_store.py`, `tests/test_training_api.py` | IMPLEMENTED_UNVERIFIED |
| P9R-C | `app/model_evaluation.py`, `app/training_api.py`, `tests/test_model_evaluation.py`, `tests/test_training_api.py` | IMPLEMENTED_UNVERIFIED |
| P10 | `app/imaging.py`, `app/imaging_research.py`, `app/imaging_infrastructure.py`, `app/longitudinal_imaging_agent.py`, `app/lesion_measurement.py`, `app/lesion_registry_research.py`, `app/impactseg_research.py`, `app/indian_imaging_finetuning.py`, `app/independent_imaging_validation.py`, `app/recist_research.py`, `tests/test_r9_imaging.py`, `tests/test_imaging_tool_executor.py`, `tests/test_longitudinal_imaging_agent.py`, `tests/test_impactseg_research.py`, `tests/test_imaging_benchmark_metrics.py`, `tests/test_indian_imaging_validation_gates.py`, `scripts/run_imaging_contract_e2e.py`, `scripts/run_synthetic_imaging_benchmark.py` | IMPLEMENTED_UNVERIFIED |
| P11 | `app/wyshcare_adapter.py`, `app/trion.py`, `app/trion_contract.py`, `app/bridge_contracts.py`, `app/bridge_service.py`, `app/interop_adapters.py`, `app/interoperability_contracts.py`, `app/fhir_adapter.py`, `tests/test_wyshcare_adapter.py`, `tests/test_bridge_api.py`, `tests/test_bridge_contracts.py`, `tests/test_console_contracts.py`, `artifacts/integration/*.json` | IMPLEMENTED_UNVERIFIED |
| P12 | `app/reliability.py`, `app/ml_ops_benchmark.py`, `app/ml_ops_lifecycle.py`, `app/ml_operations.py`, `app/ml_governance.py`, `tests/test_reliability.py`, `tests/test_ml_operations.py`, `tests/test_ml_ops_benchmark.py`, `tests/test_ml_ops_lifecycle.py`, `tests/test_model_readiness.py` | VERIFIED_ENGINEERING |
| P13 | `docs/CLINICAL_READINESS.md` | NOT_STARTED (externally blocked: clinicians) |
| P14 | `docs/regulatory/`, `docs/SECURITY.md`, `docs/AI_PRODUCTION_READINESS_GAP.md` | NOT_STARTED |
| P15 | none yet | NOT_STARTED (externally blocked: datasets/hardware) |
| P16 | none yet | NOT_STARTED (externally blocked: native-speaker eval) |
| P17 | `app/multimodal_orchestration.py`, `app/clinical_orchestration.py` | NOT_STARTED |
| P18 | `research/india-specific-clinical-gaps.md`, `research/india-global-burden-20.md` | NOT_STARTED |
| P19 | `app/ml_operations.py`, `tests/test_drift_monitor.py`, `tests/test_retraining_pipeline.py` | NOT_STARTED |
| P20 | none yet | NOT_STARTED (externally blocked: institutional agreements) |

## Evidence retention

- CI artifacts retained per GitHub Actions `retention-days: 14`.
- Durable evidence retention for P7 synthetic evaluation per workloop P7 acceptance.
- Clinical governance artifacts stored outside Git per `docs/CLINICAL_READINESS.md` (redacted boolean-only attestation allowed at `artifacts/clinical-readiness/attestation.json`).
