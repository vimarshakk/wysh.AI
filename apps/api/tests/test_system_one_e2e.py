"""End-to-end API contracts for the current synthetic-only System One surface."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.auth import make_test_token
from app.config import Settings
from app.main import create_app


def snapshot_facts() -> list[dict]:
    return [{
        "statement": "Synthetic evidence is available for engineering review.",
        "evidence": [{
            "source_id": "synthetic-observation-1",
            "source_type": "observation",
            "recorded_at": "2026-01-01T00:00:00Z",
        }],
    }]


def measurement(mid: str, metric: str, value: float, unit: str) -> dict:
    return {
        "measurement_id": mid, "metric": metric, "value": value, "unit": unit,
        "observed_at": "2026-01-01T00:00:00Z", "source_type": "laboratory",
    }


class TestHealthAndSnapshots:
    def setup_method(self) -> None:
        self.client = TestClient(create_app(Settings()))

    def test_health_and_readiness_are_explicitly_not_clinically_authorized(self) -> None:
        assert self.client.get("/health").json()["clinical_use_authorized"] is False
        assert self.client.get("/v1/models/readiness").json()["clinical_use_authorized"] is False

    def test_snapshot_accepts_only_typed_synthetic_evidence(self) -> None:
        response = self.client.post("/v1/snapshots", json={
            "tenant_id": "synthetic-tenant-1", "patient_id": "synthetic-patient-1",
            "synthetic": True, "facts": snapshot_facts(),
        })
        assert response.status_code == 200
        body = response.json()
        assert body["state"] == "DRAFT"
        assert body["clinical_use_authorized"] is False
        assert body["facts"] == snapshot_facts()

    def test_snapshot_rejects_non_synthetic_and_unpermitted_fields(self) -> None:
        real = self.client.post("/v1/snapshots", json={
            "tenant_id": "real-tenant", "patient_id": "real-patient", "synthetic": True,
        })
        assert real.status_code == 403
        phi = self.client.post("/v1/snapshots", json={
            "tenant_id": "synthetic-tenant-1", "patient_id": "synthetic-patient-1",
            "synthetic": True, "context": {"mrn": "MRN-123456", "name": "John Doe"},
        })
        assert phi.status_code == 422
        unsafe_ref = self.client.post("/v1/snapshots", json={
            "tenant_id": "synthetic-tenant-1", "patient_id": "synthetic-patient-1",
            "synthetic": True,
            "facts": [{
                "statement": "Synthetic evidence only.",
                "evidence": [{"source_id": "patient-MRN-12345", "source_type": "observation", "recorded_at": "2026-01-01T00:00:00Z"}],
            }],
        })
        assert unsafe_ref.status_code == 422


class TestNonDiagnosticDecision:
    def test_decision_abstains_when_inference_is_disabled(self) -> None:
        client = TestClient(create_app(Settings()))
        response = client.post("/v1/decisions", json={
            "tenant_id": "synthetic-tenant-1", "patient_id": "synthetic-patient-1",
            "synthetic": True,
            "question": "Which engineering queue should receive this synthetic intake?",
            "permitted_options": ["review", "monitor"],
            "evidence": [{"source_id": "synthetic-observation-1", "source_type": "observation", "recorded_at": "2026-01-01T00:00:00Z"}],
        })
        assert response.status_code == 200
        assert response.json()["abstained"] is True
        assert response.json()["clinical_use_authorized"] is False

    def test_decision_rejects_real_identifiers(self) -> None:
        client = TestClient(create_app(Settings()))
        response = client.post("/v1/decisions", json={
            "tenant_id": "real-tenant", "patient_id": "real-patient", "synthetic": False,
            "question": "Which engineering queue should receive this intake?",
            "permitted_options": ["review", "monitor"],
        })
        assert response.status_code == 403


class TestClinicalReviewLifecycle:
    def test_review_requires_scoped_clinician_and_is_persisted(self) -> None:
        secret = "system-one-review-secret"
        tenant, patient = "synthetic-review-tenant", "synthetic-review-patient"
        token = make_test_token(
            secret, issuer="wyshcare", audience="wysh-ai", tenant_id=tenant,
            patient_ids=[patient], scopes=["clinical-review:read", "clinical-review:write"],
            roles=["clinician"], subject="synthetic-clinician",
        )
        client = TestClient(create_app(Settings(service_token_secret=secret)))
        body = {"tenant_id": tenant, "patient_id": patient, "disease_id": "diabetes", "assessment_id": "synthetic-assessment", "assessment_input_hash": "a" * 64, "synthetic": True}
        assert client.post("/v1/clinical-reviews", json=body).status_code == 401
        created = client.post("/v1/clinical-reviews", json=body, headers={"Authorization": f"Bearer {token}"})
        assert created.status_code == 201
        review_id = created.json()["review_id"]
        fetched = client.get(f"/v1/clinical-reviews/{review_id}", params={"tenant_id": tenant, "patient_id": patient}, headers={"Authorization": f"Bearer {token}"})
        assert fetched.status_code == 200
        assert fetched.json()["state"] == "DRAFT"


class TestDiseaseSpecificIntelligence:
    def setup_method(self) -> None:
        self.client = TestClient(create_app(Settings()))

    def test_catalog_preserves_non_clinical_status(self) -> None:
        body = self.client.get("/v1/disease-intelligence/catalog").json()
        assert body["catalog"]["clinical_use_authorized"] is False
        assert body["phase1_workflows"]["clinical_use_authorized"] is False

    def test_supported_disease_workflows_are_data_quality_only(self) -> None:
        cases = [
            ("diabetes", [measurement("synthetic-hba1c", "hba1c", 7.2, "%"), measurement("synthetic-glucose", "glucose", 154, "mg/dL")]),
            ("hypertension", [measurement("synthetic-sbp", "bp_systolic", 155, "mmHg"), measurement("synthetic-dbp", "bp_diastolic", 95, "mmHg")]),
            ("chronic-kidney-disease", [measurement("synthetic-egfr", "egfr", 45, "mL/min/1.73m2"), measurement("synthetic-uacr", "urine_albumin", 45, "mg/g")]),
        ]
        for disease_id, measurements in cases:
            response = self.client.post("/v1/disease-intelligence/disease-specific", json={
                "tenant_id": "synthetic-tenant-1", "patient_id": "synthetic-patient-1",
                "disease_id": disease_id, "synthetic": True, "measurements": measurements,
            })
            assert response.status_code == 200
            assert response.json()["status"] == "DATA_QUALITY_ONLY"
            assert response.json()["clinical_use_authorized"] is False

    def test_unknown_disease_abstains(self) -> None:
        response = self.client.post("/v1/disease-intelligence/disease-specific", json={
            "tenant_id": "synthetic-tenant-1", "patient_id": "synthetic-patient-1",
            "disease_id": "not-configured", "synthetic": True,
            "measurements": [measurement("synthetic-x", "x", 1, "unit")],
        })
        assert response.status_code == 200
        assert response.json()["status"] == "ABSTAINED"
