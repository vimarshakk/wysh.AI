"""Emit metadata-only availability evidence for catalogued open datasets."""

from __future__ import annotations

import json

from app.open_dataset_source_probe import probe_open_dataset_source


def main() -> int:
    probes = [
        probe_open_dataset_source(dataset_id).__dict__
        for dataset_id in ("ptb-xl-1.0.3", "lidc-idri", "medical-segmentation-decathlon")
    ]
    print(json.dumps({"schema_version": "open-dataset-source-probe-v1", "probes": probes}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
