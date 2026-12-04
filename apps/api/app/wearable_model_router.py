"""Research-only compatibility routing; never invokes a model."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .feature_extractor import required_metrics_for

MISSING = ("hba1c_percent", "mean_glucose_mg_dl", "bp_systolic_mmhg",
           "bp_diastolic_mmhg", "egfr_ml_min_1_73m2", "urine_acr_mg_g", "age_years")

class Features(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    baselineBpm: float | None = Field(gt=0)
    madBpm: float | None = Field(ge=0)
    differenceBpm: float | None
    wsqi: int | None = Field(ge=0, le=100)
    usableObservations: int = Field(ge=0, le=10000)
    referenceDays: int = Field(ge=0, le=7)

class WearableFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schemaVersion: Literal[1]
    syntheticOnly: Literal[True]
    clinicalUse: Literal[False]
    remoteInferenceAllowed: Literal[False]
    qualityBasis: Literal["device_reported_unverified"]
    features: Features
    missingClinicalMetrics: list[str]

    @model_validator(mode="after")
    def check_missing(self):
        if tuple(self.missingClinicalMetrics) != MISSING:
            raise ValueError("Clinical metrics must remain explicitly missing")
        return self

def route_wearable(payload: dict, target: str) -> dict:
    context = WearableFeatures.model_validate(payload)
    result = {"target": target, "clinicalUse": False, "modelExecuted": False}
    if target in ("diabetes", "hypertension", "chronic_kidney_disease"):
        return {**result, "status": "ABSTAIN", "reason": "missing_required_metrics",
                "missing": list(required_metrics_for(target))}
    if target == "wearable_descriptive":
        f = context.features
        ready = (f.referenceDays >= 5 and f.usableObservations >= 18
                 and f.baselineBpm is not None and f.madBpm is not None
                 and f.madBpm > 0 and f.differenceBpm is not None
                 and f.wsqi is not None and f.wsqi > 0)
        return {**result, "status": "DESCRIPTIVE_ONLY" if ready else "ABSTAIN",
                "reason": "research_features_available" if ready else "insufficient_context"}
    return {**result, "status": "ABSTAIN", "reason": "unsupported_or_disabled_model"}
