"""P12 model lifecycle and reliability operations tests.

All results are synthetic engineering evidence; no clinical use is claimed.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.ml_ops_lifecycle import (
    BackupStore,
    CapacityPlan,
    DisasterRecovery,
    IncidentResponder,
    ModelLoader,
    SafeCache,
    plan_capacity,
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def test_model_loader_loads_and_unloads(tmp_path) -> None:
    artifact = tmp_path / "model.bin"
    payload = b"synthetic-model-weights"
    artifact.write_bytes(payload)
    expected = _sha256_file(artifact)

    loader = ModelLoader(max_loaded_models=2)
    entry = loader.load(
        model_id="mdl-1",
        artifact_path=artifact,
        expected_sha256=expected,
        clinical_approved=False,
    )
    assert entry["model_id"] == "mdl-1"
    assert entry["sha256"] == expected
    assert entry["clinical_approved"] is False
    assert loader.is_loaded(model_id="mdl-1") is True
    assert "mdl-1" in loader.loaded_models()

    unloaded = loader.unload(model_id="mdl-1")
    assert unloaded["model_id"] == "mdl-1"
    assert loader.is_loaded(model_id="mdl-1") is False


def test_model_loader_rejects_digest_mismatch(tmp_path) -> None:
    artifact = tmp_path / "model.bin"
    artifact.write_bytes(b"wrong-content")
    loader = ModelLoader(max_loaded_models=2)
    with pytest.raises(ValueError, match="digest mismatch"):
        loader.load(
            model_id="mdl-1",
            artifact_path=artifact,
            expected_sha256="sha256:" + "a" * 64,
        )


def test_model_loader_rejects_missing_and_symlink(tmp_path) -> None:
    loader = ModelLoader(max_loaded_models=2)
    with pytest.raises(FileNotFoundError):
        loader.load(
            model_id="mdl-1",
            artifact_path=tmp_path / "missing.bin",
            expected_sha256="sha256:" + "a" * 64,
        )

    real = tmp_path / "real.bin"
    real.write_bytes(b"data")
    link = tmp_path / "link.bin"
    link.symlink_to(real)
    with pytest.raises(ValueError, match="symbolic links are not permitted"):
        loader.load(
            model_id="mdl-1",
            artifact_path=link,
            expected_sha256=_sha256_file(real),
        )


def test_model_loader_enforces_capacity(tmp_path) -> None:
    artifacts = []
    for i in range(3):
        p = tmp_path / f"m{i}.bin"
        p.write_bytes(f"model-{i}".encode())
        artifacts.append(p)

    loader = ModelLoader(max_loaded_models=2)
    loader.load(model_id="m0", artifact_path=artifacts[0], expected_sha256=_sha256_file(artifacts[0]))
    loader.load(model_id="m1", artifact_path=artifacts[1], expected_sha256=_sha256_file(artifacts[1]))
    with pytest.raises(ValueError, match="model load capacity reached"):
        loader.load(model_id="m2", artifact_path=artifacts[2], expected_sha256=_sha256_file(artifacts[2]))


def test_model_loader_unload_missing_raises(tmp_path) -> None:
    loader = ModelLoader(max_loaded_models=2)
    with pytest.raises(KeyError, match="not loaded"):
        loader.unload(model_id="nonexistent")


def test_safe_cache_eviction_and_hit_rate(tmp_path) -> None:
    cache = SafeCache(max_entries=3, max_bytes=100)
    cache.put(key="a", value=1, size_bytes=10)
    cache.put(key="b", value=2, size_bytes=10)
    cache.put(key="c", value=3, size_bytes=10)
    assert cache.get(key="a") == 1
    assert cache.get(key="b") == 2
    assert cache.get(key="c") == 3
    # Add a fourth, evicts least recently used ("b" was accessed before "c"? order: a,b,c; get a -> b,c,a; get b -> c,a,b; get c -> a,b,c; put d -> evicts a)
    cache.put(key="d", value=4, size_bytes=10)
    assert cache.get(key="a") is None  # evicted
    assert cache.get(key="b") == 2
    assert cache.get(key="c") == 3
    assert cache.get(key="d") == 4

    status = cache.status()
    assert status["entry_count"] == 3
    assert status["current_bytes"] == 30
    assert 0.0 <= status["hit_rate"] <= 1.0
    assert status["synthetic_only"] is True
    assert status["clinical_use_authorized"] is False


def test_safe_cache_rejects_oversized_entry(tmp_path) -> None:
    cache = SafeCache(max_entries=10, max_bytes=10)
    with pytest.raises(ValueError, match="exceeds cache max_bytes"):
        cache.put(key="big", value="x" * 100, size_bytes=100)


def test_backup_store_write_and_restore(tmp_path) -> None:
    store = BackupStore(tmp_path)
    payload = b"synthetic-backup-payload"
    artifact = store.backup(kind="registry", payload=payload)
    assert artifact.kind == "registry"
    assert artifact.sha256.startswith("sha256:")
    assert artifact.size_bytes == len(payload)
    assert artifact.path.is_file()

    restored = store.restore(artifact_id=artifact.artifact_id)
    assert restored.restored is True
    assert restored.sha256_verified is True
    assert restored.error is None


def test_backup_store_restore_missing_artifact(tmp_path) -> None:
    store = BackupStore(tmp_path)
    result = store.restore(artifact_id=f"backup_registry_{'a' * 64}")
    assert result.restored is False
    assert result.sha256_verified is False
    assert result.error == "artifact not found"


def test_backup_store_list_by_kind(tmp_path) -> None:
    store = BackupStore(tmp_path)
    store.backup(kind="registry", payload=b"reg-data")
    store.backup(kind="metrics", payload=b"metrics-data")
    store.backup(kind="registry", payload=b"reg-data-2")
    registry_backups = store.list_backups(kind="registry")
    assert len(registry_backups) == 2
    metrics_backups = store.list_backups(kind="metrics")
    assert len(metrics_backups) == 1


def test_disaster_recovery_dry_run(tmp_path) -> None:
    store = BackupStore(tmp_path)
    store.backup(kind="registry", payload=b"reg-data")
    dr = DisasterRecovery(backup_store=store)
    result = dr.dry_run(required_kinds=["registry"])
    assert result["kinds"]["registry"]["backup_count"] == 1
    assert result["kinds"]["registry"]["verified_restores"] == 1
    assert result["all_available"] is True
    assert result["synthetic_only"] is True
    assert result["clinical_use_authorized"] is False


def test_disaster_recovery_dry_run_missing_kind(tmp_path) -> None:
    store = BackupStore(tmp_path)
    dr = DisasterRecovery(backup_store=store)
    result = dr.dry_run(required_kinds=["audit"])
    assert result["kinds"]["audit"]["backup_count"] == 0
    assert result["kinds"]["audit"]["verified_restores"] == 0
    assert result["all_available"] is False


def test_incident_responder_open_add_action_resolve(tmp_path) -> None:
    responder = IncidentResponder()
    incident = responder.open_incident(
        title="Rate limit misconfigured",
        severity="high",
        impact_summary="Synthetic tenant requests throttled unexpectedly",
    )
    assert incident.status == "open"
    assert incident.severity == "high"
    assert incident.incident_id.startswith("inc_")

    responder.add_action(incident_id=incident.incident_id, action="Adjusted rate limit config")
    responder.add_action(incident_id=incident.incident_id, action="Validated with load test")
    resolved = responder.resolve(incident_id=incident.incident_id)
    assert resolved.status == "resolved"
    assert resolved.resolved_at is not None
    assert len(resolved.actions) == 2

    incidents = responder.list_incidents(status="open")
    assert len(incidents) == 0
    resolved_list = responder.list_incidents(status="resolved")
    assert len(resolved_list) == 1


def test_incident_responder_resolve_missing_raises() -> None:
    responder = IncidentResponder()
    with pytest.raises(KeyError, match="not found"):
        responder.resolve(incident_id="inc_missing")


def test_plan_capacity_basic() -> None:
    plan = plan_capacity(
        observed_throughput_rps=50.0,
        observed_error_rate=0.01,
        observed_concurrency=10,
        headroom_factor=2.0,
    )
    assert isinstance(plan, CapacityPlan)
    assert plan.observed_throughput_rps == 50.0
    assert plan.observed_error_rate == 0.01
    assert plan.observed_concurrency == 10
    assert plan.recommended_max_concurrency == 20
    assert plan.recommended_rate_limit_rps == 100.0
    assert plan.headroom_factor == 2.0
    assert plan.synthetic_only is True
    assert plan.clinical_use_authorized is False


def test_plan_capacity_rejects_invalid() -> None:
    with pytest.raises(ValueError):
        plan_capacity(observed_throughput_rps=50.0, observed_error_rate=0.01, observed_concurrency=10, headroom_factor=0.5)
    with pytest.raises(ValueError):
        plan_capacity(observed_throughput_rps=-1.0, observed_error_rate=0.01, observed_concurrency=10)
    with pytest.raises(ValueError):
        plan_capacity(observed_throughput_rps=50.0, observed_error_rate=1.5, observed_concurrency=10)
