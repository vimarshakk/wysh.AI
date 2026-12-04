"""Source-probe tests use fakes and never contact external dataset hosts."""

from __future__ import annotations

import pytest

from app.open_dataset_source_probe import probe_open_dataset_source


def test_reachable_metadata_is_not_an_intake_authorization():
    result = probe_open_dataset_source(
        "ptb-xl-1.0.3",
        head_request=lambda url, timeout: (200, "text/html; charset=utf-8"),
    )
    assert result.status == "REACHABLE_METADATA_UNVERIFIED"
    assert result.http_status == 200
    assert result.training_allowed is False
    assert result.clinical_use_authorized is False


def test_inconclusive_source_probe_remains_non_authorizing():
    result = probe_open_dataset_source(
        "lidc-idri",
        head_request=lambda url, timeout: (503, "text/html"),
    )
    assert result.status == "PROBE_INCONCLUSIVE"
    assert result.training_allowed is False


def test_unknown_dataset_and_invalid_timeout_are_rejected():
    with pytest.raises(ValueError):
        probe_open_dataset_source("unknown-dataset")
    with pytest.raises(ValueError):
        probe_open_dataset_source("ptb-xl-1.0.3", timeout_seconds=0)
