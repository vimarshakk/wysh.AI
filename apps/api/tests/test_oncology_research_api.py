"""Authenticated oncology research API contract tests: no real-patient execution."""
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.auth import make_test_token
from app.config import Settings
from app.oncology_research_api import build_oncology_research_router

SECRET = "research-test-secret-only"
CONFIG = Settings(service_token_secret=SECRET, service_token_algorithm="HS256",
                  service_token_issuer="wyshcare", service_token_audience="wysh-ai")
URL = "/v1/research/imaging/longitudinal/plan"


def client():
    app = FastAPI()
    app.include_router(build_oncology_research_router(lambda: CONFIG))
    return TestClient(app)


def payload():
    return {"tenant_id": "synthetic-tenant-1", "patient_id": "synthetic-p1",
            "baseline": {"study_id": "base", "digest": "a"*64},
            "followup": {"study_id": "follow", "digest": "b"*64},
            "purpose_of_use": "RESEARCH", "consent_id": "consent-synthetic"}


def headers(*, patient="synthetic-p1", purpose="RESEARCH", role="researcher"):
    token = make_test_token(SECRET, issuer="wyshcare", audience="wysh-ai",
                            tenant_id="synthetic-tenant-1", patient_ids=[patient],
                            scopes=["imaging:research"], roles=[role],
                            purpose_of_use=purpose, consent_id="consent-synthetic")
    return {"Authorization": f"Bearer {token}"}


def test_signed_request_succeeds_without_executing_model():
    res = client().post(URL, json=payload(), headers=headers())
    assert res.status_code == 200, res.text
    assert res.json()["clinical_use_authorized"] is False
    assert all(s["status"] == "BLOCKED" for s in res.json()["steps"])


def test_no_bearer_rejected_even_in_development():
    assert client().post(URL, json=payload()).status_code == 401


def test_patient_scope_rejected():
    assert client().post(URL, json=payload(), headers=headers(patient="synthetic-p2")).status_code == 401


def test_purpose_claim_rejected():
    assert client().post(URL, json=payload(), headers=headers(purpose="TREATMENT")).status_code == 403


def test_real_patient_rejected():
    body = payload()
    body["patient_id"] = "real-person"
    assert client().post(URL, json=body, headers=headers()).status_code == 422


def test_measurements_require_clinician_attestation():
    req = {**payload(), "endpoint_a": [0,0,0], "endpoint_b": [3,4,0],
           "voxel_spacing_mm": [1,1,1], "baseline_target_sum_mm": 20,
           "nadir_target_sum_mm": 15, "current_target_sum_mm": 14,
           "reviewer_attested": True}
    url = "/v1/research/imaging/longitudinal/measurement"
    assert client().post(url, json=req, headers=headers()).status_code == 403
    out = client().post(url, json=req, headers=headers(role="clinical-reviewer"))
    assert out.status_code == 200, out.text
    assert out.json()["diameter_mm"] == 5
    assert out.json()["clinical_use_authorized"] is False
