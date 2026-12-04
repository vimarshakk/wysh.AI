import pytest
from pydantic import ValidationError
from app.wearable_model_router import MISSING, route_wearable

def payload():
    return dict(schemaVersion=1, syntheticOnly=True, clinicalUse=False,
                remoteInferenceAllowed=False, qualityBasis="device_reported_unverified",
                features=dict(baselineBpm=71.5,madBpm=1.0,differenceBpm=4.5,
                              wsqi=72,usableObservations=920,referenceDays=6),
                missingClinicalMetrics=list(MISSING))

@pytest.mark.parametrize("target", ["diabetes","hypertension","chronic_kidney_disease","medgemma:latest","unknown"])
def test_abstain(target):
    result = route_wearable(payload(),target)
    assert result["status"] == "ABSTAIN"
    assert result["modelExecuted"] is False

def test_descriptive_and_invalid():
    p = payload()
    assert route_wearable(p,"wearable_descriptive")["status"] == "DESCRIPTIVE_ONLY"
    p["features"]["madBpm"] = 0.0
    assert route_wearable(p,"wearable_descriptive")["status"] == "ABSTAIN"
    p["remoteInferenceAllowed"] = True
    with pytest.raises(ValidationError):
        route_wearable(p,"wearable_descriptive")
