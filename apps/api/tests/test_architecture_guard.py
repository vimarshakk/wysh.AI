"""Architecture guard: prevents hardcoded model identifiers in production code.

No application workflow, inference service, clinical pipeline, API controller
or runtime orchestration component may depend on a hardcoded foundation-model
name. Model identity must live only in the canonical dynamic registry
configuration and verification fixtures.

This test scans the P9R model-agnostic modules and fails if any of them
contain a hardcoded model identifier (provider:tag style foundation-model
name) used for model selection or routing.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

# P9R model-agnostic modules that must never reference a concrete foundation
# model name for model selection or routing.
P9R_MODULES = [
    "apps/api/app/model_registry.py",
    "apps/api/app/model_adapter.py",
    "apps/api/app/capability_router.py",
    "apps/api/app/model_orchestration.py",
    "apps/api/app/model_management_api.py",
]

# Hardcoded foundation-model identifiers that must not appear as literals
# in model-selection/routing logic. Model identity is configuration-only.
FORBIDDEN_MODEL_IDENTIFIERS = [
    "medgemma:4b",
    "medgemma:latest",
    "gemini-2.5-flash",
    "llama3.2:3b",
    "qwen2.5:7b",
    "medgemma-candidate",
]


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _module_source(module: str) -> str:
    return (_repo_root() / module).read_text(encoding="utf-8")


@pytest.mark.parametrize("module", P9R_MODULES)
def test_p9r_module_has_no_hardcoded_model_identifiers(module: str) -> None:
    source = _module_source(module)
    for identifier in FORBIDDEN_MODEL_IDENTIFIERS:
        # Match the identifier as a string literal or bare token, but not
        # inside a comment explaining the rule.
        re.compile(
            r'["\']' + re.escape(identifier) + r'["\']' + r"|" + re.escape(identifier),
        )
        # Filter out docstring/comment lines that merely reference the rule.
        code_lines = [
            line
            for line in source.splitlines()
            if identifier in line and not line.lstrip().startswith("#")
            and '"""' not in line and "'''" not in line
        ]
        assert not any(identifier in line for line in code_lines), (
            f"{module} contains hardcoded model identifier {identifier!r}; "
            "model identity must come from the dynamic registry only"
        )


def test_forbidden_identifiers_are_defined() -> None:
    """Sanity check: the guard actually has identifiers to check."""
    assert len(FORBIDDEN_MODEL_IDENTIFIERS) >= 3


def test_registry_path_is_configuration_not_code() -> None:
    """The canonical registry is a JSON configuration file, not hardcoded in code."""
    registry = _repo_root() / "packages" / "contracts" / "model-registry.json"
    assert registry.exists()
