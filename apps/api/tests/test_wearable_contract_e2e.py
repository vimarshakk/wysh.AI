import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from app.wearable_model_router import MISSING
from app.wearable_uncertainty import assess_wearable

SCHEMA = Path(__file__).resolve().parents[3] / "packages/contracts/wearable-feature-v1.schema.json"


def test_synthetic_contract_to_assessment():
    schema = json.loads(SCHEMA.read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    payload = {
        "schemaVersion": 1, "syntheticOnly": True, "clinicalUse": False,
        "remoteInferenceAllowed": False,
        "qualityBasis": "device_reported_unverified",
        "features": {
            "baselineBpm": 71.5, "madBpm": 1.0, "differenceBpm": 4.5,
            "wsqi": 72, "usableObservations": 920, "referenceDays": 6,
        },
        "missingClinicalMetrics": list(MISSING),
    }
    validator.validate(payload)
    result = assess_wearable(payload, "wearable_descriptive")
    assert result["status"] == "DESCRIPTIVE_ONLY"
    assert result["modelExecuted"] is False
    for target in ("diabetes", "hypertension", "chronic_kidney_disease", "medgemma:latest"):
        assert assess_wearable(payload, target)["status"] == "ABSTAIN"
    payload["features"]["baselineBpm"] = None
    validator.validate(payload)
    assert assess_wearable(payload, "wearable_descriptive")["status"] == "ABSTAIN"
    payload["syntheticOnly"] = False
    assert not validator.is_valid(payload)
    with pytest.raises(ValueError):
        assess_wearable(payload, "wearable_descriptive")
