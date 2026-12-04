"""Training & evaluation API verification tests (P9R-B / P9R-C).

Covers authenticated model management endpoints with RBAC and tenant isolation:
submit/execute/get/list training runs, classification & segmentation evaluation.
All state is synthetic-only; clinical use remains disabled.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.model_registry import DynamicModelRegistry
from app.model_training import (
    TrainingEngine,
    TrainingConfig,
    ModelOrigin,
    ModelCategory,
    TrainingFramework,
)
from app.model_evaluation import EvaluationEngine
from app.model_artifact_store import ModelArtifactStore
from app.training_api import build_training_api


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
    sig = base64.urlsafe_b64encode(hmac.new(b"test-secret", f"{header}.{payload}".encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
    return f"Bearer {header}.{payload}.{sig}"


def _client(registry: DynamicModelRegistry, engine: TrainingEngine, eval_engine: EvaluationEngine, store: ModelArtifactStore):
    router = build_training_api(
        settings_provider=lambda: _settings(),
        get_training_engine=lambda: engine,
        get_evaluation_engine=lambda: eval_engine,
        get_registry=lambda: registry,
        get_artifact_store=lambda: store,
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


def _submit_config(registry, engine):
    config = TrainingConfig(
        model_id="wysh-api-test-001",
        display_name="Wysh API Test Model",
        origin=ModelOrigin.INTERNAL_TRAINED,
        category=ModelCategory.NATIVE,
        architecture="dependency-free-logistic-regression",
        framework=TrainingFramework.DEPENDENCY_FREE,
        task="clinical.risk_prediction",
        capabilities=["clinical.risk_prediction"],
        dataset_registry_id="wysh.synthetic.diabetes.review.v1",
        dataset_version="1.0.0",
        training={"epochs": 300, "learning_rate": 0.08},
        evaluation={"metrics": ["sensitivity", "specificity"]},
        deployment={"clinical_use_enabled": False, "validation_required": True},
        seed=20261024,
    )
    return engine.submit(config, actor="engineer-1")


def test_submit_and_execute_training_run(tmp_path):
    registry = _registry()
    store = ModelArtifactStore(tmp_path)
    eval_engine = EvaluationEngine(synthetic_only=True)
    engine = TrainingEngine(registry=registry, artifact_store=store, experiment_tracker=type("T", (), {"record": lambda self, **kw: None, "list_events": lambda self, **kw: [], "snapshot": lambda self: []})(), synthetic_only=True)
    client = _client(registry, engine, eval_engine, store)
    run_id = _submit_config(registry, engine)
    resp = client.post(f"/v1/training/runs/{run_id}/execute", headers={"Authorization": _auth_header()})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["run_id"] == run_id
    assert body["status"] == "completed"
    assert body["synthetic_only"] is True
    assert body["clinical_use_authorized"] is False
    assert body["metrics"]["test"]["accuracy"] > 0


def test_get_training_run(tmp_path):
    registry = _registry()
    store = ModelArtifactStore(tmp_path)
    eval_engine = EvaluationEngine(synthetic_only=True)
    engine = TrainingEngine(registry=registry, artifact_store=store, experiment_tracker=type("T", (), {"record": lambda self, **kw: None, "list_events": lambda self, **kw: [], "snapshot": lambda self: []})(), synthetic_only=True)
    client = _client(registry, engine, eval_engine, store)
    run_id = _submit_config(registry, engine)
    client.post(f"/v1/training/runs/{run_id}/execute", headers={"Authorization": _auth_header()})
    resp = client.get(f"/v1/training/runs/{run_id}", headers={"Authorization": _auth_header()})
    assert resp.status_code == 200
    assert resp.json()["run_id"] == run_id


def test_list_training_runs(tmp_path):
    registry = _registry()
    store = ModelArtifactStore(tmp_path)
    eval_engine = EvaluationEngine(synthetic_only=True)
    engine = TrainingEngine(registry=registry, artifact_store=store, experiment_tracker=type("T", (), {"record": lambda self, **kw: None, "list_events": lambda self, **kw: [], "snapshot": lambda self: []})(), synthetic_only=True)
    client = _client(registry, engine, eval_engine, store)
    _submit_config(registry, engine)
    resp = client.get("/v1/training/runs", headers={"Authorization": _auth_header()})
    assert resp.status_code == 200
    assert len(resp.json()) == 1


def test_classification_evaluation_api(tmp_path):
    registry = _registry()
    store = ModelArtifactStore(tmp_path)
    eval_engine = EvaluationEngine(synthetic_only=True)
    engine = TrainingEngine(registry=registry, artifact_store=store, experiment_tracker=type("T", (), {"record": lambda self, **kw: None, "list_events": lambda self, **kw: [], "snapshot": lambda self: []})(), synthetic_only=True)
    client = _client(registry, engine, eval_engine, store)
    resp = client.post(
        "/v1/training/evaluation/classification",
        headers={"Authorization": _auth_header()},
        json={
            "model_id": "mdl-test",
            "dataset_registry_id": "wysh.synthetic.diabetes.review.v1",
            "dataset_version": "1.0.0",
            "dataset_sha256": "sha256:" + "a" * 64,
            "labels": [0, 1, 0, 1],
            "probabilities": [0.1, 0.9, 0.2, 0.8],
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["evaluation_type"] == "classification"
    assert body["status"] == "completed"
    assert body["synthetic_only"] is True


def test_segmentation_evaluation_api(tmp_path):
    registry = _registry()
    store = ModelArtifactStore(tmp_path)
    eval_engine = EvaluationEngine(synthetic_only=True)
    engine = TrainingEngine(registry=registry, artifact_store=store, experiment_tracker=type("T", (), {"record": lambda self, **kw: None, "list_events": lambda self, **kw: [], "snapshot": lambda self: []})(), synthetic_only=True)
    client = _client(registry, engine, eval_engine, store)
    resp = client.post(
        "/v1/training/evaluation/segmentation",
        headers={"Authorization": _auth_header()},
        json={
            "model_id": "mdl-seg",
            "dataset_registry_id": "wysh.synthetic.validation.v1",
            "dataset_version": "1.0.0",
            "dataset_sha256": "sha256:" + "b" * 64,
            "ground_truth_masks": [[[1, 0], [0, 1]]],
            "predicted_masks": [[[1, 0], [0, 1]]],
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["evaluation_type"] == "segmentation"
    assert body["status"] == "completed"


def test_training_requires_admin_role(tmp_path):
    import base64
    import hashlib
    import hmac
    import json
    import time

    registry = _registry()
    store = ModelArtifactStore(tmp_path)
    eval_engine = EvaluationEngine(synthetic_only=True)
    engine = TrainingEngine(registry=registry, artifact_store=store, experiment_tracker=type("T", (), {"record": lambda self, **kw: None, "list_events": lambda self, **kw: [], "snapshot": lambda self: []})(), synthetic_only=True)
    client = _client(registry, engine, eval_engine, store)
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
    config = TrainingConfig(
        model_id="wysh-api-test-002",
        display_name="Wysh API Test Model 2",
        origin=ModelOrigin.INTERNAL_TRAINED,
        category=ModelCategory.NATIVE,
        architecture="dependency-free-logistic-regression",
        framework=TrainingFramework.DEPENDENCY_FREE,
        task="clinical.risk_prediction",
        capabilities=["clinical.risk_prediction"],
        dataset_registry_id="wysh.synthetic.diabetes.review.v1",
        dataset_version="1.0.0",
        training={"epochs": 300, "learning_rate": 0.08},
        evaluation={"metrics": ["sensitivity"]},
        deployment={"clinical_use_enabled": False, "validation_required": True},
        seed=20261024,
    )
    resp = client.post(
        "/v1/training/runs",
        headers={"Authorization": token},
        json={"config": config.model_dump(mode="json")},
    )
    assert resp.status_code == 403


def test_unauthenticated_rejected(tmp_path):
    registry = _registry()
    store = ModelArtifactStore(tmp_path)
    eval_engine = EvaluationEngine(synthetic_only=True)
    engine = TrainingEngine(registry=registry, artifact_store=store, experiment_tracker=type("T", (), {"record": lambda self, **kw: None, "list_events": lambda self, **kw: [], "snapshot": lambda self: []})(), synthetic_only=True)
    client = _client(registry, engine, eval_engine, store)
    config = TrainingConfig(
        model_id="wysh-api-test-003",
        display_name="Wysh API Test Model 3",
        origin=ModelOrigin.INTERNAL_TRAINED,
        category=ModelCategory.NATIVE,
        architecture="dependency-free-logistic-regression",
        framework=TrainingFramework.DEPENDENCY_FREE,
        task="clinical.risk_prediction",
        capabilities=["clinical.risk_prediction"],
        dataset_registry_id="wysh.synthetic.diabetes.review.v1",
        dataset_version="1.0.0",
        training={"epochs": 300, "learning_rate": 0.08},
        evaluation={"metrics": ["sensitivity"]},
        deployment={"clinical_use_enabled": False, "validation_required": True},
        seed=20261024,
    )
    resp = client.post(
        "/v1/training/runs",
        headers={},
        json={"config": config.model_dump(mode="json")},
    )
    assert resp.status_code == 401, resp.text
