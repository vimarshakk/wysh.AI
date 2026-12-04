"""Local research artifact storage for an operator-owned private directory.

POSIX only. All writers must use this store; not a hostile-filesystem sandbox.
No model loading, deletion, promotion or clinical authorization.
"""
from __future__ import annotations

import fcntl
import os
import re
import tempfile
from hashlib import sha256
from pathlib import Path
from typing import BinaryIO, Protocol

from .model_artifacts import verify_artifact


class ArtifactStore(Protocol):
    def put(self, source: BinaryIO, expected_sha256: str) -> str: ...


class LocalArtifactStore:
    """Serialize writers and atomically publish verified immutable blobs."""

    def __init__(self, root: Path, *, max_bytes: int, max_artifact_bytes: int):
        if not 0 < max_artifact_bytes <= max_bytes:
            raise ValueError("invalid storage limits")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.is_symlink() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
            raise ValueError("private operator-owned root required")
        self.root = root.resolve(strict=True)
        self.max_bytes = max_bytes
        self.max_artifact_bytes = max_artifact_bytes

    def put(self, source: BinaryIO, expected_sha256: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
            raise ValueError("invalid digest")
        target = self.root / expected_sha256
        lock_fd = os.open(self.root / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(lock_fd, "rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if target.is_symlink():
                raise ValueError("symlink rejected")
            if target.exists():
                if verify_artifact(target, expected_sha256, artifact_root=self.root).status != "VERIFIED":
                    raise ValueError("existing artifact corrupted")
                return expected_sha256
            used = sum(item.stat().st_size for item in self.root.iterdir()
                       if item.is_file() and not item.is_symlink())
            limit = min(self.max_artifact_bytes, self.max_bytes - used)
            digest = sha256()
            size = 0
            temp = None
            try:
                with tempfile.NamedTemporaryFile(dir=self.root, prefix=".pending-", delete=False) as handle:
                    temp = Path(handle.name)
                    while chunk := source.read(1024 * 1024):
                        size += len(chunk)
                        if size > limit:
                            raise ValueError("storage quota exceeded")
                        digest.update(chunk)
                        handle.write(chunk)
                    if digest.hexdigest() != expected_sha256:
                        raise ValueError("artifact digest mismatch")
                    handle.flush()
                    os.fchmod(handle.fileno(), 0o400)
                    os.fsync(handle.fileno())
                os.link(temp, target)
                temp.unlink()
                directory_fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
                return expected_sha256
            finally:
                if temp is not None:
                    temp.unlink(missing_ok=True)
