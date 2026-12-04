"""Experimental discharge-time readmission benchmark, not clinical inference.
Clore et al. (2014), UCI dataset 296, DOI 10.24432/C5230J, CC BY 4.0.
"""
import argparse
import hashlib
import json
from pathlib import Path
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss
import joblib
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.calibration import CalibratedClassifierCV

NUM = ["time_in_hospital", "num_lab_procedures", "num_procedures", "num_medications",
       "number_outpatient", "number_emergency", "number_inpatient", "number_diagnoses"]
CAT = ["age", "A1Cresult", "max_glu_serum"]
FEATURES = NUM + CAT

def train(path, output):
    raise PermissionError("Real-data training quarantined pending independent dataset approval and integrity gate")


def _historical_benchmark(path, output):
    raw = path.read_bytes()
    df = pd.read_csv(path, na_values=["?"], low_memory=False)
    if df.encounter_id.duplicated().any() or df.patient_nbr.isna().any():
        raise ValueError("Invalid encounter or patient identity")
    if not set(df.readmitted.unique()) <= {"<30", ">30", "NO"}:
        raise ValueError("Invalid outcome")
    df = df.loc[~df.discharge_disposition_id.isin([11, 13, 14, 19, 20, 21])].reset_index(drop=True)
    x = df[FEATURES]
    y = df.readmitted.eq("<30").astype(int)
    groups = df.patient_nbr
    fit, hold = next(GroupShuffleSplit(n_splits=1, test_size=.4, random_state=42).split(x, y, groups))
    v, t = next(GroupShuffleSplit(n_splits=1, test_size=.5, random_state=43).split(x.iloc[hold], y.iloc[hold], groups.iloc[hold]))
    val, test = hold[v], hold[t]
    sets = [set(groups.iloc[i]) for i in (fit, val, test)]
    assert not (sets[0] & sets[1] or sets[0] & sets[2] or sets[1] & sets[2])
    prep = ColumnTransformer([
        ("numeric", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), NUM),
        ("categorical", make_pipeline(SimpleImputer(strategy="most_frequent"), OneHotEncoder(handle_unknown="ignore", sparse_output=False)), CAT)])
    model = make_pipeline(prep, LogisticRegression(max_iter=500))
    model.fit(x.iloc[fit], y.iloc[fit])
    from sklearn.base import clone
    boosted = make_pipeline(clone(prep), HistGradientBoostingClassifier(max_iter=150, max_leaf_nodes=15, random_state=42))
    boosted.fit(x.iloc[fit], y.iloc[fit])
    candidates = {"logistic": model, "boosted": boosted}
    validation_scores = {k: float(roc_auc_score(y.iloc[val], m.predict_proba(x.iloc[val])[:, 1])) for k, m in candidates.items()}
    selected = max(validation_scores, key=validation_scores.get)
    model = CalibratedClassifierCV(candidates[selected], method="sigmoid", cv="prefit")
    model.fit(x.iloc[val], y.iloc[val])
    def evaluate(idx):
        p = model.predict_proba(x.iloc[idx])[:, 1]
        a = y.iloc[idx]
        return {"n": len(idx), "positive": int(a.sum()), "auroc": roc_auc_score(a,p),
                "auprc": average_precision_score(a,p), "brier": brier_score_loss(a,p),
                "constant_brier": brier_score_loss(a,[float(y.iloc[fit].mean())]*len(idx))}
    output.mkdir(parents=True, exist_ok=False)
    checkpoint = output / "model.joblib"
    joblib.dump(model, checkpoint)
    report = {"dataset":"UCI-296", "doi":"10.24432/C5230J", "license":"CC-BY-4.0",
              "dataset_sha256":hashlib.sha256(raw).hexdigest(),
              "checkpoint_sha256":hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
              "selected_model":selected, "uncalibrated_validation_auroc":validation_scores,
              "calibration":"sigmoid on validation partition", "validation_metrics_in_sample_for_calibration":True,
              "features":FEATURES, "patient_overlap":0, "train_n":len(fit),
              "validation":evaluate(val), "test":evaluate(test),
              "clinical_use_authorized":False, "status":"EXPERIMENTAL",
              "limitations":["Historical US encounters", "Not diabetes diagnosis", "No temporal or external validation", "Readmission capture incomplete outside source network"]}
    (output / "report.json").write_text(json.dumps(report,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    train(args.data, args.output)
