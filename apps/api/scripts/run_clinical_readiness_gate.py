"""Write a fail-closed clinical-readiness decision from reviewed evidence."""

from __future__ import annotations

import json
from pathlib import Path

from app.clinical_readiness import ClinicalReadinessManifest, assess_clinical_readiness


ROOT = Path(__file__).parents[3]
INPUT = ROOT / "artifacts" / "clinical-readiness" / "attestation.json"
OUTPUT = ROOT / "artifacts" / "clinical-readiness" / "gate.json"


def main() -> int:
    raw = json.loads(INPUT.read_text(encoding="utf-8")) if INPUT.is_file() else {}
    manifest = ClinicalReadinessManifest.model_validate(raw)
    decision = assess_clinical_readiness(manifest)
    report = {
        "schema_version": "wysh-clinical-readiness-gate-v1",
        "input_present": INPUT.is_file(),
        **decision.model_dump(mode="json"),
        "production_deployment": "NO_GO",
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": decision.status, "output": str(OUTPUT)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
