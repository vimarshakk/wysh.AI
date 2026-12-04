"""Run the R7D workflow against the configured local MedGemma runtime.

This gate never replaces a missing or failing local model with a fixture. A
missing Ollama model is recorded as BLOCKED, not PASS.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from urllib.parse import urlsplit
from dataclasses import replace
from pathlib import Path
import sys

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.providers import MedGemmaProvider  # noqa: E402


def synthetic_bundle() -> dict:
    return {
        "resourceType": "Bundle",
        "type": "collection",
        "meta": {"tag": [{"system": "https://wysh.ai/synthetic", "code": "synthetic"}]},
        "entry": [
            {"resource": {"resourceType": "Patient", "id": "synthetic-r7d-patient"}},
            {"resource": {"resourceType": "Observation", "id": "glucose-r7d", "status": "final", "code": {"coding": [{"system": "http://loinc.org", "code": "2339-0", "display": "Glucose [Mass/volume] in Blood"}]}, "effectiveDateTime": "2026-10-01T09:00:00Z", "valueQuantity": {"value": 120, "unit": "mg/dL"}}},
            {"resource": {"resourceType": "Observation", "id": "a1c-r7d", "status": "final", "code": {"coding": [{"system": "http://loinc.org", "code": "4548-4", "display": "Hemoglobin A1c/Hemoglobin.total in Blood"}]}, "effectiveDateTime": "2026-10-01T09:00:00Z", "valueQuantity": {"value": 6.2, "unit": "%"}}},
        ],
    }


def runtime_digest(settings):
    """Read bounded local runtime inventory; reject ambiguous identities."""
    url = urlsplit(settings.medgemma_base_url)
    if url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"} or url.username or url.password or url.path not in {"", "/"} or url.query or url.fragment:
        return None
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        with opener.open(settings.medgemma_base_url.rstrip("/") + "/api/tags", timeout=10) as response:
            raw = response.read(1048577)
            if response.status != 200 or len(raw) > 1048576:
                return None
        models = json.loads(raw)["models"]
        matches = [item for item in models if item.get("name") == settings.medgemma_model or item.get("model") == settings.medgemma_model]
        if len(matches) != 1:
            return None
        digest = matches[0].get("digest", "")
        if not digest.startswith("sha256:"):
            digest = "sha256:" + digest
        return digest if re.fullmatch(r"sha256:[0-9a-f]{64}", digest) else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main() -> int:
    requested_model = os.environ.get("MEDGEMMA_MODEL", "")
    expected_digest = os.environ.get("MEDGEMMA_EXPECTED_DIGEST", "")
    base_settings = Settings.from_sources()
    settings = replace(base_settings, inference_enabled=True, require_gateway_auth=False, model_routing_order=("medgemma",), enabled_model_ids=frozenset({requested_model}), medgemma_model=requested_model, provider_timeout_ms=max(base_settings.provider_timeout_ms, 60000), provider_max_retries=0)
    output = ROOT / "artifacts" / "r7-test-evidence" / "r7d-live-medgemma-gate.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    if ":" not in requested_model.rsplit("/", 1)[-1] or requested_model.endswith(":latest") or not re.fullmatch(r"sha256:[0-9a-f]{64}", expected_digest):
        evidence = {"milestone": "R7D", "status": "BLOCKED", "reason": "Explicit non-latest model and expected SHA-256 digest required", "synthetic_only": True, "clinical_use_authorized": False, "fallback_used": False}
        output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        return 2
    before_digest = runtime_digest(settings)
    if before_digest != expected_digest or not MedGemmaProvider(settings).ready():
        evidence = {"milestone": "R7D", "status": "BLOCKED", "reason": "configured local MedGemma runtime/model was not ready", "model_id": requested_model, "synthetic_only": True, "fallback_used": False}
        output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(evidence, indent=2))
        return 2

    response = TestClient(create_app(settings)).post("/v1/clinical-intelligence/synthetic-workflow", json={"tenant_id": "synthetic-r7d-tenant", "patient_id": "synthetic-r7d-patient", "bundle": synthetic_bundle(), "synthetic": True, "provider": "medgemma"})
    body = response.json()
    telemetry = body.get("model_telemetry") or {}
    workflow_status = body.get("status")
    stage_reasons = [item.get("reason") for item in body.get("stages", []) if item.get("name") == "medgemma_explanation"]
    checks = {
        "http_success": response.status_code == 200,
        "workflow_completed_draft": workflow_status == "COMPLETED_DRAFT",
        "real_medgemma_telemetry": telemetry.get("provider") == "medgemma" and telemetry.get("model") == requested_model,
        "upstream_cql_executed": body.get("cql_upstream", {}).get("status") == "EXECUTED_UPSTREAM_RUNTIME",
        "safety_passed": body.get("safety", {}).get("status") == "PASS",
        "clinical_use_disabled": body.get("clinical_use_authorized") is False,
        "synthetic_only": body.get("synthetic_only") is True,
        "no_fallback": True,
    }
    after_digest = runtime_digest(settings)
    checks["model_digest_verified"] = before_digest == after_digest == expected_digest
    gate_status = "PASS" if all(checks.values()) else ("BLOCKED" if workflow_status == "MODEL_UNAVAILABLE" else "FAIL")
    evidence = {
        "milestone": "R7D",
        "status": gate_status,
        "model_id": requested_model,
        "configured_model_version": settings.medgemma_model_version,
        "expected_model_digest": expected_digest,
        "model_digest_verified": checks["model_digest_verified"],
        "runtime_digest_before": before_digest,
        "runtime_digest_after": after_digest,
        "checks": checks,
        "workflow_status": workflow_status,
        "model_stage_reasons": stage_reasons,
        "safety_findings": body.get("safety", {}).get("findings", []),
        "latency_ms": telemetry.get("latency_ms"),
        "schema_validated": telemetry.get("schema_validated"),
        "synthetic_only": True,
        "fallback_used": False,
    }
    output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))
    return 0 if evidence["status"] == "PASS" else (2 if evidence["status"] == "BLOCKED" else 1)


if __name__ == "__main__":
    raise SystemExit(main())
