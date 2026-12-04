"""Evaluate versioned generated cohorts without modifying registered v1 assets."""
import argparse
import hashlib
import json
from pathlib import Path

from generate_p7_synthetic_cohorts import PARAMETERS, VERSION, SEED, generate
from train_supervised_baseline_v2 import train


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    manifest = json.loads((args.input / "manifest.json").read_text())
    if manifest["version"] != VERSION or manifest["seed"] != SEED or manifest["synthetic_only"] is not True or manifest["clinical_use_authorized"] is not False:
        raise ValueError("Invalid synthetic manifest")
    args.output.mkdir(parents=True, exist_ok=False)
    for indication in PARAMETERS:
        entry = manifest["datasets"][indication]
        payload = (args.input / f"{indication}-v2.jsonl").read_bytes()
        if hashlib.sha256(payload).hexdigest() != entry["sha256"]:
            raise ValueError("Dataset digest mismatch")
        rows = [json.loads(line) for line in payload.splitlines()]
        if rows != generate(indication):
            raise ValueError("Dataset does not match deterministic generator")
        splits = {name: [r for r in rows if r["partition"] == name] for name in ("train", "validation", "test")}
        if [len(part) for part in splits.values()] != [6000, 2000, 2000]:
            raise ValueError("Unexpected partition sizes")
        result = train(rows, indication, governed_splits=splits)
        result.update(dataset_sha256=entry["sha256"], dataset_version=VERSION,
                      generator_seed=SEED, evidence_status="SYNTHETIC_ENGINEERING_ONLY")
        if result["clinical_use_authorized"] is not False:
            raise ValueError("Clinical authorization prohibited")
        (args.output / f"{indication}.json").write_text(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
