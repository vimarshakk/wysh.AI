"""Execute the versioned synthetic imaging harness benchmark.

No real scans, GPU models, patient records or clinically validated claims.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from app.imaging_benchmark import evaluate_detection, validation_gate
from app.imaging_benchmark_metrics import dice_score, target_registration_error_mm, diameter_mae_mm, response_agreement, segmentation_calibration_note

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
    result["additional_fixture_metrics"] = {
        "dice": dice_score({1, 2, 3}, {2, 3, 4}),
        "tre_mm": target_registration_error_mm([((0,0,0),(3,4,0))]),
        "diameter_mae_mm": diameter_mae_mm([(20,18),(10,14)]),
        "response": response_agreement([("PD","PD"),("PR","SD")]),
        "segmentation_limits": segmentation_calibration_note(),
    }
    result["model_id"] = "synthetic-fixed-fixture-only"
    result["model_executed"] = False
    result["external_dataset_used"] = False
    result["clinical_validation"] = validation_gate({})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as handle:
        json.dump(result, handle, indent=2)


if __name__ == "__main__":
    main()
