# CAIO remaining implementation roadmap

P7 CI passed at c74db5207e097893aead7ce8988c448fcab02862; independent evidence inspection and durable storage remain open. P5–P8 engineering foundations do not authorize clinical use.

| Phase | Implementation | Acceptance evidence |
|---|---|---|
| P9 | Real MedGemma runtime | Pinned weights, actual inference, fail-closed runtime, reproducible evidence |
| P10 | Imaging detection, segmentation, registration and tracking | Rights-approved LIDC intake, held-out metrics, lesion-level evaluation |
| P11 | WyshCare integration | Authenticated consent, tenant isolation, FHIR/DICOM provenance, clinician-review-only writeback |
| P12 | Reliability | Load, recovery, observability, backups, incident drills |
| P13 | Independent validation | Locked external cohorts and blinded clinician review |
| P14 | Governance | DPDP/ABDM, adversarial tests, ISO/CDSCO applicability assessment |
| P15 | Wearable intelligence | ECG/PPG acquisition, signal quality, device validation |
| P16 | Indian languages | Terminology, translation safety, native-speaker validation |
| P17 | WyshTwin | Longitudinal multimodal fusion, missingness and uncertainty |
| P18 | India adaptation | Rights-approved representative cohorts, fairness and external validation |
| P19 | Continual learning | Human-approved updates, drift detection, rollback |
| P20 | Multi-institution deployment research | Tenant isolation, federation and partner validation |

Reuse existing modules; no wholesale replacement. Parallelize independent engineering work but preserve dependencies and acceptance gates. No paid resources without approval, no fabricated evidence, no clinical deployment authorization. External approvals, data access and independent validation must be recorded as blockers rather than simulated as complete.
