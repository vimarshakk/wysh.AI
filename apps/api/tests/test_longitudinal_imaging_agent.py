import pytest
from app.longitudinal_imaging_agent import Study, plan_longitudinal

def study(identifier="baseline", patient="synthetic-1", digest="a"*64):
    return Study(patient, identifier, digest)

def test_plan_is_deterministic_and_blocked():
    a, b = study(), study("followup", digest="b"*64)
    result = plan_longitudinal(a, b)
    assert result == plan_longitudinal(a, b)
    assert result["clinical_use_authorized"] is False
    assert result["human_review_required"] is True
    assert result["status"] == "PLANNED_ONLY"
    seen = set()
    for step in result["steps"]:
        assert set(step["depends_on"]) <= seen
        assert step["status"] == "BLOCKED"
        seen.add(step["task"])
    assert seen == {"detect", "segment", "register", "track", "measure", "response"}

@pytest.mark.parametrize("followup", [
    study("followup", "synthetic-2"),
    study("baseline"),
    study("followup", digest="invalid"),
])
def test_invalid_pair(followup):
    with pytest.raises(ValueError):
        plan_longitudinal(study(), followup)

def test_real_patient_rejected():
    with pytest.raises(ValueError):
        plan_longitudinal(study(patient="real"), study("followup", patient="real"))
