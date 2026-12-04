"""Dynamic model registry verification tests (P9R Phase 9 mandatory items).

Covers:
1. Register a previously unknown model without modifying application code.
3. Rename display name without breaking inference.
4. Change runtime model reference through configuration.
5. Register multiple models supporting the same capability.
6. Disable a model without restarting the application.
8. Reject artifact digest mismatches.
10. Prevent unvalidated models from clinical activation.
11. Verify tenant isolation.
12. Verify deterministic model rollback.
13. Verify concurrent registry updates.
"""

from __future__ import annotations

import threading

import pytest

from app.model_registry import (
    DynamicModelRegistry,
    ModelCapability,
    ModelEntry,
    ModelLifecycleStatus,
    ModelProvider,
    ValidationStatus,
)


def _make_entry(
    *,
    immutable_id: str = "mdl_test0001",
    runtime_reference: str = "test-model:latest",
    provider: ModelProvider = ModelProvider.OLLAMA,
    capabilities=None,
    version: str = "1.0.0",
    artifact_digest: str | None = "sha256:" + "a" * 64,
    validation_status: ValidationStatus = ValidationStatus.VERIFIED_ENGINEERING,
    lifecycle_status: ModelLifecycleStatus = ModelLifecycleStatus.REGISTERED,
    clinical_approval: bool = False,
    tenant_permissions=None,
) -> ModelEntry:
    return ModelEntry(
        immutable_id=immutable_id,
        display_name="Test Model",
        runtime_reference=runtime_reference,
        provider=provider,
        capabilities=[ModelCapability(c) for c in (capabilities or ["clinical.reasoning"])],
        version=version,
        artifact_digest=artifact_digest,
        validation_status=validation_status,
        lifecycle_status=lifecycle_status,
        clinical_approval=clinical_approval,
        tenant_permissions=tenant_permissions or [],
    )


def test_register_unknown_model_without_code_change() -> None:
    """Item 1: register a previously unknown model name (zero code change)."""
    registry = DynamicModelRegistry()
    entry = registry.register(
        display_name="Wysh Clinical Intelligence",
        runtime_reference="medgemma:r7d-local-verify",
        provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning", "clinical.summarization"],
        version="1.0.0",
        artifact_digest="sha256:" + "b" * 64,
        actor="admin",
        reason="register new model",
    )
    assert entry.immutable_id.startswith("mdl_")
    assert entry.runtime_reference == "medgemma:r7d-local-verify"
    assert entry.lifecycle_status == ModelLifecycleStatus.REGISTERED
    fetched = registry.get(entry.immutable_id)
    assert fetched.display_name == "Wysh Clinical Intelligence"


def test_register_duplicate_runtime_reference_rejected() -> None:
    registry = DynamicModelRegistry()
    registry.register(
        display_name="A", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    with pytest.raises(ValueError, match="already registered"):
        registry.register(
            display_name="B", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
            capabilities=["clinical.reasoning"], actor="admin",
        )


def test_rename_display_name_without_breaking_inference() -> None:
    """Item 3: rename display name; immutable_id and routing unchanged."""
    registry = DynamicModelRegistry()
    entry = registry.register(
        display_name="Old Name", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    renamed = registry.rename_display_name(entry.immutable_id, new_display_name="New Name", actor="admin")
    assert renamed.display_name == "New Name"
    assert renamed.immutable_id == entry.immutable_id
    assert renamed.runtime_reference == "m:1"
    # immutable_id still resolves after rename
    assert registry.get(entry.immutable_id).display_name == "New Name"


def test_change_runtime_reference_through_configuration() -> None:
    """Item 4: change underlying runtime model reference via config."""
    registry = DynamicModelRegistry()
    entry = registry.register(
        display_name="M", runtime_reference="old-model:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    updated = registry.update_runtime_reference(
        entry.immutable_id, new_runtime_reference="new-model:2", actor="admin",
        reason="swap weights",
    )
    assert updated.runtime_reference == "new-model:2"
    assert registry.get_by_runtime_reference("new-model:2") is not None
    assert registry.get_by_runtime_reference("old-model:1") is None


def test_register_multiple_models_same_capability() -> None:
    """Item 5: multiple models supporting the same capability."""
    registry = DynamicModelRegistry()
    e1 = registry.register(
        display_name="Model A", runtime_reference="m-a:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    e2 = registry.register(
        display_name="Model B", runtime_reference="m-b:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    candidates = registry.get_by_capability("clinical.reasoning")
    assert len(candidates) == 2
    ids = {c.immutable_id for c in candidates}
    assert ids == {e1.immutable_id, e2.immutable_id}


def test_disable_model_without_restart() -> None:
    """Item 6: disable a model without restarting the application."""
    registry = DynamicModelRegistry()
    entry = registry.register(
        display_name="M", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    registry.activate(entry.immutable_id, actor="admin")
    assert registry.get(entry.immutable_id).lifecycle_status == ModelLifecycleStatus.ACTIVE
    disabled = registry.disable(entry.immutable_id, actor="admin", reason="maintenance")
    assert disabled.lifecycle_status == ModelLifecycleStatus.DISABLED
    # Capability resolution excludes disabled models
    assert registry.resolve_capability("clinical.reasoning") is None


def test_reject_artifact_digest_mismatch() -> None:
    """Item 8: reject artifact digest mismatches (fail closed)."""
    registry = DynamicModelRegistry()
    entry = registry.register(
        display_name="M", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    # First set a valid digest, then try to verify with a mismatching one.
    registry.verify_artifact(
        entry.immutable_id, expected_digest="sha256:" + "a" * 64, actor="admin",
    )
    with pytest.raises(ValueError, match="digest mismatch"):
        registry.verify_artifact(
            entry.immutable_id,
            expected_digest="sha256:" + "c" * 64,
            actor="admin",
        )
    # Existing digest unchanged after rejected verification
    assert registry.get(entry.immutable_id).artifact_digest == "sha256:" + "a" * 64


def test_verify_artifact_matches() -> None:
    registry = DynamicModelRegistry()
    entry = registry.register(
        display_name="M", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    verified = registry.verify_artifact(
        entry.immutable_id, expected_digest="sha256:" + "a" * 64, actor="admin",
    )
    assert verified.artifact_digest == "sha256:" + "a" * 64
    assert verified.provenance.sha256_verified is True


def test_prevent_unvalidated_models_from_clinical_activation() -> None:
    """Item 10: unvalidated models cannot be clinically activated."""
    registry = DynamicModelRegistry()
    entry = registry.register(
        display_name="M", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
        validation_status=ValidationStatus.UNVERIFIED,
    )
    # Mark clinical approval attempted but unverified
    entry.clinical_approval = True
    with pytest.raises(ValueError, match="independent validation"):
        registry.activate(entry.immutable_id, actor="admin", reason="clinical activate")


def test_tenant_isolation() -> None:
    """Item 11: tenant permissions gate model access."""
    registry = DynamicModelRegistry()
    entry_a = registry.register(
        display_name="Tenant A model", runtime_reference="m-a:1",
        provider=ModelProvider.OLLAMA, capabilities=["clinical.reasoning"],
        tenant_permissions=["tenant-a"], actor="admin",
    )
    entry_b = registry.register(
        display_name="Tenant B model", runtime_reference="m-b:1",
        provider=ModelProvider.OLLAMA, capabilities=["clinical.reasoning"],
        tenant_permissions=["tenant-b"], actor="admin",
    )
    registry.activate(entry_a.immutable_id, actor="admin")
    registry.activate(entry_b.immutable_id, actor="admin")
    assert registry.resolve_capability("clinical.reasoning", tenant_id="tenant-a") is not None
    assert registry.resolve_capability("clinical.reasoning", tenant_id="tenant-b") is not None
    # A model with tenant restrictions is not visible to a different tenant
    result_a = registry.resolve_capability("clinical.reasoning", tenant_id="tenant-a")
    assert result_a is not None
    assert "tenant-a" in (result_a.tenant_permissions or [])


def test_deterministic_model_rollback() -> None:
    """Item 12: deterministic rollback to a previously verified version."""
    registry = DynamicModelRegistry()
    entry = registry.register(
        display_name="M", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], version="1.0.0", actor="admin",
    )
    registry.update_metadata(
        entry.immutable_id, updates={"version": "2.0.0"}, actor="admin", reason="upgrade",
    )
    assert registry.get(entry.immutable_id).version == "2.0.0"
    rolled = registry.rollback_model(entry.immutable_id, target_version="1.0.0", actor="admin", reason="rollback")
    assert rolled.version == "1.0.0"
    # Rollback is recorded in history
    assert any(e.action == "rollback" for e in rolled.lifecycle_history)


def test_concurrent_registry_updates() -> None:
    """Item 13: concurrent registry updates are atomic and versioned."""
    registry = DynamicModelRegistry()
    registry.register(
        display_name="Base", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    errors: list[BaseException] = []

    def worker(suffix: str) -> None:
        try:
            registry.register(
                display_name=f"Worker {suffix}",
                runtime_reference=f"m-worker-{suffix}",
                provider=ModelProvider.OLLAMA,
                capabilities=["clinical.reasoning"],
                actor="admin",
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(str(i),)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, f"concurrent update errors: {errors}"
    # Version strictly increased for every registration
    assert registry.snapshot().version >= 11
    candidates = registry.get_by_capability("clinical.reasoning")
    assert len(candidates) == 11  # base + 10 workers


def test_resolve_capability_fail_closed_when_none_eligible() -> None:
    registry = DynamicModelRegistry()
    registry.register(
        display_name="Disabled", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )  # REGISTERED, not ACTIVE
    assert registry.resolve_capability("clinical.reasoning") is None


def test_registry_snapshot_and_rollback_versioned() -> None:
    registry = DynamicModelRegistry()
    registry.register(
        display_name="M", runtime_reference="m:1", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    v1 = registry.snapshot().version
    registry.register(
        display_name="M2", runtime_reference="m:2", provider=ModelProvider.OLLAMA,
        capabilities=["clinical.reasoning"], actor="admin",
    )
    v2 = registry.snapshot().version
    assert v2 > v1
    registry.rollback(v1, actor="admin", reason="test rollback")
    assert registry.snapshot().version > v2
    # After rollback to v1, only the base model remains
    candidates = registry.get_by_capability("clinical.reasoning")
    assert len(candidates) == 1
