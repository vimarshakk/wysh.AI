"""Independent clinical evidence review gate. Never authorizes patient care."""
from __future__ import annotations
from math import sqrt
from .indian_imaging_finetuning import plan_indian_finetuning

VALIDATION_EVIDENCE = (
    "independent_hospital_site",
    "prospectively_locked_protocol",
    "ethics_and_data_approvals",
    "patient_level_deduplication",
    "blinded_radiologist_adjudication",
    "subgroup_and_scanner_report",
    "failure_mode_and_missed_progression_review",
    "external_security_assessment",
    "clinical_safety_signoff",
    "regulatory_classification_and_approval",
)

def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float,float] | None:
    if not isinstance(total,int) or not isinstance(successes,int) or total < 0 or not 0 <= successes <= total:
        raise ValueError("Invalid independently reviewed counts")
    if total == 0:
        return None
    p=successes/total
    denom=1+z*z/total
    mid=(p+z*z/(2*total))/denom
    half=z*sqrt((p*(1-p)+z*z/(4*total))/total)/denom
    return max(0.,mid-half),min(1.,mid+half)

def assess_external_validation(manifest: dict, *, agreed: int = 0, reviewed: int = 0) -> dict:
    missing = [key for key in VALIDATION_EVIDENCE if manifest.get(key) is not True]
    if reviewed < 30:
        missing.append("minimum_independent_reviewed_cases_predefined_and_met")
    if manifest.get("synthetic_only") is not False:
        missing.append("external_non_synthetic_cohort_required")
    interval = wilson_interval(agreed, reviewed)
    return {
        "status": "NO_GO" if missing else "REQUIRES_INDEPENDENT_COMMITTEE_REVIEW",
        "missing_evidence": missing,
        "agreement": agreed/reviewed if reviewed else None,
        "agreement_95pct_wilson": interval,
        "reviewed_count": reviewed,
        "clinical_use_authorized": False,
        "model_registration_status": "EXPERIMENTAL",
    }
