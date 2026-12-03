import hashlib
import pytest
from app.longitudinal_imaging_agent import Study, plan_longitudinal
from app.imaging_tool_executor import execute_fixture_harness


def plan():
    return plan_longitudinal(Study("synthetic-p1", "base", "a"*64),
                             Study("synthetic-p1", "follow", "b"*64))


def fixture(task):
    def adapter(input_payload):
        assert input_payload["task"] == task
        return {"adapter_kind": "SYNTHETIC_FIXTURE",
                "artifact_hash": hashlib.sha256(task.encode()).hexdigest(),
                "clinical_use_authorized": False}
    return adapter


def test_agent_abstains_if_no_real_adapter():
    assert execute_fixture_harness(plan(), {})["status"] == "ABSTAINED"


def test_six_step_fixture_execution_is_deterministic():
    adapters = {t:fixture(t) for t in ["detect", "segment", "register", "track", "measure", "response"]}
    result = execute_fixture_harness(plan(), adapters)
    assert result["status"] == "SYNTHETIC_FIXTURE_COMPLETE"
    assert len(result["trace"]) == 6
    assert result["model_weights_executed"] is False
    assert result["clinical_use_authorized"] is False
    assert result["transcript_sha256"] == execute_fixture_harness(plan(),adapters)["transcript_sha256"]


def test_agent_rejects_attempted_clinical_promotion():
    invalid = {**plan(), "clinical_use_authorized": True}
    with pytest.raises(ValueError):
        execute_fixture_harness(invalid, {})
