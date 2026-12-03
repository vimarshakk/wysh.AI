"""Research-only imaging orchestration. No external model execution or clinical claims."""
from dataclasses import dataclass
from hashlib import sha256
import json
from typing import Literal

Task = Literal["detect", "segment", "register", "track", "measure", "response"]
DEPENDENCIES = {"detect": (), "segment": ("detect",), "register": (),
                "track": ("segment", "register"), "measure": ("track",),
                "response": ("measure",)}
MODELS = {"detect": "VoxTell", "segment": "nnInteractive", "register": "uniGradICON",
          "track": "LongiTrack", "measure": "deterministic-measurement",
          "response": "RECIST-1.1-candidate"}

@dataclass(frozen=True)
class Study:
    patient_id: str
    study_id: str
    digest: str

def plan_longitudinal(baseline: Study, followup: Study) -> dict:
    if (not baseline.patient_id.startswith("synthetic-")
        or baseline.patient_id != followup.patient_id
        or baseline.study_id == followup.study_id
        or any(len(s.digest) != 64 or any(c not in "0123456789abcdef" for c in s.digest)
               for s in (baseline, followup))):
        raise ValueError("Invalid synthetic longitudinal study pair")
    payload = {"baseline": baseline.study_id, "followup": followup.study_id,
               "input_hashes": [baseline.digest, followup.digest]}
    return {"schema_version": "wysh-imaging-agent-v1", **payload,
            "input_hash": sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
            "steps": [{"task": task, "candidate": MODELS[task],
                       "depends_on": list(deps), "status": "BLOCKED",
                       "reason": "Adapter, license and execution evidence not approved"}
                      for task, deps in DEPENDENCIES.items()],
            "status": "PLANNED_ONLY", "clinical_use_authorized": False,
            "human_review_required": True, "synthetic_only": True}
