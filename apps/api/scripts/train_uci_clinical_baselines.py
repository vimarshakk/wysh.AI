"""Small cross-sectional research benchmarks; no clinical inference authorization."""
import argparse
import hashlib
import json
from pathlib import Path
import pandas as pd
import joblib
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss

TASKS = {
    "renal": (336, "class", ["age", "bp", "bgr", "hemo"], "10.24432/C5G020"),
    "cardiac": (45, "num", ["age", "trestbps", "chol", "thalach"], "10.24432/C52P4X"),
}

def train(task, path, output):
    raise PermissionError("Real-data training quarantined pending independent dataset approval and integrity gate")


def _historical_benchmark(task, path, output):
    dataset, label, features, doi = TASKS[task]
    raw = path.read_bytes()
    frame = pd.read_csv(path)
    if task == "renal":
        labels = frame[label].astype(str).str.strip()
        if not set(labels) <= {"ckd", "notckd"}:
            raise ValueError("Unexpected renal labels")
        y = labels.eq("ckd").astype(int)
    else:
        labels = pd.to_numeric(frame[label], errors="raise")
        if not labels.isin(range(5)).all():
            raise ValueError("Unexpected cardiac labels")
        y = labels.gt(0).astype(int)
    x = frame[features].apply(pd.to_numeric, errors="coerce")
    groups = pd.util.hash_pandas_object(x, index=False)
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    folds = list(splitter.split(x, y, groups))
    fit, test = folds[0]
    assert not set(groups.iloc[fit]) & set(groups.iloc[test])
    model = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                          LogisticRegression(max_iter=500))
    model.fit(x.iloc[fit], y.iloc[fit])
    p = model.predict_proba(x.iloc[test])[:, 1]
    actual = y.iloc[test]
    output.mkdir(parents=True, exist_ok=False)
    checkpoint = output / "model.joblib"
    joblib.dump(model, checkpoint)
    report = {
        "dataset": dataset, "doi": doi, "license": "CC-BY-4.0",
        "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "checkpoint_sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
        "features": features, "train_n": len(fit), "test_n": len(test),
        "test_positive": int(actual.sum()), "auroc": roc_auc_score(actual, p),
        "auprc": average_precision_score(actual, p), "brier": brier_score_loss(actual, p),
        "constant_brier": brier_score_loss(actual, [float(y.iloc[fit].mean())]*len(test)),
        "identical_feature_group_overlap": 0, "patient_identity_verified": False,
        "clinical_use_authorized": False, "status": "EXPERIMENTAL",
        "limitations": ["Small historical cross-sectional cohort", "No verified patient IDs",
                        "No external validation", "Not future disease risk or diagnosis"]
    }
    (output / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=TASKS)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    train(args.task, args.data, args.output)
