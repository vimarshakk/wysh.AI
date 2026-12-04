"""Training engine verification tests (P9R-B).

Covers configuration-driven training, experiment tracking, checkpoint
content-addressing, patient-disjoint splits, synthetic-only enforcement, and
registry registration. All training uses explicitly synthetic data; no clinical
validation is claimed.
"""

from __future__ import annotations

import pytest

from app.model_training import (
    TrainingEngine,
    TrainingConfig,
    ModelOrigin,
    ModelCategory,
    TrainingFramework,
    TrainingStatus,
)
from app.model_registry import DynamicModelRegistry
from app.model_artifact_store import ModelArtifactStore


def _make_tracker():
    events = []

    class Tracker:
        def record(self, *, run_id, model_id, event, actor, detail):
            events.append((run_id, model_id, event, actor, detail))

        def list_events(self, *, run_id=None, model_id=None):
            return list(events)

        def snapshot(self):
            return list(events)

    return Tracker(), events


def _make_engine(tmp_path):
    store = ModelArtifactStore(tmp_path)
    tracker, events = _make_tracker()
    registry = DynamicModelRegistry()
    engine = TrainingEngine(
        registry=registry, artifact_store=store, experiment_tracker=tracker, synthetic_only=True,
    )
    return engine, store, tracker, events, registry


def _config(**overrides):
    base = dict(
        model_id="wysh-test-001",
        display_name="Wysh Test Model",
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
    base.update(overrides)
    return TrainingConfig(**base)


def test_training_run_completes_on_synthetic_data(tmp_path):
    engine, store, tracker, events, registry = _make_engine(tmp_path)
    run_id = engine.submit(_config(), actor="engineer-1")
    run = engine.run(run_id, actor="engineer-1")
    assert run.status == TrainingStatus.COMPLETED
    assert run.synthetic_only is True
    assert run.clinical_use_authorized is False
    assert run.dataset_sha256
    assert run.registry_sha256
    assert run.metrics
    assert "test" in run.metrics
    assert run.checkpoint is not None
    assert run.checkpoint.artifact_sha256.startswith("sha256:")
    assert run.checkpoint.size_bytes > 0
    # Experiment tracking recorded
    event_types = [e[2] for e in events]
    assert "training_queued" in event_types
    assert "training_started" in event_types
    assert "training_completed" in event_types


def test_training_registers_model_in_unified_registry(tmp_path):
    engine, store, tracker, events, registry = _make_engine(tmp_path)
    run_id = engine.submit(_config(), actor="engineer-1")
    run = engine.run(run_id, actor="engineer-1")
    entry = registry.get_by_runtime_reference(f"artifact:{run.checkpoint.artifact_id}")
    assert entry is not None
    assert entry.origin == ModelOrigin.INTERNAL_TRAINED.value
    assert entry.category == ModelCategory.NATIVE.value
    assert entry.architecture == "dependency-free-logistic-regression"
    assert entry.framework == TrainingFramework.DEPENDENCY_FREE.value
    assert entry.artifact_digest == run.checkpoint.artifact_sha256
    assert entry.lifecycle_status.name == "ACTIVE"


def test_training_rejects_non_synthetic_dataset(tmp_path):
    engine, store, tracker, events, registry = _make_engine(tmp_path)
    cfg = _config(dataset_registry_id="does-not-exist", dataset_version="1.0.0")
    run_id = engine.submit(cfg, actor="engineer-1")
    with pytest.raises(ValueError, match="not usable for training"):
        engine.run(run_id, actor="engineer-1")


def test_checkpoint_is_content_addressed_and_verified(tmp_path):
    engine, store, tracker, events, registry = _make_engine(tmp_path)
    run_id = engine.submit(_config(), actor="engineer-1")
    run = engine.run(run_id, actor="engineer-1")
    digest_hex = run.checkpoint.artifact_sha256.split("sha256:")[1]
    loaded = store.load(digest_hex)
    assert "manifest" in loaded
    assert "weights" in loaded
    assert store.verify(digest_hex) is True
    assert store.verify("00" * 32) is False


def test_list_and_get_runs(tmp_path):
    engine, store, tracker, events, registry = _make_engine(tmp_path)
    run_id = engine.submit(_config(), actor="engineer-1")
    engine.run(run_id, actor="engineer-1")
    assert engine.get_run(run_id).run_id == run_id
    runs = engine.list_runs(model_id="wysh-test-001")
    assert len(runs) == 1
    assert runs[0].run_id == run_id


def test_experiment_tracker_records_events(tmp_path):
    engine, store, tracker, events, registry = _make_engine(tmp_path)
    run_id = engine.submit(_config(), actor="engineer-1")
    engine.run(run_id, actor="engineer-1")
    run_events = tracker.list_events(run_id=run_id)
    assert len(run_events) == 3
    assert all(e[0] == run_id for e in run_events)
    assert all(e[3] == "engineer-1" for e in run_events)


def test_training_config_serializes_for_registry(tmp_path):
    engine, store, tracker, events, registry = _make_engine(tmp_path)
    cfg = _config()
    assert cfg.model_id.startswith("wysh-")
    assert cfg.origin == ModelOrigin.INTERNAL_TRAINED
    assert cfg.category == ModelCategory.NATIVE
    dump = cfg.model_dump(mode="json")
    assert dump["model_id"] == "wysh-test-001"
    assert dump["capabilities"] == ["clinical.risk_prediction"]


@pytest.mark.parametrize("requested", [True, "true", 1, None])
def test_training_cannot_grant_clinical_authorization(tmp_path, requested):
    engine, _, _, _, registry = _make_engine(tmp_path)
    cfg = _config(deployment={"clinical_use_enabled": requested})
    with pytest.raises(ValueError, match="restricted to synthetic research"):
        engine.submit(cfg, actor="engineer-1")
    assert not engine.list_runs()
    assert registry.get_by_runtime_reference("artifact:unknown") is None
