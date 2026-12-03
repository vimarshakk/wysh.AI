"""Deterministic, bounded, synthetic-only research tool harness.

Imaging models remain external adapters. A tool may return *artifact references*,
not patient data, and an LLM never computes RECIST results in this harness.
"""
from __future__ import annotations
from hashlib import sha256
import json
from typing import Callable

TASKS = ("detect", "segment", "register", "track", "measure", "response")
DEPENDENCIES = {
    "detect": (), "segment": ("detect",), "register": (),
    "track": ("segment", "register"), "measure": ("track",),
    "response": ("measure",),
}

def execute_fixture_harness(plan: dict, adapters: dict[str, Callable[[dict], dict]]) -> dict:
    if (plan.get("schema_version") != "wysh-imaging-agent-v1"
            or plan.get("synthetic_only") is not True
            or plan.get("clinical_use_authorized") is not False
            or plan.get("status") != "PLANNED_ONLY"
            or len(plan.get("steps", [])) != 6):
        raise ValueError("Research-only planned workflow required")
    finished: dict[str, str] = {}
    input_hash = plan.get("input_hash")
    if not isinstance(input_hash, str) or len(input_hash) != 64 or any(x not in "0123456789abcdef" for x in input_hash):
        raise ValueError('Invalid input hash')
    trace = []
    for index, step in enumerate(plan["steps"]):
        task = step.get("task")
        if (task != TASKS[index] or step.get("status") != "BLOCKED"
                or tuple(step.get("depends_on", [])) != DEPENDENCIES[task]):
            raise ValueError("Invalid bounded workflow dependency graph")
        adapter = adapters.get(task)
        if adapter is None:
            return {"status": "ABSTAINED", "blocked_on": task, "trace": trace,
                    "clinical_use_authorized": False, "synthetic_only": True}
        if any(d not in finished for d in DEPENDENCIES[task]):
            raise ValueError("Incomplete dependency")
        payload = {"task": task, "input_hash": plan["input_hash"],
                   "dependencies": {d: finished[d] for d in DEPENDENCIES[task]},
                   "synthetic_only": True}
        result = adapter(payload)
        if (not isinstance(result, dict)
                or result.get("adapter_kind") != "SYNTHETIC_FIXTURE"
                or result.get("clinical_use_authorized") is not False
                or not isinstance(result.get("artifact_hash"), str)
                or len(result["artifact_hash"]) != 64
                or any(c not in "0123456789abcdef" for c in result["artifact_hash"])):
            raise ValueError("Unverified research adapter output")
        finished[task] = result["artifact_hash"]
        trace.append({"task": task, "artifact_hash": result["artifact_hash"],
                      "execution": "SYNTHETIC_FIXTURE_ONLY"})
    transcript_hash = sha256(json.dumps(trace,sort_keys=True).encode()).hexdigest()
    return {"status": "SYNTHETIC_FIXTURE_COMPLETE", "trace":trace,
            "transcript_sha256": transcript_hash, "clinical_use_authorized":False,
            "synthetic_only":True, "model_weights_executed":False,
            "human_review_required":True}
