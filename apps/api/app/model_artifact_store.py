"""Content-addressed artifact storage for trained model checkpoints (P9R-C).

All artifacts are stored under an operator-owned root, addressed by their
SHA-256 digest. Immutable once written; no deletion, promotion, or clinical
authorization. Durable backup remains an external requirement.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any


class ModelArtifactStore:
    """Content-addressed store for training manifests and checkpoints."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def _artifact_path(self, digest_hex: str) -> Path:
        return self.root / f"{digest_hex}.json"

    def store(self, *, artifact_id: str, payload: dict[str, Any]) -> str:
        """Serialize payload to JSON, compute SHA-256, and write immutably.

        Returns the hex digest (without sha256: prefix).
        """
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        digest_hex = hashlib.sha256(raw).hexdigest()
        target = self._artifact_path(digest_hex)
        if target.exists():
            return digest_hex
        lock_path = self.root / ".lock"
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        import fcntl

        # os.fdopen takes ownership of fd; do not close it manually.
        with os.fdopen(fd, "rb") as _lock:
            fcntl.flock(_lock, fcntl.LOCK_EX)
            if target.exists():
                return digest_hex
            tmp: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    dir=self.root, prefix=".pending-", delete=False
                ) as handle:
                    tmp = Path(handle.name)
                    handle.write(raw)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.link(tmp, target)
                tmp.unlink()
            finally:
                if tmp is not None:
                    tmp.unlink(missing_ok=True)
        return digest_hex

    def load(self, digest_hex: str) -> dict[str, Any]:
        path = self._artifact_path(digest_hex)
        if not path.is_file():
            raise FileNotFoundError(f"artifact {digest_hex} not found")
        return json.loads(path.read_text(encoding="utf-8"))

    def verify(self, digest_hex: str) -> bool:
        path = self._artifact_path(digest_hex)
        if not path.is_file():
            return False
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest() == digest_hex
