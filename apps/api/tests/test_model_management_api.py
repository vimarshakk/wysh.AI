"""Model management API verification tests (P9R Phase 9).

Covers the authenticated model management endpoints with RBAC and tenant
isolation: register, get, update, validate, activate, disable, rollback,
capabilities, health.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.model_management_api import build_model_management_router
from app.model_registry import (
    DynamicModelRegistry,
    ModelLifecycleStatus,
    ModelProvider,
    ValidationStatus,
)


def _settings():
    class S:
        environment = "development"
        service_token_secret = "test-secret"
        service_token_issuer = "wyshcare"
        service_token_audience = "wysh-ai"
        service_token_algorithm = "HS256"

    return S()


def _registry() -> DynamicModelRegistry:
    registry = DynamicModelRegistry()
    entry = registry.register(
        display_name="Existing Model",
        runtime_reference="existing:1",
        provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"],
        version="1.0.0",
        actor="admin",
        validation_status=ValidationStatus.VERIFIED_ENGINEERING,
    )
    registry.activate(entry.immutable_id, actor="admin")
    return registry


def _auth_header(role: str = "model-admin") -> str:
    import base64
    import hashlib
    import hmac
    import json
    import time

    now = int(time.time())
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    claims = {
        "iss": "wyshcare",
        "aud": "wysh-ai",
        "sub": "admin",
        "iat": now,
        "exp": now + 300,
        "tenant_id": "synthetic-system",
        "patient_ids": ["*"],
        "scope": ["model:read", "model:write"],
        "roles": [role],
    }
    payload = base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode()).rstrip(b"=").decode()
    sig = base64.urlsafe_b64encode(
        hmac.new(b"test-secret", f"{header}.{payload}".encode(), hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    return f"Bearer {header}.{payload}.{sig}"


def _client(registry: DynamicModelRegistry):
    router = build_model_management_router(
        settings_provider=lambda: _settings(),
        get_registry=lambda: registry,
    )
    from fastapi import FastAPI, Request

    app = FastAPI()
    app.include_router(router)
    app.state.audit_sink = _NullAuditSink()

    @app.middleware("http")
    async def _correlation_id_middleware(request: Request, call_next):
        request.state.correlation_id = "test-correlation-id"
        return await call_next(request)

    return TestClient(app)


class _NullAuditSink:
    def append(self, *args, **kwargs):
        return None


def _first_model_id(registry: DynamicModelRegistry) -> str:
    models = registry.list_models()
    assert models
    return models[0].immutable_id


def test_list_models_returns_registered() -> None:
    registry = _registry()
    client = _client(registry)
    resp = client.get("/v1/models", headers={"Authorization": _auth_header()})
    assert resp.status_code == 200
    assert len(resp.json()) >= 1


def test_list_models_capability_filter() -> None:
    registry = _registry()
    client = _client(registry)
    resp = client.get(
        "/v1/models",
        headers={"Authorization": _auth_header(), "X-Capability": "clinical.reasoning"},
    )
    assert resp.status_code == 200
    for m in resp.json():
        assert "clinical.reasoning" in m["capabilities"]


def test_register_model() -> None:
    registry = DynamicModelRegistry()
    client = _client(registry)
    resp = client.post(
        "/v1/models",
        headers={"Authorization": _auth_header()},
        json={
            "display_name": "Wysh Clinical Intelligence",
            "runtime_reference": "medgemma:r7d-local-verify",
            "provider": "ollama",
            "capabilities": ["clinical.reasoning", "clinical.summarization"],
            "version": "1.0.0",
            "artifact_digest": "sha256:" + "b" * 64,
            "synthetic_only": True,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["immutable_id"].startswith("mdl_")
    assert body["runtime_reference"] == "medgemma:r7d-local-verify"


def test_register_model_requires_admin_role() -> None:
    registry = DynamicModelRegistry()
    client = _client(registry)
    # role "clinician" lacks model-admin
    import base64
    import hashlib
    import hmac
    import json
    import time

    now = int(time.time())
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    claims = {
        "iss": "wyshcare", "aud": "wysh-ai", "sub": "clinician", "iat": now,
        "exp": now + 300, "tenant_id": "synthetic-system", "patient_ids": ["*"],
        "scope": ["model:write"], "roles": ["clinician"],
    }
    payload = base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode()).rstrip(b"=").decode()
    sig = base64.urlsafe_b64encode(hmac.new(b"test-secret", f"{header}.{payload}".encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
    token = f"Bearer {header}.{payload}.{sig}"
    resp = client.post(
        "/v1/models",
        headers={"Authorization": token},
        json={"display_name": "X", "runtime_reference": "x:1", "provider": "ollama", "capabilities": []},
    )
    assert resp.status_code == 403


def test_get_model() -> None:
    registry = _registry()
    client = _client(registry)
    mid = _first_model_id(registry)
    resp = client.get(f"/v1/models/{mid}", headers={"Authorization": _auth_header()})
    assert resp.status_code == 200
    assert resp.json()["immutable_id"] == mid


def test_get_model_not_found() -> None:
    registry = _registry()
    client = _client(registry)
    resp = client.get("/v1/models/mdl_nonexistent", headers={"Authorization": _auth_header()})
    assert resp.status_code == 404


def test_update_model_metadata() -> None:
    registry = _registry()
    client = _client(registry)
    mid = _first_model_id(registry)
    resp = client.patch(
        f"/v1/models/{mid}",
        headers={"Authorization": _auth_header()},
        json={"display_name": "Renamed Model"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["display_name"] == "Renamed Model"


def test_validate_model_artifact() -> None:
    registry = _registry()
    client = _client(registry)
    mid = _first_model_id(registry)
    resp = client.post(
        f"/v1/models/{mid}/validate",
        headers={"Authorization": _auth_header()},
        json={"expected_digest": "sha256:" + "a" * 64},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["sha256_verified"] is True


def test_activate_model() -> None:
    registry = DynamicModelRegistry()
    registry.register(
        display_name="M", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    client = _client(registry)
    mid = _first_model_id(registry)
    resp = client.post(f"/v1/models/{mid}/activate", headers={"Authorization": _auth_header()}, json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["lifecycle_status"] == ModelLifecycleStatus.ACTIVE.value


def test_disable_model() -> None:
    registry = _registry()
    client = _client(registry)
    mid = _first_model_id(registry)
    resp = client.post(f"/v1/models/{mid}/disable", headers={"Authorization": _auth_header()}, json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["lifecycle_status"] == ModelLifecycleStatus.DISABLED.value


def test_rollback_model() -> None:
    registry = DynamicModelRegistry()
    registry.register(
        display_name="M", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], version="1.0.0", actor="admin",
    )
    client = _client(registry)
    mid = _first_model_id(registry)
    resp = client.post(
        f"/v1/models/{mid}/rollback",
        headers={"Authorization": _auth_header()},
        json={"target_version": "1.0.0", "reason": "test"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["version"] == "1.0.0"


def test_list_capabilities() -> None:
    registry = DynamicModelRegistry()
    client = _client(registry)
    resp = client.get("/v1/models/capabilities")
    assert resp.status_code == 200
    assert "clinical.reasoning" in resp.json()
    assert "imaging.detection" in resp.json()


def test_model_health() -> None:
    registry = _registry()
    client = _client(registry)
    mid = _first_model_id(registry)
    resp = client.get(f"/v1/models/{mid}/health", headers={"Authorization": _auth_header()})
    assert resp.status_code == 200
    body = resp.json()
    assert body["immutable_id"] == mid
    assert "runtime_reference" in body
    assert "lifecycle_status" in body


def test_unauthenticated_rejected() -> None:
    registry = DynamicModelRegistry()
    client = _client(registry)
    resp = client.get("/v1/models")
    assert resp.status_code == 401
