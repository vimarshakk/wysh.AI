# Wysh AI — CAIO Release Readiness

Current integration branch: `feat/p0-p8-consolidation` @ `4cb3770`

## Release recommendation

**Engineering release: NOT YET RECOMMENDED.** Baseline is green (559 tests, objective gate `PASS_WITH_BOUNDARIES`, bridge gates PASS, P9 MedGemma live gate PASS, P9R/P9R-B/P9R-C model-agnostic registry + native training implemented, P12 reliability operations verified) but P10–P20 infrastructure and P13–P14 clinical/regulatory validation remain incomplete.

**Clinical deployment: NO-GO.** Requires independent evidence and explicit authorization. No code, env var, registry entry, benchmark fixture, or internal approval may make the product clinically active.

## Readiness by workstream

| Workstream | Phases | Readiness | Blockers |
|------------|--------|-----------|----------|
| Core AI (P9, P9R, P9R-B, P9R-C, P16) | P9 VERIFIED_SYNTHETIC_RESEARCH; P9R IMPLEMENTED_UNVERIFIED; P9R-B IMPLEMENTED_UNVERIFIED; P9R-C IMPLEMENTED_UNVERIFIED; P16 NOT_STARTED | P9 real MedGemma runtime verified (synthetic only); P9R dynamic registry + capability routing implemented; P9R-B native training engine implemented; P9R-C evaluation engine implemented; P16 not ready | native-speaker evaluation; P9R item 17 needs additional runtime model |
| Imaging (P10) | P10 IMPLEMENTED_UNVERIFIED | Contracts ready; no trained claims | LIDC-IDRI authorization; trained imaging weights |
| Integration & infra (P11, P12) | P11 IMPLEMENTED_UNVERIFIED; P12 VERIFIED_ENGINEERING | Bridge contracts pass; reliability controls, load/stress benchmarking, backup/restore, disaster recovery, incident response and capacity planning implemented | WyshCare repo access |
| Clinical research & governance (P13, P14, P18) | All NOT_STARTED | Not ready | Independent clinicians; regulatory review; AIKosh authorization |
| Wearable & multimodal (P15, P17) | Both NOT_STARTED | Not ready | ECG/PPG datasets; wearable hardware; longitudinal cohort |
| Model lifecycle & institutional (P19, P20) | Both NOT_STARTED | Not ready | Institutional agreements; security validation |

## Gates to satisfy before engineering release

1. P12: model-serving architecture, scheduling, queues, concurrency, rate limiting, tracing, metrics, probes, circuit breakers, backup/restore, disaster recovery, load/stress testing, capacity planning, benchmark evidence — IMPLEMENTED_AND_VERIFIED (load/stress benchmark harness, SafeCache, BackupStore, DisasterRecovery, IncidentResponder, model load/unload all tested).
2. P5: trusted signing-key management, recovery testing, tamper-evident history.
3. P11: E2E synthetic clinical workflows verified against WyshCare (both repos where access available).
4. P0–P4: maintain green CI on every merge.
5. P7: durable synthetic evaluation evidence retained (30,000-obs diabetes/hypertension/CKD).
6. P9: real MedGemma runtime gate PASS (synthetic only, no fallback, digest verified before/after inference).
7. P9R/P9R-B/P9R-C: model-agnostic dynamic registry + capability routing + native training engine + evaluation engine; architecture guard prevents hardcoded model names; 96 new tests pass (559 total).

## Gates to satisfy before clinical deployment (NO-GO until independent authorization)

1. P13: independent clinical validation (blinded clinician review, inter-rater agreement, sensitivity/specificity, calibration, subgroup, failure-mode, external generalization).
2. P14: regulatory applicability assessment (CDSCO, ISO 14971, IEC 62304, IEC 62366-1, ISO 13485, DPDP Act, ABDM); independent security, clinical safety/human-factors, QM, regulatory, clinical-governance review.
3. Independent clinical authorization obtained (docs/CLINICAL_READINESS.md: gate yields only `NO_GO` or `REQUIRES_HUMAN_AUTHORIZATION`, never `GO`).

## Next executable tasks (unblocked)

1. P10: audit imaging modules; add DICOM validation, lesion detection/segmentation contracts; register LIDC-IDRI ingestion task (externally blocked for actual ingestion).
2. P11: harden WyshCare adapter, FHIR R4, consent verification, idempotency, retry handling, audit trails.
3. P19: implement data drift detection, concept drift monitoring, feedback collection, human-reviewed labeling.
4. P14: regulatory applicability assessment; DPDP/ABDM privacy controls.
5. P16: medical terminology normalization, code-mixed handling (English/Hindi/Telugu).
6. P9R: complete item 17 (real inference with a newly registered compatible model) when a second runtime model becomes available; run load/stress benchmarks for the registry and router.
7. P9R-B: native training on additional architectures (PyTorch, etc.) and independent benchmarking against MedGemma baseline (externally blocked: no GPU/compute).
8. P9R-C: run load/stress benchmarks for the evaluation engine and artifact store.

## Revisit conditions

- BLK-003/BLK-004 (P10 imaging): revisit when LIDC-IDRI ingestion authorized.
- BLK-005 (P11 WyshCare): revisit when WyshCare repo access obtained.
- BLK-006–BLK-013: revisit as respective external dependencies become available.
