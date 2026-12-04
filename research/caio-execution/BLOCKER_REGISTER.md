# Wysh AI — CAIO Blocker Register

External and dependency blockers preventing phase closure. Per the workloop: an externally blocked phase must NOT block the entire roadmap. Independent work continues across workstreams; blockers are revisited when dependencies become available.

Current integration branch: `feat/p0-p8-consolidation` @ `89ff150`

## Active blockers

| ID | Phase | Blocker | Dependent work | Affected phases | Status | Mitigation / independent work continuing |
|----|-------|---------|----------------|-----------------|--------|------------------------------------------|
| BLK-001 | P9 | MedGemma model weights and local Ollama runtime not available in this environment. No actual MedGemma inference evidence can be produced. | P9 actual inference; P8 trained-model integration | P9, P8 (trained model) | EXTERNALLY_BLOCKED | P9 transport/identity hardening is implemented and tested (test_p9_runtime_identity.py). Gate records BLOCKED (exit 2), no fallback. Continue P10, P11, P12–P20 independent work. Revisit when weights + compute authorized. |
| BLK-002 | P2 | Restricted training dataset authorization not obtained. | P2 model training/evaluation | P2, P5, P6 | EXTERNALLY_BLOCKED | Use synthetic v2 cohorts only (P7 30,000-obs capability preserved). Do not download/train on restricted datasets without authorization. |

## Resolved blockers

| ID | Phase | Resolution | Evidence | Date resolved |
|----|-------|------------|----------|---------------|
| BLK-001 | P9 | MedGemma weights and Ollama runtime available locally. Real MedGemma inference executed on synthetic clinical inputs; gate status PASS, no fallback, digest verified before/after. | `artifacts/r7-test-evidence/r7d-live-medgemma-gate.json` (status PASS), `scripts/run_r7d_live_medgemma_gate.py` | 2026-12-04 || BLK-003 | P6 | Restricted dataset ingestion (LIDC-IDRI, PTB-XL, AIKosh, Indian cohorts) not authorized. | P6 dataset governance; P10 imaging ingestion; P15 wearable | P6, P10, P15, P18 | EXTERNALLY_BLOCKED | Dataset foundation and integrity modules implemented. Synthetic-only boundary enforced. Revisit with authorization. |
| BLK-004 | P10 | Trained imaging model weights not available; no LIDC-IDRI ingestion authorization. | P10 WyshDetect/WyshSegment training + evaluation | P10, P13 | EXTERNALLY_BLOCKED | Imaging contracts implemented (fail-closed, abstain-by-default, clinician-review-only). No trained imaging claims. |
| BLK-005 | P11 | WyshCare repository access and production FHIR/DICOM endpoints not available. | P11 E2E synthetic clinical workflows against real WyshCare | P11 | EXTERNALLY_BLOCKED | Bridge contracts and emulator lanes pass locally (artifacts/integration/*.json). Verify against both repos where access available. |
| BLK-006 | P13 | Independent clinician participation and blinded review workflows not obtained. | P13 clinical validation | P13, P14 | EXTERNALLY_BLOCKED | Clinical readiness remains NO-GO (docs/CLINICAL_READINESS.md). No fabricated clinician reviews. |
| BLK-007 | P14 | Independent regulatory review (CDSCO, ISO 14971, IEC 62304, IEC 62366-1, ISO 13485, DPDP, ABDM) not obtained. | P14 regulatory applicability | P14 | EXTERNALLY_BLOCKED | Regulatory applicability assessment in progress; no approval claims without evidence. |
| BLK-008 | P15 | Approved ECG/PPG datasets and WyshCare wearable hardware not available. | P15 physiological intelligence | P15, P17 | EXTERNALLY_BLOCKED | Separate public-dataset validation from hardware verification. |
| BLK-009 | P16 | Native-speaker evaluation for Hindi/Telugu/Indian languages not performed. | P16 multilingual validation | P16 | EXTERNALLY_BLOCKED | Semantic accuracy evaluation planned; no native-speaker claims until performed. |
| BLK-010 | P17 | Longitudinal cohort authorization not obtained. | P17 WyshTwin | P17 | EXTERNALLY_BLOCKED | Multimodal orchestration scaffolding exists; not a clinically validated digital replica. |
| BLK-011 | P18 | AIKosh and Indian population dataset authorization not obtained. | P18 population adaptation | P18 | EXTERNALLY_BLOCKED | Demographic representation and fairness infrastructure planned; no international-population validity assumptions. |
| BLK-012 | P20 | Institutional agreements, approvals, and security validation not obtained. | P20 federated/multi-institution | P20 | EXTERNALLY_BLOCKED | Start with synthetic multi-institution environments. |

## Blocker resolution protocol

1. Record precise blocker (above).
2. Identify safe alternative / independent work (mitigation column).
3. Complete all independent implementation work.
4. Continue to next available task.
5. Revisit blocker when dependencies become available; update status and evidence.

## Clinical authorization status

Clinical deployment: `NO-GO`. Requires independent evidence and explicit approval. No code, env var, registry entry, benchmark fixture, or internal approval may make the product clinically active.
