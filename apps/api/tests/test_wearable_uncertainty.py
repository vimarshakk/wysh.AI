import pytest
from app.wearable_uncertainty import assess_wearable
from app.wearable_model_router import MISSING

def fixture():
    return dict(schemaVersion=1,syntheticOnly=True,clinicalUse=False,
                remoteInferenceAllowed=False,qualityBasis="device_reported_unverified",
                features=dict(baselineBpm=71.5,madBpm=1.0,differenceBpm=4.5,
                              wsqi=72,usableObservations=920,referenceDays=6),
                missingClinicalMetrics=list(MISSING))

@pytest.mark.parametrize("field,value,reason",[
    ("referenceDays",4,"insufficient_reference_days"),
    ("usableObservations",17,"insufficient_observations"),
    ("baselineBpm",None,"missing_baseline_statistics"),
    ("madBpm",0.0,"zero_dispersion"),
    ("differenceBpm",-80.0,"inconsistent_latest_median"),
    ("wsqi",None,"quality_unavailable_or_zero"),
])
def test_abstention(field,value,reason):
    p = fixture()
    p["features"][field] = value
    result = assess_wearable(p,"wearable_descriptive")
    assert result["status"] == "ABSTAIN"
    assert reason in result["reasons"]
    assert result["summary"] is None
    assert result["diagnosticConfidence"] is None

def test_descriptive_only():
    result = assess_wearable(fixture(),"wearable_descriptive")
    assert result["status"] == "DESCRIPTIVE_ONLY"
    assert result["modelExecuted"] is False
    assert result["clinicalUse"] is False
    assert result["remoteInferenceAllowed"] is False
    assert assess_wearable(fixture(),"diabetes")["summary"] is None
