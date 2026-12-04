import importlib.util
from pathlib import Path
import pytest

path = Path(__file__).resolve().parents[1] / "scripts" / "train_supervised_baseline_v2.py"
spec = importlib.util.spec_from_file_location("baseline_v2", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def rows():
    return [{"patient_id": f"synthetic-{i}", "hba1c_percent": 5 + 4 * (i % 2),
             "mean_glucose_mg_dl": 90 + 100 * (i % 2), "age_years": 45,
             "synthetic_review_required": i % 2} for i in range(200)]

def test_supervised_baseline_learns_and_is_reproducible():
    data = rows()
    result = module.train(data, "diabetes")
    assert result == module.train(data, "diabetes")
    assert result["test"]["auroc"] == 1.0
    assert result["test"]["brier"] < result["test"]["constant_baseline_brier"]
    assert result["clinical_use_authorized"] is False
    assert result["label"] not in result["features"]
    assert any(abs(w) > 0 for w in result["weights"])

def test_unlisted_feature_is_ignored():
    data = rows()
    expected = module.train(data, "diabetes")
    for row in data:
        row["leaked_target"] = row["synthetic_review_required"]
    assert module.train(data, "diabetes") == expected

def test_one_class_rejected():
    with pytest.raises(ValueError, match="INSUFFICIENT_SAMPLE"):
        module.train([r for r in rows() if r["synthetic_review_required"] == 1], "diabetes")

def test_non_synthetic_rejected():
    data = rows()
    data[0]["patient_id"] = "real"
    with pytest.raises(ValueError, match="Synthetic-only"):
        module.train(data, "diabetes")


def test_governed_split_rejects_modified_rows():
    data = rows()
    splits = {"train": data[:100], "validation": data[100:150], "test": data[150:]}
    splits["test"] = [dict(row) for row in splits["test"]]
    splits["test"][0]["synthetic_review_required"] ^= 1
    with pytest.raises(ValueError, match="content mismatch"):
        module.train(data, "diabetes", governed_splits=splits)
