"""Regression coverage for strict synthetic snapshot contracts."""
import pytest
from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app

def payload():
    return {
        "tenant_id": "synthetic-tenant-1",
        "patient_id": "synthetic-patient-1",
        "synthetic": True,
        "facts": [{
            "statement": "Synthetic observation",
            "evidence": [{
                "source_id": "obs-1",
                "source_type": "observation",
                "recorded_at": "2026-01-01T00:00:00Z",
            }],
        }],
    }


def test_valid_snapshot():
    client = TestClient(create_app(Settings()))
    response = client.post("/v1/snapshots",json=payload())
    assert response.status_code == 200
    assert response.json()["clinical_use_authorized"] is False
    assert response.json()["human_review_required"] is True

@pytest.mark.parametrize("level",["root","fact","evidence"])
def test_unknown_fields_rejected(level):
    body = payload()
    target = {"root":body,"fact":body["facts"][0],
              "evidence":body["facts"][0]["evidence"][0]}[level]
    target["unexpected_context"] = {"mrn":"synthetic-test-marker"}
    client = TestClient(create_app(Settings()))
    response = client.post("/v1/snapshots",json=body)
    assert response.status_code == 422

def test_real_identity_rejected():
    body = payload()
    body["patient_id"] = "real-patient-test"
    assert TestClient(create_app(Settings())).post("/v1/snapshots",json=body).status_code == 403
