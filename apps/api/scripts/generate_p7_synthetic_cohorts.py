"""Generate original synthetic engineering cohorts; never clinical data."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from random import Random

from train_supervised_baseline_v2 import FEATURES, LABELS

VERSION = "2.0.0"
SEED = 20261204
COUNT = 10000
PARAMETERS = {
    "diabetes": ((6.5, 1.0), (140, 35)),
    "hypertension": ((135, 18), (85, 12)),
    "ckd": ((75, 18), (60, 25)),
}


def generate(indication):
    """Fixed artificial outcome mechanism, unrelated to clinical diagnosis."""
    rng = Random(SEED + list(PARAMETERS).index(indication))
    rows = []
    for i in range(COUNT):
        partition = "train" if i < 6000 else "validation" if i < 8000 else "test"
        a, b = rng.gauss(0, 1), rng.gauss(0, 1)
        age = rng.randint(18, 85)
        probability = 1 / (1 + math.exp(-(0.7 * a + 0.5 * b + 0.2 * (age - 50) / 20)))
        label = int(rng.random() < probability)
        shifted = partition == "test" and i % 20 == 0
        if shifted:
            a += 8
        first, second = PARAMETERS[indication]
        features = FEATURES[indication]
        rows.append({"patient_id": f"synthetic-p7-v2-{indication}-{i:05d}",
                     features[0]: round(max(0.01, first[0] + first[1] * a), 6),
                     features[1]: round(max(0.01, second[0] + second[1] * b), 6),
                     features[2]: age, LABELS[indication]: label,
                     "observed_at": "2026-01-01T00:00:00Z",
                     "partition": partition, "injected_shift": shifted})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = {"version": VERSION, "seed": SEED, "synthetic_only": True,
                "clinical_use_authorized": False, "datasets": {}}
    for indication in PARAMETERS:
        rows = generate(indication)
        payload = "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows).encode()
        filename = f"{indication}-v2.jsonl"
        (args.output / filename).write_bytes(payload)
        manifest["datasets"][indication] = {"path": filename, "sha256": hashlib.sha256(payload).hexdigest(),
                                            "n": len(rows), "split_counts": {"train": 6000, "validation": 2000, "test": 2000}}
    (args.output / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
