"""Research fixture boundary regression tests."""
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.audit import InMemoryAuditSink
from app.auth import make_test_token
from app.registry import load_registry
from app.research_inference_api import build_research_inference_router


def test_research_fixture_boundary():
    settings = SimpleNamespace(
        environment="development", service_token_algorithm="HS256",
        service_token_secret="test-only-secret", service_token_issuer="test",
        service_token_audience="research", enabled_model_ids=["synthetic-arithmetic-v1"],
    )
    app = FastAPI()
    app.state.audit_sink = InMemoryAuditSink()
    app.state.model_registry = load_registry()

    @app.middleware("http")
    async def correlation(request, call_next):
        request.state.correlation_id = "test-correlation"
        return await call_next(request)

    app.include_router(build_research_inference_router(lambda: settings))
    client = TestClient(app)
    path = "/v1/research/inference/execute"
    body = {"tenant_id": "synthetic-test", "model_id": "synthetic-arithmetic-v1",
            "fixture_id": "fixture-v1", "mode": "shadow"}
    token = make_test_token(
        settings.service_token_secret, issuer="test", audience="research",
        tenant_id="synthetic-test", patient_ids=[], scopes=["research:execute"],
        roles=["researcher"], purpose_of_use="RESEARCH",
    )
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, json={**body, "patient": "forbidden"}, headers=headers).status_code == 422
    assert client.post(path, json={**body, "model_id": "unknown"}, headers=headers).status_code == 422
    assert client.post(path, json={**body, "tenant_id": "synthetic-other"}, headers=headers).status_code == 401
    response = client.post(path, json=body, headers=headers)
    assert response.status_code == 200
    assert response.json()["result"] == 6
    assert response.json()["clinical_use_authorized"] is False
    assert response.json()["trained_model_executed"] is False
    assert response.json()["writeback_allowed"] is False
    assert len(app.state.audit_sink.events) == 1
    assert app.state.audit_sink.chain_is_valid()
    entry = next(item for item in app.state.model_registry.models
                 if item.id == body["model_id"])
    entry.enabled = False
    assert client.post(path, json=body, headers=headers).status_code == 403
    entry.enabled = True
    entry.clinical_approved = True
    assert client.post(path, json=body, headers=headers).status_code == 403
    entry.clinical_approved = False
    settings.enabled_model_ids = []
    assert client.post(path, json=body, headers=headers).status_code == 403
    settings.environment = "production"
    assert client.post(path, json=body, headers=headers).status_code == 503
