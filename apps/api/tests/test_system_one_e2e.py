"""End-to-end integration tests for the wysh.AI System One decision model.

These tests exercise the full REST API through FastAPI's TestClient,
verifying end-to-end flows from request ingestion through model orchestration
to structured response generation.

All tests use synthetic-only data and respect the deny-by-default boundary.
"""

from __future__ import annotations

from uuid import UUID

from fastapi.testclient import TestClient

from app.auth import make_test_token
from app.review_store import ReviewStore
from app.config import Settings
from app.main import create_app


class TestHealthAndReadiness:
    """System health and readiness endpoint tests."""

    def setup_method(self) -> None:
        self.client = TestClient(create_app(Settings()))

    def test_health_endpoint_returns_ok(self) -> None:
        response = self.client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["clinical_use_authorized"] is False

    def test_readiness_endpoint_returns_ok(self) -> None:
        response = self.client.get("/v1/models/readiness")
        assert response.status_code == 200
        data = response.json()
        assert data["clinical_use_authorized"] is False

    def test_metrics_endpoint_returns_prometheus_format(self) -> None:
        response = self.client.get("/metrics")
        assert response.status_code == 200
        assert "text/plain" in response.headers.get("content-type", "")
        assert "wysh_ai" in response.text


class TestClinicalSnapshotAPI:
    """Snapshot endpoint tests for the WMI-1 snapshot generation API."""

    def setup_method(self) -> None:
        self.client = TestClient(create_app(Settings()))

    def test_snapshot_request_requires_synthetic_flag(self) -> None:
        response = self.client.post("/v1/snapshots", json={
            "patient_id": "real-patient-1",
            "tenant_id": "real-tenant-1",
        })
        assert response.status_code == 403

    def test_snapshot_requires_valid_context(self) -> None:
        response = self.client.post("/v1/snapshots", json={
            "tenant_id": "real-tenant-1",  # not synthetic-prefixed
            "patient_id": "synthetic-patient-1",
            "synthetic": True,
        })
        assert response.status_code == 403

    def test_snapshot_returns_valid_response(self) -> None:
        response = self.client.post("/v1/snapshots", json={
            "tenant_id": "synthetic-tenant-1",
            "patient_id": "synthetic-patient-1",
            "synthetic": True,
            "facts": [
                {"statement": "Synthetic glucose: 154.0", "evidence": [{"source_id": "obs-glucose-001", "source_type": "observation", "recorded_at": "2026-01-01T00:00:00Z"}]},
                {"statement": "Synthetic hba1c_percent: 7.2", "evidence": [{"source_id": "obs-hba1c-001", "source_type": "observation", "recorded_at": "2026-01-01T00:00:00Z"}]},
            ],
        })
        assert response.status_code == 200
        data = response.json()
        assert str(UUID(data["snapshot_id"])) == data["snapshot_id"]
        assert data["patient_id"] == "synthetic-patient-1"
        assert data["tenant_id"] == "synthetic-tenant-1"
        assert data["state"] == "DRAFT"
        assert data["human_review_required"] is True
        assert data["clinical_use_authorized"] is False
        assert len(data["facts"]) == 2

    def test_snapshot_preserves_evidence_across_requests(self) -> None:
        payload = {
            "tenant_id": "synthetic-tenant-1",
            "patient_id": "synthetic-patient-1",
            "synthetic": True,
            "facts": [
                {"statement": "Synthetic hba1c_percent: 7.2", "evidence": [{"source_id": "obs-1", "source_type": "observation", "recorded_at": "2026-01-01T00:00:00Z"}]},
            ],
        }
        r1 = self.client.post("/v1/snapshots", json=payload)
        r2 = self.client.post("/v1/snapshots", json=payload)
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r1.json()["snapshot_id"] != r2.json()["snapshot_id"]
        assert r1.json()["facts"] == r2.json()["facts"] == payload["facts"]
        assert r1.json()["model_id"] == r2.json()["model_id"]

    def test_snapshot_rejects_phi_in_context(self) -> None:
        response = self.client.post("/v1/snapshots", json={
            "tenant_id": "synthetic-tenant-1",
            "patient_id": "synthetic-patient-1",
            "synthetic": True,
            "context": {
                "mrn": "MRN-123456",
                "name": "John Doe",
            },
        })
        assert response.status_code == 422


class TestClinicalDecisionRouter:
    """Administrative decision API; never a clinical diagnosis endpoint."""

    def setup_method(self):
        self.client = TestClient(create_app(Settings()))

    def payload(self):
        return {"tenant_id": "synthetic-tenant-1",
                "patient_id": "synthetic-patient-1", "synthetic": True,
                "question": "Which administrative queue should receive this intake?",
                "permitted_options": ["routine", "review"]}

    def test_decision_requires_synthetic_input(self):
        body = {**self.payload(), "synthetic": False}
        assert self.client.post("/v1/decisions", json=body).status_code == 403

    def test_decision_returns_structured_output(self):
        body = self.payload()
        body["evidence"] = [{"source_id": "obs-1", "source_type": "observation",
                             "recorded_at": "2026-01-01T00:00:00Z"}]
        response = self.client.post("/v1/decisions", json=body)
        assert response.status_code == 200
        data = response.json()
        assert data["decision_id"]
        assert data["provenance"]["input_hash"]
        assert data["human_review_required"] is True
        assert data["clinical_use_authorized"] is False
        assert data["selected_option"] in [None, "routine", "review"]

    def test_decision_abstains_without_sufficient_evidence(self):
        response = self.client.post("/v1/decisions", json=self.payload())
        assert response.status_code == 200
        data = response.json()
        assert data["abstained"] is True
        assert data["selected_option"] is None
        assert data["confidence"] is None


class TestClinicalReview:
    """Authenticated review lifecycle with isolated persistence."""

    def setup_method(self):
        app = create_app(Settings(service_token_secret="review-secret"))
        app.state.review_store.close()
        app.state.review_store = ReviewStore(":memory:")
        self.client = TestClient(app)
        self.identity = {"tenant_id": "synthetic-review-tenant",
                         "patient_id": "synthetic-review-patient"}
        token = make_test_token(
            "review-secret", issuer="wyshcare", audience="wysh-ai",
            tenant_id=self.identity["tenant_id"], patient_ids=[self.identity["patient_id"]],
            scopes=["clinical-review:read", "clinical-review:write"],
            roles=["clinician"], subject="clinician-42",
        )
        self.headers = {"Authorization": f"Bearer {token}"}

    def create_review(self):
        response = self.client.post("/v1/clinical-reviews", headers=self.headers, json={
            **self.identity, "disease_id": "diabetes", "assessment_id": "assessment-1",
            "assessment_input_hash": "a" * 64, "synthetic": True,
        })
        assert response.status_code == 201
        return response.json()

    def test_submit_clinical_review(self):
        data = self.create_review()
        assert data["state"] == "DRAFT"
        assert data["version"] == 1
        assert data["events"][0]["action"] == "created"

    def test_get_clinical_review(self):
        created = self.create_review()
        response = self.client.get(
            f"/v1/clinical-reviews/{created['review_id']}",
            params=self.identity, headers=self.headers,
        )
        assert response.status_code == 200
        assert response.json() == created

    def test_get_nonexistent_review_returns_404(self):
        response = self.client.get("/v1/clinical-reviews/nonexistent-review",
                                   params=self.identity, headers=self.headers)
        assert response.status_code == 404


class TestDiseaseIntelligence:
    """Descriptive disease intelligence contract, not model inference."""

    def setup_method(self):
        self.client = TestClient(create_app(Settings()))

    def test_disease_catalog_is_available(self):
        response = self.client.get("/v1/disease-intelligence/catalog")
        assert response.status_code == 200
        data = response.json()
        assert data["catalog"]["clinical_use_authorized"] is False
        assert data["catalog"]["conditions"]
        assert data["phase1_workflows"]["clinical_use_authorized"] is False

    def assess(self, disease, measurements):
        return self.client.post("/v1/disease-intelligence/disease-specific", json={
            "tenant_id": "synthetic-tenant-1", "patient_id": "synthetic-patient-1",
            "disease_id": disease, "synthetic": True,
            "measurements": [
                {"measurement_id": f"obs-{i}", "metric": metric, "value": value,
                 "unit": unit, "observed_at": "2026-01-01T00:00:00Z",
                 "source_type": "observation"}
                for i, (metric, value, unit) in enumerate(measurements)
            ],
        })

    def check_assessment(self, disease, measurements):
        response = self.assess(disease, measurements)
        assert response.status_code == 200
        data = response.json()
        assert data["disease_id"] == disease
        assert data["clinical_use_authorized"] is False
        assert data["human_review_required"] is True
        assert data["provenance_hash"]
        assert data["status"] in ["DATA_QUALITY_ONLY", "ABSTAINED"]

    def test_diabetes_disease_workflow(self):
        self.check_assessment("diabetes", [("hba1c", 7.2, "%"), ("glucose", 154, "mg/dL")])

    def test_hypertension_disease_workflow(self):
        self.check_assessment("hypertension", [("bp_systolic", 155, "mmHg"), ("bp_diastolic", 95, "mmHg")])

    def test_ckd_disease_workflow(self):
        self.check_assessment("chronic-kidney-disease", [("egfr", 45, "mL/min/1.73m2"), ("urine_albumin", 45, "mg/g")])

    def test_unknown_indication_returns_error(self):
        response = self.assess("nonexistent-disease", [("glucose", 100, "mg/dL")])
        assert response.status_code in (400, 404) or (
            response.status_code == 200 and response.json()["status"] == "ABSTAINED"
            and response.json()["clinical_use_authorized"] is False
        )


class TestSecurityBoundaries:
    """Security boundary tests ensuring synthetic-only and deny-by-default."""

    def setup_method(self) -> None:
        self.client = TestClient(create_app(Settings()))

    def test_real_patient_identifiers_are_rejected(self) -> None:
        response = self.client.post("/v1/snapshots", json={
            "tenant_id": "real-hospital-tenant",
            "patient_id": "real-patient-12345",
            "synthetic": True,
        })
        assert response.status_code == 403

    def test_phi_in_context_is_rejected(self) -> None:
        response = self.client.post("/v1/snapshots", json={
            "tenant_id": "synthetic-tenant-1",
            "patient_id": "synthetic-patient-1",
            "synthetic": True,
            "context": {
                "mrn": "MRN-123456",
                "name": "John Doe",
                "phone": "555-1234",
            },
        })
        assert response.status_code == 422
        assert 'MRN-123456' not in response.text

    def test_phi_in_observation_source_id_is_rejected(self) -> None:
        response = self.client.post("/v1/snapshots", json={
            "tenant_id": "synthetic-tenant-1",
            "patient_id": "synthetic-patient-1",
            "synthetic": True,
            "facts": [
                {
                    "statement": "Synthetic observation",
                    "evidence": [{
                        "source_id": "patient-MRN-12345",
                        "source_type": "observation",
                        "recorded_at": "2026-01-01T00:00:00Z",
                    }],
                },
            ],
        })
        assert response.status_code == 422
        assert 'patient-MRN-12345' not in response.text


class TestAPIVersioning:
    """API versioning tests."""

    def setup_method(self) -> None:
        self.client = TestClient(create_app(Settings()))

    def test_api_v1_prefix_is_used(self) -> None:
        response = self.client.post("/v1/snapshots", json={
            "tenant_id": "synthetic-tenant-1",
            "patient_id": "synthetic-patient-1",
            "synthetic": True,
        })
        assert response.status_code == 200

    def test_unknown_endpoint_returns_404(self) -> None:
        response = self.client.get("/v1/nonexistent-endpoint")
        assert response.status_code == 404
