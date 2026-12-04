# Wysh AI — CAIO Architecture Map

Current integration branch: `feat/p0-p8-consolidation` @ `89ff150`

## High-level data flow (per docs/PLATFORM_ARCHITECTURE.md)

```
WyshCare apps
    │ signed gateway token + capability request
    ▼
wysh.AI API plane
    ├── tenant/patient authorization
    ├── application profile + policy gate
    ├── evidence grounding + provenance
    ├── model gateway / structured-output validator
    ├── abstention + clinician review boundary
    └── audit / metrics / evaluation gates
    ▼
local or self-hosted model endpoints
    ├── Ollama (developer and workstation lane)
    ├── vLLM (GPU serving and scale lane)
    ├── llama.cpp (portable edge lane)
    └── optional Gemini / verified TRION boundaries
```

## Capability lanes

- Patient companion: education and navigation only; no diagnosis, prescribing, triage, or emergency decisions.
- Clinician copilot: snapshots, evidence grounding, workflow decisions, and human review; clinical authorization remains false.
- Care navigation: routing and follow-up workflow support with explicit evidence and review.
- Operations: bounded workflow classification and summarization, with no patient-care claims.
- Research: synthetic evaluation and evidence-grounding experiments isolated from live care.

## Model strategy

- MedGemma is the medical-language lane, verified locally through Ollama with synthetic requests (currently externally blocked — no weights/Ollama).
- General open models disabled in the registry until exact runtime, license, prompt policy, and evaluation evidence are recorded.
- vLLM preferred GPU serving interface (OpenAI-compatible server, structured outputs); Ollama simplest local path (JSON Schema structured outputs); llama.cpp portable edge option.
- Model registry is deny-by-default. Runtime-enabled only when manifest-enabled AND explicitly listed in `MODEL_ENABLED_IDS`. Clinical approval field remains false for every current model.

## Security posture

- Preclinical and synthetic-only. Production mode returns fail-closed response for inference and grounding.
- No raw document payloads, PHI, credentials, or provider responses persisted by local audit sink.
- Production implementation still needs: managed audit storage, gateway-issued asymmetric tokens, consent enforcement in WyshCare, data retention controls, incident response, independent clinical evaluation, formal release approval.

## App module inventory (`apps/api/app/`)

| Module | Role | Phase |
|--------|------|-------|
| gateway.py | Authenticated entry; service-token validation | P0/P11 |
| auth.py | Token claims: issuer, audience, expiry, tenant, scope, practitioner, consent | P0/P8/P11 |
| decision.py | Typed clinical decisions with abstention policy | P1/P8 |
| clinical_engine.py | Snapshot orchestration | P1 |
| registry.py / model-registry.json | Model registry (EXPERIMENTAL only) | P2/P5 |
| model_lifecycle.py | Registry transitions; clinical approval blocked | P5 |
| providers.py | MedGemma, OpenAI-compatible, Gemini adapters | P9 |
| MedGemmaProvider | Local Ollama-compatible MedGemma provider | P9 |
| trion.py / trion_contract.py | WyshCare TRION adapter contract (live endpoint blocked) | P11 |
| audit.py | Redacted audit logging with input hashing | P0/P8/P11 |
| review_store.py | Human-review lifecycle store | P1/P8 |
| assessment_store.py | Assessment persistence | P1 |
| metrics.py | Low-cardinality metrics | P0/P8 |
| replay_cache.py | Replay cache for idempotency | P11 |
| imaging.py | Validated imaging handoff contract, fail-closed | P10 |
| capabilities.py | Versioned capability exposure | P8 |
| disease_specific_intelligence.py | Disease packs (diabetes, hypertension, CKD) | P7/P2 |
| standards_cql.py / upstream_cql_runtime.py | CQL standards integration | P1/P9 |
| verified_calculations.py | Deterministic clinical calculations | P1 |
| workbench.py | Engineering workbench | P4 |
| console_contracts.py | Console integration contracts | P11 |
| research_evaluation.py | Research model evaluation | P7/P2 |
| reuse_accelerator.py | Reuse accelerator | P4 |
| fhir_adapter.py | FHIR R4 interoperability | P11 |
| interop_adapters.py / interoperability_contracts.py | Cross-system contracts | P11/P20 |
| wyshcare_adapter.py | WyshCare service adapter | P11 |
| bridge_contracts.py / bridge_service.py | Bridge contracts | P11/P3 |
| clinical_readiness.py | Clinical readiness gate | P13/P14 |
| clinical_rules.py / approved_clinical_rules.py | Clinical rule governance | P14 |
| rule_governance_contracts.py / rule_governance_store.py | Rule governance | P14 |
| dataset_foundation/ | Dataset schemas, catalog, policy, storage, ingestion, validation, splitting, lineage, adapters | P6 |
| dataset_integrity.py | Dataset integrity | P6 |
| ml_governance.py | Model governance | P2/P5/P19 |
| ml_operations.py | MLOps, drift, retraining | P12/P19 |
| model_artifacts.py / signed_model_artifacts.py | Content-addressed signed artifacts | P5 |
| research_inference_api.py | Shadow research inference (fixture only, no trained model) | P8 |
| research_revision_store.py | Artifact revision binding | P8 |
| multimodal_orchestration.py | Multimodal feature fusion | P17 |
| clinical_orchestration.py | Clinical orchestration | P17 |
| terminology.py | Medical terminology normalization | P16 |
| feature_extractor.py | Feature extraction | P15/P17 |
| evaluation.py | Statistical evaluation | P7 |
| drift_monitor / test_drift_monitor.py | Data drift detection | P19 |
| knowledge.py | Knowledge base | P2 |

## Imaging research modules (P10)

`imaging_research.py`, `imaging_infrastructure.py`, `longitudinal_imaging_agent.py`, `lesion_measurement.py`, `lesion_registry_research.py`, `impactseg_research.py`, `impactseg_research_api.py`, `indian_imaging_finetuning.py`, `independent_imaging_validation.py`, `recist_research.py`, `imaging_benchmark.py`, `imaging_benchmark_metrics.py`, `imaging_tool_executor.py`, `oncology_research_api.py`.

## Tenant and patient isolation

- Tenant and patient IDs must start with `synthetic-`.
- PHI rejected without authorized gateway context.
- Deny-by-default production mode; inference disabled until deployment gates approve.
- No autonomous diagnosis, prescribing, or EHR writes.

## Gaps vs target architecture

- Model-serving architecture, resource-aware scheduling, request queues, concurrency controls, rate limiting (P12 — NOT_STARTED).
- Distributed tracing, structured logging beyond audit sink, health/readiness probes, circuit breakers (P12 — NOT_STARTED).
- Federated learning research infrastructure, secure aggregation (P20 — NOT_STARTED).
- Longitudinal temporal feature stores (P17 — NOT_STARTED).
