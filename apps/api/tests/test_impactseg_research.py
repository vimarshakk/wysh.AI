from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import make_test_token
from app.config import Settings
from app.impactseg_research import DisabledImpactSegAdapter, ImpactSegRequest, integration_manifest
from app.impactseg_research_api import build_impactseg_research_router


SECRET = "impactseg-research-test-secret"
CONFIG = Settings(service_token_secret=SECRET, service_token_algorithm="HS256", service_token_issuer="wyshcare", service_token_audience="wysh-ai")


def payload(**overrides):
    body = {
        "tenant_id": "synthetic-tenant-1",
        "patient_id": "synthetic-patient-1",
        "study_id": "synthetic-ct-study-1",
        "source_sha256": "a" * 64,
        "input_format": "application/gzip",
        "requested_model": "fine-3d",
        "purpose_of_use": "RESEARCH",
        "de_identification_attested": True,
        "synthetic": True,
    }
    return {**body, **overrides}


def headers(*, purpose="RESEARCH", role="researcher", patient="synthetic-patient-1"):
    token = make_test_token(
        SECRET, issuer="wyshcare", audience="wysh-ai", tenant_id="synthetic-tenant-1",
        patient_ids=[patient], scopes=["imaging:research"], roles=[role], purpose_of_use=purpose,
    )
    return {"Authorization": f"Bearer {token}"}


def client():
    app = FastAPI()
    app.include_router(build_impactseg_research_router(lambda: CONFIG))
    return TestClient(app)


def test_manifest_exposes_research_boundary_not_weights_or_execution():
    manifest = integration_manifest()
    assert manifest["ct_first_only"] is True
    assert manifest["expected_structure_count"] == 126
    assert manifest["model_execution"] == "DISABLED"
    assert manifest["clinical_use_authorized"] is False


def test_disabled_adapter_abstains_without_anatomical_or_diagnostic_output():
    result = DisabledImpactSegAdapter().submit(ImpactSegRequest.model_validate(payload()))
    assert result.status == "ABSTAINED"
    assert result.label_map_reference is None
    assert result.structure_measurements == []
    assert result.clinical_use_authorized is False
    assert result.diagnostic_use_authorized is False
    assert result.provenance.model_artifact_sha256 is None


def test_contract_rejects_non_ct_real_studies_and_invalid_hashes():
    for invalid in (
        payload(modality="MR"),
        payload(synthetic=False),
        payload(study_id="real-ct-study"),
        payload(source_sha256="invalid"),
    ):
        try:
            ImpactSegRequest.model_validate(invalid)
        except ValidationError:
            continue
        if invalid["study_id"] == "real-ct-study":
            result = DisabledImpactSegAdapter().submit(ImpactSegRequest.model_validate(invalid))
            assert result.status == "ABSTAINED"
        else:
            raise AssertionError("invalid request unexpectedly accepted")


def test_api_requires_signed_research_scope_and_abstains():
    app = client()
    assert app.post("/v1/research/imaging/impactseg/jobs", json=payload()).status_code == 401
    assert app.post("/v1/research/imaging/impactseg/jobs", json=payload(), headers=headers(purpose="TREATMENT")).status_code == 403
    response = app.post("/v1/research/imaging/impactseg/jobs", json=payload(), headers=headers())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ABSTAINED"
    assert body["provenance"]["requested_model"] == "fine-3d"
    assert body["clinical_use_authorized"] is False
