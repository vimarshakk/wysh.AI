# Wysh AI Oncology Imaging — P4–P13 verification and release gates

Status: RESEARCH ONLY. No clinical use, no store deployment, no autonomous oncology decisions.

## Upstream attribution and restrictions

- Paper: Rokuss et al., *LesionAgent: Training-Free Agentic Tumor Tracking and Response Assessment in Longitudinal CT*, arXiv:2611.27876 (20 November 2026).
- Code: https://github.com/MIC-DKFZ/LesionAgent (Apache-2.0).
- Per upstream README, VoxTell, nnInteractive and LongiTrack **checkpoints** are CC BY-NC-SA 4.0. Do not download these weights into commercial serving or train a commercial derivative using those weights without separately cleared rights.
- LesionAgent is explicitly a research tool, not a medical device.
- We independently implement the orchestration *pattern*, not the upstream published accuracy claims. No copied third-party weight or patient dataset has been committed.

## Repository boundaries

Wysh AI owns synthetic training experiments, agent plans, bounded tool execution, research model adapters, math, benchmark metrics, experimental lesion registry, and validation gates.
WyshCare owns authenticated doctor workflow, consent-aware DICOM vault, audit, patient/tenant isolation, FHIR/ABDM, viewer, and clinical review.

## Evidence by phase

| Phase | Implemented technical artifact | What is NOT complete |
|---|---|---|
| P4 | Governed three-indication synthetic logistic training, test job, reproducible artifact | Real-world patient model training/clinical accuracy |
| P5 | Signed JWT, tenant/patient, purpose/consent, role-gated synthetic imaging planning and measurement | Real-patient imaging inference permission |
| P6 | WyshCare signed planning client and safe worker delegation | Connected trained model executor or approved token issuance configuration |
| P7 | Synthetic benchmark executor, metrics, provenance and CI | External lesion/segmentation GPU model run |
| P8 | Physical-space diameter arithmetic (3D points and voxel spacing) | Full 3D mask measurement with independently confirmed DICOM orientation |
| P9 | RECIST target/non-target/new-lesion and longitudinal candidate arithmetic | Complete radiologist adjudication and protocol-compliant clinical verification |
| P10 | SQLite append-only synthetic research lesion visits | Production oncology registry migration and patient data access governance |
| P11 | Linked slice-index comparison through existing WyshCare imaging viewer | Spatially registered synchronized DICOM volumes |
| P12 | Fail-closed Indian-population fine-tuning eligibility checker | Approved Indian dataset, compute, commercial checkpoint rights, actual fine-tuned model |
| P13 | External validation evidence and Wilson interval checker | Independent hospital/site cohort, radiologist study and regulator sign-off |

## Required independent imaging benchmark

1. Approve upstream code and checkpoint licenses independently. Different assets carry different rights.
2. Verify permitted public datasets (candidate sources: DeepLesion, LIDC-IDRI, KiTS, TCIA, Medical Segmentation Decathlon) and independently verify each dataset's consent, redistribution and training rights.
3. Establish patient-level, site-level and scanner-level splits. Hold the Indian external cohort separate; no site leakage.
4. Pin source commit, checkpoint digest, preprocessing, CT orientation and slice spacing.
5. Run actual models; record GPU details, inputs and outputs with hashes. Fixture-only output must never be described as a model result.
6. Evaluate detection (sensitivity, F1, FP/scan), segmentation (Dice, HD95), registration (TRE), tracking, measurement MAE and response confusion including missed progression.
7. Require independent double reading and adjudication by qualified radiologists/oncologists.
8. Publish transparent error analysis and subgroup/scanner sensitivity. No fabricated metrics or uncontrolled tuning on holdout datasets.
9. The model and deployment gates remain NO-GO pending signed independent validation and regulatory classification.

## Safety invariants

- No PHI, patient scans, keys, tokens or checkpoint binaries in Git.
- Never send real patient data through the synthetic research API.
- Research responses always include clinical_use_authorized=false.
- No LLM-generated RECIST arithmetic or autonomous assessment in clinical workflows.
- All image overlays require independently validated DICOM geometry and authoritative identifiers.
- Local synthetic training results remain INSUFFICIENT_SAMPLE and NOT_CALIBRATED.
- External validation manifest status can advance only to human committee review, never automatically approve medical use.

## Useful commands

```bash
cd apps/api
pytest -q tests/test_oncology_research_api.py tests/test_oncology_research_validation.py \
  tests/test_longitudinal_imaging_agent.py tests/test_imaging_tool_executor.py \
  tests/test_imaging_benchmark_metrics.py tests/test_indian_imaging_validation_gates.py
python scripts/run_synthetic_imaging_benchmark.py --output /tmp/imaging-benchmark.json
```

The benchmark is deliberately synthetic and does not evaluate VoxTell, nnInteractive, uniGradICON, LongiTrack or TotalSegmentator weights.
