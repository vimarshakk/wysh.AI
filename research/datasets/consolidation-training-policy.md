# Consolidation training policy

Status: research only; real-data execution quarantined.

The existing NHANES, PTB-XL, UCI readmission and UCI clinical baseline
scripts are retained for reproducibility. Their public training entry
points deny execution. Internal historical benchmark functions are not
a security boundary and must not be exposed to callers.

The four original real-data workflows remain on feat/system-one-training-v2
and are deliberately not installed on the consolidation branch. Public
repository visibility and a workflow-dispatch boolean are not approvals.

Before enabling any workflow, require independently reviewed dataset
rights and exact release digests, a trusted approval record, a verified
local input, an isolated research runner, and a private artifact
destination. Do not acquire patient data on pull-request events.
Existing experimental evidence does not authorize clinical inference.

The synthetic-only research workflow is retained separately.
