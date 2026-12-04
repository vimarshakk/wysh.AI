"""Offline research revision selection, not a serving or authorization API."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Mapping

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .signed_model_artifacts import verify_signed_checkpoint


class ResearchRevisionStore:
    """Operator-owned database; caller must authenticate and authorize operators."""

    def __init__(self, database: Path, artifact_root: Path):
        self.database = database
        self.artifact_root = artifact_root
        with sqlite3.connect(database) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS revisions (
                    model TEXT NOT NULL, revision TEXT NOT NULL,
                    manifest TEXT NOT NULL, signature BLOB NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY(model, revision));
                CREATE TABLE IF NOT EXISTS selected (
                    model TEXT PRIMARY KEY, revision TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS history (
                    sequence INTEGER PRIMARY KEY, model TEXT NOT NULL,
                    previous TEXT, target TEXT NOT NULL, actor TEXT NOT NULL,
                    action TEXT NOT NULL, occurred_at TEXT DEFAULT CURRENT_TIMESTAMP);
            """)

    def register(self, manifest: dict, signature: bytes,
                 trusted_keys: Mapping[str, Ed25519PublicKey]) -> None:
        model, revision = manifest.get("id"), manifest.get("revision")
        self._verify(manifest, signature, model, revision, trusted_keys)
        with sqlite3.connect(self.database) as conn:
            conn.execute("INSERT INTO revisions(model, revision, manifest, signature) VALUES (?, ?, ?, ?)",
                         (model, revision, json.dumps(manifest, sort_keys=True), signature))

    def _verify(self, manifest, signature, model, revision, trusted_keys):
        digest = manifest.get("sha256")
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid artifact digest")
        result = verify_signed_checkpoint(
            self.artifact_root / digest, manifest, signature,
            artifact_root=self.artifact_root, trusted_keys=trusted_keys,
            expected_model_id=model, expected_revision=revision,
        )
        if result.status != "VERIFIED":
            raise ValueError("revision verification failed")

    def select(self, model: str, revision: str, *, expected_current: str | None,
               actor: str, trusted_keys: Mapping[str, Ed25519PublicKey],
               rollback: bool = False) -> None:
        """Compare-and-swap research pointer; rollback requires prior selection."""
        if not actor or not model or not revision:
            raise ValueError("identity required")
        with sqlite3.connect(self.database) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT revision FROM selected WHERE model=?", (model,)).fetchone()
            current = row[0] if row else None
            if current != expected_current or current == revision:
                raise ValueError("revision selection conflict")
            candidate = conn.execute(
                "SELECT manifest, signature, revoked FROM revisions WHERE model=? AND revision=?",
                (model, revision)).fetchone()
            if not candidate or candidate[2]:
                raise ValueError("revision unavailable or revoked")
            if rollback:
                prior = conn.execute(
                    "SELECT 1 FROM history WHERE model=? AND target=? AND action IN ('select', 'rollback')",
                    (model, revision),
                ).fetchone()
                if not prior:
                    raise ValueError("rollback target was never selected")
            self._verify(json.loads(candidate[0]), candidate[1], model, revision, trusted_keys)
            conn.execute("INSERT INTO selected VALUES (?, ?) ON CONFLICT(model) DO UPDATE SET revision=excluded.revision",
                         (model, revision))
            conn.execute("INSERT INTO history(model, previous, target, actor, action) VALUES (?, ?, ?, ?, ?)",
                         (model, current, revision, actor, "rollback" if rollback else "select"))

    def revoke(self, model: str, revision: str, *, actor: str) -> None:
        if not actor:
            raise ValueError("identity required")
        with sqlite3.connect(self.database) as conn:
            conn.execute("BEGIN IMMEDIATE")
            changed = conn.execute("UPDATE revisions SET revoked=1 WHERE model=? AND revision=? AND revoked=0",
                                   (model, revision))
            if changed.rowcount != 1:
                raise ValueError("revision unavailable or already revoked")
            conn.execute("DELETE FROM selected WHERE model=? AND revision=?", (model, revision))
            conn.execute("INSERT INTO history(model, previous, target, actor, action) VALUES (?, ?, ?, ?, ?)",
                         (model, revision, revision, actor, "revoke"))

    def current(self, model: str) -> str | None:
        """Metadata only; never permission to load or serve a model."""
        with sqlite3.connect(self.database) as conn:
            row = conn.execute("SELECT revision FROM selected WHERE model=?", (model,)).fetchone()
            return row[0] if row else None

    def reconcile(self, trusted_keys: Mapping[str, Ed25519PublicKey]) -> list[dict[str, object]]:
        """Read-only inventory of registered revisions; never authorizes serving."""
        with sqlite3.connect(self.database) as conn:
            rows = conn.execute(
                "SELECT r.model, r.revision, r.manifest, r.signature, r.revoked, "
                "CASE WHEN s.revision=r.revision THEN 1 ELSE 0 END "
                "FROM revisions r LEFT JOIN selected s ON s.model=r.model "
                "ORDER BY r.model, r.revision"
            ).fetchall()
        report = []
        for model, revision, manifest, signature, revoked, selected in rows:
            status = "REVOKED" if revoked else "VERIFIED"
            if not revoked:
                try:
                    self._verify(json.loads(manifest), signature, model, revision, trusted_keys)
                except (ValueError, TypeError, AttributeError, OSError):
                    status = "VERIFICATION_FAILED"
            report.append({
                "model_id": model, "revision": revision, "selected": bool(selected),
                "status": status, "clinical_use_authorized": False,
                "serving_authorized": False,
            })
        return report
