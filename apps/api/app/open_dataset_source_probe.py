"""Bounded availability probes for catalogued open-research datasets.

The probe deliberately requests only the catalogued metadata page using an
HTTP ``HEAD`` request.  It never follows a redirect to an unapproved host,
downloads an artifact, accepts terms, or changes a dataset's authorization.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .open_dataset_governance import catalogued_dataset


class _RejectRedirects(HTTPRedirectHandler):
    """Do not allow a metadata probe to escape its catalogued origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        raise URLError(f"redirect rejected: {newurl}")


@dataclass(frozen=True)
class DatasetSourceProbe:
    """Availability observation, intentionally non-authorizing."""

    dataset_id: str
    source_url: str
    status: str
    http_status: int | None
    content_type: str | None
    training_allowed: bool = False
    clinical_use_authorized: bool = False


def _default_head(url: str, timeout_seconds: float) -> tuple[int, str | None]:
    request = Request(url, method="HEAD", headers={"User-Agent": "wysh-ai-research-metadata-probe/1.0"})
    opener = build_opener(_RejectRedirects())
    with opener.open(request, timeout=timeout_seconds) as response:  # nosec B310: host is catalog pinned
        return int(response.status), response.headers.get("Content-Type")


def probe_open_dataset_source(
    dataset_id: str,
    *,
    timeout_seconds: float = 10.0,
    head_request: Callable[[str, float], tuple[int, str | None]] = _default_head,
) -> DatasetSourceProbe:
    """Probe a registered metadata page without retrieving dataset bytes.

    Callers receive availability only.  A successful response is never proof
    of licensing, provenance, de-identification, training eligibility, or
    clinical authorization.
    """
    if not 0.1 <= timeout_seconds <= 30.0:
        raise ValueError("timeout_seconds must be between 0.1 and 30")
    expected = catalogued_dataset(dataset_id)
    source_url = expected["source_url"]
    parts = urlsplit(source_url)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("catalogue source URL must be absolute HTTPS")
    try:
        status_code, content_type = head_request(source_url, timeout_seconds)
    except (HTTPError, URLError, TimeoutError, OSError):
        # A host can reject HEAD while still serving the documented dataset
        # page. This is an observation failure, not an availability claim.
        return DatasetSourceProbe(dataset_id, source_url, "PROBE_INCONCLUSIVE", None, None)
    status = "REACHABLE_METADATA_UNVERIFIED" if 200 <= status_code < 400 else "PROBE_INCONCLUSIVE"
    return DatasetSourceProbe(dataset_id, source_url, status, status_code, content_type)
