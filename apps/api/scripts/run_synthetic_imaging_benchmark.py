"""Execute the versioned synthetic imaging harness benchmark.

No real scans, GPU models, patient records or clinically validated claims.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from app.imaging_benchmark import evaluate_detection, validation_gate

FIXTURES = [
    {"patient_id":"synthetic-imaging-001","synthetic":True,
     "truth_ids":["L1","L2"],"predicted_ids":["L1","FP1"]},
    {"patient_id":"synthetic-imaging-002","synthetic":True,
     "truth_ids":["L3"],"predicted_ids":["L3"]},
    {"patient_id":"synthetic-imaging-003","synthetic":True,
     "truth_ids":[],"predicted_ids":[]},
]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = evaluate_detection(FIXTURES)
    result["model_id"] = "synthetic-fixed-fixture-only"
    result["model_executed"] = False
    result["external_dataset_used"] = False
    result["clinical_validation"] = validation_gate({})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as handle:
        json.dump(result, handle, indent=2)

if __name__ == "__main__":
    main()
