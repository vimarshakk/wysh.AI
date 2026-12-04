"""Synthetic-only research lesion registry; SQLite transactions and append-only evidence.

This is NOT a WyshCare clinical registry, PACS or PHI store.
"""
from __future__ import annotations
import hashlib
import json
import sqlite3
from pathlib import Path

DDL = """
CREATE TABLE IF NOT EXISTS reviewed_lesions (
 tenant TEXT NOT NULL, patient TEXT NOT NULL, lesion_id TEXT NOT NULL,
 organ TEXT NOT NULL, is_node INTEGER NOT NULL,
 PRIMARY KEY (tenant, patient, lesion_id)
);
CREATE TABLE IF NOT EXISTS lesion_visits (
 tenant TEXT NOT NULL, patient TEXT NOT NULL, lesion_id TEXT NOT NULL,
 study_id TEXT NOT NULL, day INTEGER NOT NULL, axis_mm REAL, status TEXT NOT NULL,
 mask_sha256 TEXT NOT NULL, reviewer TEXT NOT NULL, evidence_sha256 TEXT NOT NULL,
 PRIMARY KEY (tenant, patient, lesion_id, study_id),
 FOREIGN KEY (tenant, patient, lesion_id) REFERENCES reviewed_lesions(tenant,patient,lesion_id)
);
"""

class ResearchLesionRegistry:
    def __init__(self, path: Path):
        self.path = Path(path)
        if str(self.path) == ":memory:":
            raise ValueError("Use an explicit persistent research artifact path")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(DDL)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def _subject(tenant: str, patient: str):
        if not tenant.startswith("synthetic-") or not patient.startswith("synthetic-"):
            raise ValueError("Registry is restricted to synthetic identifiers")

    def register_lesion(self, *, tenant: str, patient: str, lesion_id: str,
                        organ: str, is_node: bool):
        self._subject(tenant, patient)
        if not lesion_id or not organ:
            raise ValueError("Lesion ID and organ required")
        with self._connect() as db:
            db.execute("INSERT INTO reviewed_lesions VALUES(?,?,?,?,?)",
                       (tenant, patient, lesion_id, organ, int(is_node)))

    def record_review(self, *, tenant: str, patient: str, lesion_id: str,
                      study_id: str, day: int, axis_mm: float | None,
                      status: str, mask_sha256: str, reviewer: str):
        self._subject(tenant, patient)
        import math
        if status not in {"PRESENT", "ABSENT", "TOO_SMALL", "NOT_ASSESSED"}:
            raise ValueError("Invalid lesion status")
        invalid_axis = axis_mm is not None and (not math.isfinite(axis_mm) or axis_mm < 0)
        invalid_hash = len(mask_sha256) != 64 or any(c not in "0123456789abcdef" for c in mask_sha256)
        if not study_id or not reviewer or day < 0 or invalid_axis or invalid_hash:
            raise ValueError("Invalid reviewed observation")
        payload = {"tenant":tenant,"patient":patient,"lesion_id":lesion_id,
                   "study_id":study_id,"day":day,"axis_mm":axis_mm,"status":status,
                   "mask_sha256":mask_sha256,"reviewer":reviewer}
        digest = hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        with self._connect() as db:
            db.execute("INSERT INTO lesion_visits VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (tenant,patient,lesion_id,study_id,day,axis_mm,status,
                        mask_sha256,reviewer,digest))
        return digest

    def timeline(self, *, tenant: str, patient: str):
        self._subject(tenant, patient)
        with self._connect() as db:
            rows = db.execute("""SELECT l.lesion_id,l.organ,l.is_node,v.study_id,v.day,
                                        v.axis_mm,v.status,v.mask_sha256,v.evidence_sha256
                                 FROM reviewed_lesions l LEFT JOIN lesion_visits v
                                 ON l.tenant=v.tenant AND l.patient=v.patient
                                 AND l.lesion_id=v.lesion_id
                                 WHERE l.tenant=? AND l.patient=?
                                 ORDER BY v.day,l.lesion_id""",(tenant,patient)).fetchall()
        return [{"lesion_id":r[0],"organ":r[1],"is_node":bool(r[2]),"study_id":r[3],
                 "day":r[4],"axis_mm":r[5],"status":r[6],
                 "mask_sha256":r[7],"evidence_sha256":r[8]} for r in rows]
