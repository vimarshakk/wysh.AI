# Wysh AI Clinical-Readiness Decision

Current decision: **NO-GO for patient-facing clinical use.**

Wysh AI is engineering-ready for controlled, synthetic validation only. It is
not clinically authorized, deployed for patient care, or permitted to enable
real-patient inference.

## CAIO decision

No code, environment variable, model registry entry, benchmark fixture or
internal approval may make the product clinically active. The executable gate
only yields `NO_GO` or `REQUIRES_HUMAN_AUTHORIZATION`; it never yields `GO`.

## Evidence required before an independent authorization decision

1. Intended-use, risk-classification, data-protection and legal-basis review.
2. Dataset and model-weight rights; verified de-identification controls.
3. Locked protocol with independent sites, patient-level holdout and blinded
   qualified-clinician adjudication.
4. Pre-specified subgroup, scanner and failure-mode analysis, including missed
   progression and unsafe-abstention review where imaging is involved.
5. Reproducible model, preprocessing and software provenance.
6. Independent security review, clinical safety/human-factors review, quality
   management review, regulatory review and clinical-governance attestation.

Store reviewed evidence outside Git. A redacted boolean-only attestation may
be supplied locally at `artifacts/clinical-readiness/attestation.json`; no PHI,
scans, credentials or report narrative belong in this repository.

Run:

```bash
cd apps/api
python scripts/run_clinical_readiness_gate.py
```

The generated decision is evidence of gate execution only, never clinical
authorization or a production-release approval.
