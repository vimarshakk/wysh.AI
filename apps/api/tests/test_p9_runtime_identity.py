"""Synthetic transport tests; no actual model execution is claimed."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

SPEC = importlib.util.spec_from_file_location(
    "p9_gate", Path(__file__).resolve().parents[1] / "scripts" / "run_r7d_live_medgemma_gate.py"
)
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)
DIGEST = "sha256:" + "a" * 64


@pytest.mark.parametrize("models,expected", [
    ([{"name": "medgemma:v1", "digest": DIGEST}], DIGEST),
    ([{"name": "medgemma:v1", "digest": "invalid"}], None),
    ([{"name": "medgemma:v1", "digest": DIGEST}] * 2, None),
    ([{"name": "other:v1", "digest": DIGEST}], None),
    ([], None),
])
def test_inventory_identity(models, expected):
    settings = SimpleNamespace(medgemma_base_url="http://127.0.0.1:11434", medgemma_model="medgemma:v1")
    with patch.object(GATE.urllib.request, "build_opener") as build:
        response = MagicMock()
        response.status = 200
        response.read.return_value = json.dumps({"models": models}).encode()
        build.return_value.open.return_value.__enter__.return_value = response
        assert GATE.runtime_digest(settings) == expected


@pytest.mark.parametrize("url", ["https://example.com", "http://127.0.0.1@example.com", "http://localhost/path"])
def test_nonlocal_or_invalid_endpoint(url):
    with patch.object(GATE.urllib.request, "build_opener") as build:
        assert GATE.runtime_digest(SimpleNamespace(medgemma_base_url=url)) is None
        build.assert_not_called()


@pytest.mark.parametrize("payload", [b"not-json", b"x" * 1048577, b"{}"])
def test_malformed_inventory(payload):
    settings = SimpleNamespace(medgemma_base_url="http://localhost:11434", medgemma_model="medgemma:v1")
    with patch.object(GATE.urllib.request, "build_opener") as build:
        response = MagicMock()
        response.status = 200
        response.read.return_value = payload
        build.return_value.open.return_value.__enter__.return_value = response
        assert GATE.runtime_digest(settings) is None


def test_unavailable_runtime():
    settings = SimpleNamespace(medgemma_base_url="http://localhost:11434", medgemma_model="medgemma:v1")
    with patch.object(GATE.urllib.request, "build_opener") as build:
        build.return_value.open.side_effect = OSError("unavailable")
        assert GATE.runtime_digest(settings) is None
