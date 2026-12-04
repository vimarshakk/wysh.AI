"""Synthetic wearable evidence assessment; no diagnostic or generative output."""
from .wearable_model_router import WearableFeatures, route_wearable

def assess_wearable(payload: dict, target: str) -> dict:
    context = WearableFeatures.model_validate(payload)
    f = context.features
    route = route_wearable(payload, target)
    reasons = []
    if f.referenceDays < 5:
        reasons.append("insufficient_reference_days")
    if f.usableObservations < 18:
        reasons.append("insufficient_observations")
    if f.baselineBpm is None or f.madBpm is None or f.differenceBpm is None:
        reasons.append("missing_baseline_statistics")
    elif f.madBpm == 0:
        reasons.append("zero_dispersion")
    elif f.baselineBpm + f.differenceBpm <= 0:
        reasons.append("inconsistent_latest_median")
    if f.wsqi is None or f.wsqi == 0:
        reasons.append("quality_unavailable_or_zero")
    if route["status"] == "ABSTAIN":
        reasons.append(route["reason"])
    ready = not reasons and route["status"] == "DESCRIPTIVE_ONLY"
    return {
        "schemaVersion": 1,
        "status": "DESCRIPTIVE_ONLY" if ready else "ABSTAIN",
        "reasons": list(dict.fromkeys(reasons)),
        "missingClinicalMetrics": context.missingClinicalMetrics,
        "limitations": ["device_quality_unverified", "sampling_completeness_unknown",
                        "resting_state_unknown", "clinical_accuracy_unknown"],
        "summary": {"baselineBpm": f.baselineBpm, "differenceBpm": f.differenceBpm,
                    "referenceDays": f.referenceDays, "wsqi": f.wsqi} if ready else None,
        "clinicalUse": False, "modelExecuted": False, "remoteInferenceAllowed": False,
        "diagnosticConfidence": None,
    }
