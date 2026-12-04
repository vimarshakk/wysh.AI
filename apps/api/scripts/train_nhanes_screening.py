"""Offline research training; not a clinical diagnostic model."""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, brier_score_loss
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import joblib

FEATURES = ["RIDAGEYR", "RIAGENDR", "BMXBMI", "BMXWAIST"]
FILES = {"DEMO_J": ["SEQN", "RIDAGEYR", "RIAGENDR"],
         "BMX_J": ["SEQN", "BMXBMI", "BMXWAIST"],
         "GHB_J": ["SEQN", "LBXGH"]}


def train(data_dir, output, approval):
    raise PermissionError("Real-data training quarantined pending independent dataset approval and integrity gate")


def _historical_benchmark(data_dir, output, approval):
    if approval.get("dataset_id") != "nhanes-2017-2018" or approval.get("training_rights_reviewed") is not True:
        raise ValueError("Dataset rights review required")
    tables, hashes = [], {}
    for name, columns in FILES.items():
        path = data_dir / (name + ".XPT")
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        if approval.get("sha256", {}).get(name) != hashes[name]:
            raise ValueError("Dataset digest not approved")
        tables.append(pd.read_sas(path, format="xport")[columns])
    frame = tables[0]
    for table in tables[1:]:
        frame = frame.merge(table, on="SEQN", validate="one_to_one")
    frame = frame.loc[(frame.RIDAGEYR >= 20) & frame.LBXGH.notna()].copy()
    y = (frame.LBXGH >= 6.5).astype(int)
    x = frame[FEATURES]
    fit, hold = train_test_split(range(len(frame)), test_size=.4, random_state=42, stratify=y)
    val, test = train_test_split(hold, test_size=.5, random_state=42, stratify=y.iloc[hold])
    model = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=1000))
    model.fit(x.iloc[fit], y.iloc[fit])
    def evaluate(indices):
        actual = y.iloc[indices]
        prob = model.predict_proba(x.iloc[indices])[:, 1]
        return {"n": len(indices), "positive": int(actual.sum()),
                "auroc": roc_auc_score(actual, prob),
                "brier": brier_score_loss(actual, prob),
                "constant_brier": brier_score_loss(actual, [float(y.iloc[fit].mean())] * len(indices))}
    output.mkdir(parents=True, exist_ok=False)
    checkpoint = output / "model.joblib"
    joblib.dump(model, checkpoint)
    report = {"dataset": "nhanes-2017-2018", "sha256": hashes,
              "checkpoint_sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
              "features": FEATURES, "target": "measured HbA1c >= 6.5 percent",
              "train_n": len(fit), "validation": evaluate(val), "test": evaluate(test),
              "clinical_use_authorized": False, "status": "EXPERIMENTAL",
              "limitations": ["Cross-sectional US cohort", "Unweighted sample evaluation",
                              "Not confirmed diabetes diagnosis", "No external or Indian validation"]}
    (output / "report.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--approval", type=Path, required=True)
    args = parser.parse_args()
    train(args.data, args.output, json.loads(args.approval.read_text()))
