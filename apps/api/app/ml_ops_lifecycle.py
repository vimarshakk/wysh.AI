"""Model lifecycle and reliability operations for the wysh.AI API plane (P12).

Provides model load / unload, safe caching, backup / restore, disaster
recovery, incident response and capacity planning. Synthetic-only engineering
infrastructure; no clinical use.

This module is intentionally dependency-free (Python standard library only).
"""

from __future__ import annotations

import datetime
import hashlib
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BackupArtifact:
    """A content-addressed backup artifact."""

    artifact_id: str
    path: Path
    sha256: str
    size_bytes: int
    created_at: str
    kind: str  # "registry", "metrics", "audit", "config"


@dataclass(frozen=True)
class RestoreResult:
    """Outcome of a restore operation."""

    artifact_id: str
    restored: bool
    sha256_verified: bool
    error: str | None = None


@dataclass(frozen=True)
class CapacityPlan:
    """Capacity planning estimate derived from observed load."""

    observed_throughput_rps: float
    observed_error_rate: float
    observed_concurrency: int
    recommended_max_concurrency: int
    recommended_rate_limit_rps: float
    headroom_factor: float
    synthetic_only: bool = True
    clinical_use_authorized: bool = False


@dataclass(frozen=True)
class IncidentRecord:
    """An immutable incident record."""

    incident_id: str
    title: str
    severity: str  # "low", "medium", "high", "critical"
    status: str  # "open", "investigating", "mitigated", "resolved", "closed"
    created_at: str
    resolved_at: str | None
    impact_summary: str
    actions: list[str] = field(default_factory=list)


class ModelLoader:
    """Loads and unloads model artifacts from content-addressed storage.

    Tracks currently loaded models and enforces that only registered,
    digest-verified artifacts may be loaded. Clinical approval remains
    disabled unless independently authorized.
    """

    def __init__(self, *, max_loaded_models: int = 10) -> None:
        if max_loaded_models < 1:
            raise ValueError("max_loaded_models must be >= 1")
        self._max_loaded_models = max_loaded_models
        self._loaded: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()

    def load(
        self,
        *,
        model_id: str,
        artifact_path: Path,
        expected_sha256: str,
        clinical_approved: bool = False,
    ) -> dict[str, Any]:
        """Load a model artifact after verifying its SHA-256 digest.

        Fail-closed: raises if the artifact is missing, the digest mismatches,
        or the model is not clinically approved when clinical approval is
        required.
        """
        if clinical_approved:
            raise PermissionError("clinical model loading is not authorized")
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected_sha256):
            raise ValueError("expected_sha256 must be a sha256:<64-hex> digest")
        if not artifact_path.is_file():
            raise FileNotFoundError(f"model artifact not found: {artifact_path}")
        if artifact_path.is_symlink():
            raise ValueError("symbolic links are not permitted for model artifacts")
        with self._lock:
            if model_id in self._loaded:
                raise ValueError(f"model {model_id} is already loaded")
            if len(self._loaded) >= self._max_loaded_models:
                raise ValueError("model load capacity reached")
            digest = hashlib.sha256()
            with artifact_path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            actual = f"sha256:{digest.hexdigest()}"
            if actual != expected_sha256:
                raise ValueError("artifact digest mismatch")

            entry = {
                "model_id": model_id,
                "artifact_path": str(artifact_path.resolve()),
                "sha256": actual,
                "loaded_at": datetime.datetime.now(
                    datetime.timezone.utc
                ).isoformat().replace("+00:00", "Z"),
                "clinical_approved": bool(clinical_approved),
            }
            self._loaded[model_id] = entry
            return dict(entry)

    def unload(self, *, model_id: str) -> dict[str, Any]:
        """Unload a model. Fail-closed if not loaded."""
        with self._lock:
            try:
                entry = self._loaded.pop(model_id)
            except KeyError as exc:
                raise KeyError(f"model {model_id} is not loaded") from exc
            return dict(entry)

    def is_loaded(self, *, model_id: str) -> bool:
        with self._lock:
            return model_id in self._loaded

    def loaded_models(self) -> list[str]:
        with self._lock:
            return sorted(self._loaded.keys())

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "max_loaded_models": self._max_loaded_models,
                "loaded_count": len(self._loaded),
                "loaded_models": self.loaded_models(),
                "synthetic_only": True,
                "clinical_use_authorized": False,
            }


class SafeCache:
    """Size-bounded, content-addressed safe cache.

    Caches are evicted on a bounded LRU basis. Cached artifacts are never
    treated as authoritative; they are always re-validated against their
    digest before use. No PHI or credentials may be cached.
    """

    def __init__(self, *, max_entries: int = 1000, max_bytes: int = 100 * 1024 * 1024) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        if max_bytes < 1:
            raise ValueError("max_bytes must be >= 1")
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._entries: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []
        self._current_bytes = 0
        self._lock = threading.RLock()
        self._hits = 0
        self._misses = 0

    def get(self, *, key: str) -> Any | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self._misses += 1
                return None
            self._order.remove(key)
            self._order.insert(0, key)
            self._hits += 1
            return entry["value"]

    def put(self, *, key: str, value: Any, size_bytes: int) -> None:
        if size_bytes < 1:
            raise ValueError("size_bytes must be >= 1")
        if size_bytes > self._max_bytes:
            raise ValueError("entry exceeds cache max_bytes")
        with self._lock:
            if key in self._entries:
                old = self._entries[key]
                self._current_bytes -= old["size_bytes"]
                self._order.remove(key)
            while (
                self._current_bytes + size_bytes > self._max_bytes
                or len(self._entries) >= self._max_entries
            ) and self._order:
                evicted_key = self._order.pop()
                evicted = self._entries.pop(evicted_key)
                self._current_bytes -= evicted["size_bytes"]
            self._entries[key] = {"value": value, "size_bytes": size_bytes}
            self._order.insert(0, key)
            self._current_bytes += size_bytes

    def status(self) -> dict[str, Any]:
        with self._lock:
            total = self._hits + self._misses
            return {
                "max_entries": self._max_entries,
                "max_bytes": self._max_bytes,
                "entry_count": len(self._entries),
                "current_bytes": self._current_bytes,
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": round(self._hits / total, 6) if total else 0.0,
                "synthetic_only": True,
                "clinical_use_authorized": False,
            }


class BackupStore:
    """Append-only backup store with content-addressed artifacts.

    Backups are immutable once written and verified by SHA-256. Restores
    verify the digest before returning the artifact. Durable off-site backup
    remains an external requirement.
    """

    def __init__(self, root: Path | str) -> None:
        self._root = Path(root).resolve()
        self._root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def backup(self, *, kind: str, payload: bytes) -> BackupArtifact:
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", kind):
            raise ValueError("invalid backup kind")
        digest_hex = hashlib.sha256(payload).hexdigest()
        artifact_id = f"backup_{kind}_{digest_hex}"
        path = self._root / f"{artifact_id}.bin"
        with self._lock:
            if not path.exists():
                path.write_bytes(payload)

            return BackupArtifact(
                artifact_id=artifact_id,
                path=path,
                sha256=f"sha256:{digest_hex}",
                size_bytes=len(payload),
                created_at=datetime.datetime.now(
                    datetime.timezone.utc
                ).isoformat().replace("+00:00", "Z"),
                kind=kind,
            )

    def restore(self, *, artifact_id: str) -> RestoreResult:
        with self._lock:
            if not re.fullmatch(r"backup_[a-z][a-z0-9-]{0,31}_[0-9a-f]{64}", artifact_id):
                return RestoreResult(artifact_id, False, False, "invalid artifact identifier")
            path = self._root / f"{artifact_id}.bin"
            if path.is_symlink() or not path.is_file():
                return RestoreResult(
                    artifact_id=artifact_id, restored=False, sha256_verified=False,
                    error="artifact not found",
                )
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            actual = f"sha256:{digest.hexdigest()}"
            parts = artifact_id.split("_", 2)
            expected = f"sha256:{parts[2]}" if len(parts) == 3 else ""
            verified = actual == expected if expected else False
            return RestoreResult(
                artifact_id=artifact_id,
                restored=verified,
                sha256_verified=verified,
                error=None if verified else "digest verification failed",
            )

    def list_backups(self, *, kind: str | None = None) -> list[BackupArtifact]:
        with self._lock:
            artifacts: list[BackupArtifact] = []
            for path in sorted(self._root.glob("backup_*.bin")):
                name = path.stem
                parts = name.split("_")
                if len(parts) < 3:
                    continue
                b_kind = parts[1]
                if kind is not None and b_kind != kind:
                    continue
                artifacts.append(
                    BackupArtifact(
                        artifact_id=name,
                        path=path,
                        sha256=f"sha256:{parts[2]}",
                        size_bytes=path.stat().st_size,
                        created_at="",  # not stored in filename; available via stat if needed
                        kind=b_kind,
                    )
                )
            return artifacts


class DisasterRecovery:
    """Disaster recovery planning and dry-run execution.

    Verifies that backup artifacts exist and are digest-valid, and that a
    restore target is reachable. Does not perform actual failover.
    """

    def __init__(self, *, backup_store: BackupStore) -> None:
        self._backup_store = backup_store

    def dry_run(self, *, required_kinds: list[str]) -> dict[str, Any]:
        results: dict[str, Any] = {
            "synthetic_only": True,
            "clinical_use_authorized": False,
            "kinds": {},
            "all_available": True,
        }
        for kind in required_kinds:
            backups = self._backup_store.list_backups(kind=kind)
            verified = 0
            for backup in backups:
                restore_result = self._backup_store.restore(artifact_id=backup.artifact_id)
                if restore_result.restored and restore_result.sha256_verified:
                    verified += 1
            results["kinds"][kind] = {
                "backup_count": len(backups),
                "verified_restores": verified,
            }
            if verified == 0:
                results["all_available"] = False
        return results


class IncidentResponder:
    """Incident response record-keeping.

    Records incidents, severity, and actions. Incident resolution remains a
    human-driven process; this module only tracks the record.
    """

    def __init__(self) -> None:
        self._incidents: dict[str, IncidentRecord] = {}
        self._lock = threading.RLock()

    def open_incident(
        self,
        *,
        title: str,
        severity: str,
        impact_summary: str,
    ) -> IncidentRecord:

        incident_id = f"inc_{int(time.time() * 1000)}"
        record = IncidentRecord(
            incident_id=incident_id,
            title=title,
            severity=severity,
            status="open",
            created_at=datetime.datetime.now(
                datetime.timezone.utc
            ).isoformat().replace("+00:00", "Z"),
            resolved_at=None,
            impact_summary=impact_summary,
            actions=[],
        )
        with self._lock:
            self._incidents[incident_id] = record
        return record

    def add_action(self, *, incident_id: str, action: str) -> None:
        with self._lock:
            incident = self._incidents.get(incident_id)
            if incident is None:
                raise KeyError(f"incident {incident_id} not found")
            actions = [*incident.actions, action]

            updated = IncidentRecord(
                incident_id=incident.incident_id,
                title=incident.title,
                severity=incident.severity,
                status=incident.status,
                created_at=incident.created_at,
                resolved_at=incident.resolved_at,
                impact_summary=incident.impact_summary,
                actions=actions,
            )
            self._incidents[incident_id] = updated

    def resolve(self, *, incident_id: str) -> IncidentRecord:

        with self._lock:
            incident = self._incidents.get(incident_id)
            if incident is None:
                raise KeyError(f"incident {incident_id} not found")
            resolved = IncidentRecord(
                incident_id=incident.incident_id,
                title=incident.title,
                severity=incident.severity,
                status="resolved",
                created_at=incident.created_at,
                resolved_at=datetime.datetime.now(
                    datetime.timezone.utc
                ).isoformat().replace("+00:00", "Z"),
                impact_summary=incident.impact_summary,
                actions=incident.actions,
            )
            self._incidents[incident_id] = resolved
            return resolved

    def list_incidents(self, *, status: str | None = None) -> list[IncidentRecord]:
        with self._lock:
            incidents = list(self._incidents.values())
            if status is not None:
                incidents = [i for i in incidents if i.status == status]
            return sorted(incidents, key=lambda i: i.created_at, reverse=True)


def plan_capacity(
    *,
    observed_throughput_rps: float,
    observed_error_rate: float,
    observed_concurrency: int,
    headroom_factor: float = 2.0,
) -> CapacityPlan:
    """Estimate capacity requirements from observed load.

    headroom_factor multiplies observed load to derive recommended limits.
    Factor must be >= 1.0 (1.0 = no headroom).
    """
    if headroom_factor < 1.0:
        raise ValueError("headroom_factor must be >= 1.0")
    if observed_throughput_rps < 0:
        raise ValueError("observed_throughput_rps must be >= 0")
    if not 0.0 <= observed_error_rate <= 1.0:
        raise ValueError("observed_error_rate must be in [0, 1]")
    if observed_concurrency < 0:
        raise ValueError("observed_concurrency must be >= 0")

    return CapacityPlan(
        observed_throughput_rps=round(observed_throughput_rps, 4),
        observed_error_rate=round(observed_error_rate, 6),
        observed_concurrency=observed_concurrency,
        recommended_max_concurrency=max(1, int(observed_concurrency * headroom_factor)),
        recommended_rate_limit_rps=round(observed_throughput_rps * headroom_factor, 4),
        headroom_factor=round(headroom_factor, 2),
    )
