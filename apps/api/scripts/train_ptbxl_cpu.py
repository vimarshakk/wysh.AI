"""Experimental PTB-XL 12-lead MI classification; not wearable or clinical inference."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
import wfdb
import joblib
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss

def features(signal):
    if signal.shape != (1000, 12) or not np.isfinite(signal).all():
        raise ValueError("Expected finite 10-second 100Hz 12-lead ECG")
    spectrum = np.abs(np.fft.rfft(signal - signal.mean(axis=0), axis=0))**2
    freq = np.fft.rfftfreq(1000, .01)
    bands = [np.log1p(spectrum[(freq >= lo) & (freq < hi)].mean(axis=0))
             for lo, hi in [(0.5, 5), (5, 15), (15, 40)]]
    return np.concatenate([signal.std(axis=0), np.ptp(signal, axis=0),
                           np.abs(np.diff(signal, axis=0)).mean(axis=0), *bands])

def train(root, output):
    raise PermissionError("Real-data training quarantined pending independent dataset approval and integrity gate")


def _historical_benchmark(root, output):
    meta = pd.read_csv(root / "ptbxl_database.csv")
    codes = pd.read_csv(root / "scp_statements.csv", index_col=0)
    mi = set(codes.index[codes.diagnostic_class.eq("MI")])
    diagnostic = set(codes.index[codes.diagnostic.eq(1)])
    rows, labels, folds, patients = [], [], [], []
    digest = hashlib.sha256()
    for row in meta.itertuples():
        statements = ast.literal_eval(row.scp_codes)
        if not diagnostic.intersection(statements):
            continue
        path = (root / row.filename_lr).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError("Invalid record path")
        signal, info = wfdb.rdsamp(str(path))
        if info["fs"] != 100:
            raise ValueError("Unexpected sample rate")
        digest.update(str(row.ecg_id).encode())
        digest.update(signal.astype("<f8").tobytes())
        rows.append(features(signal))
        labels.append(int(bool(mi.intersection(statements))))
        folds.append(row.strat_fold)
        patients.append(row.patient_id)
    x, y, f, g = map(np.asarray, (rows, labels, folds, patients))
    train_idx, val_idx, test_idx = f <= 8, f == 9, f == 10
    groups = [set(g[i]) for i in (train_idx, val_idx, test_idx)]
    if groups[0] & groups[1] or groups[0] & groups[2] or groups[1] & groups[2]:
        raise ValueError("Patient leakage")
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500))
    model.fit(x[train_idx], y[train_idx])
    def evaluate(idx):
        p = model.predict_proba(x[idx])[:, 1]
        return {"n":int(idx.sum()), "positive":int(y[idx].sum()),
                "auroc":roc_auc_score(y[idx],p), "auprc":average_precision_score(y[idx],p),
                "brier":brier_score_loss(y[idx],p)}
    output.mkdir(parents=True, exist_ok=False)
    checkpoint = output / "model.joblib"
    joblib.dump(model, checkpoint)
    report = {"dataset":"PTB-XL", "task":"MI diagnostic statement classification",
              "signal_sha256":digest.hexdigest(),
              "metadata_sha256":hashlib.sha256((root/"ptbxl_database.csv").read_bytes()).hexdigest(),
              "checkpoint_sha256":hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
              "train_n":int(train_idx.sum()), "validation":evaluate(val_idx), "test":evaluate(test_idx),
              "patient_overlap":0,"clinical_use_authorized":False,"wearable_use_authorized":False,
              "status":"EXPERIMENTAL","limitations":[
                  "Historical diagnostic labels, not acute MI diagnosis",
                  "No independent external validation", "12-lead only"
              ]}
    (output/"report.json").write_text(json.dumps(report,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    train(args.data,args.output)
