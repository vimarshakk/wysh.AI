"""Research-only supervised logistic baseline; never authorizes clinical inference."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path

FEATURES = {
    "diabetes": ("hba1c_percent", "mean_glucose_mg_dl", "age_years"),
    "hypertension": ("mean_systolic_mmhg", "mean_diastolic_mmhg", "age_years"),
    "ckd": ("egfr_ml_min_1_73m2", "uacr_mg_g", "age_years"),
}
LABELS = {"diabetes": "synthetic_review_required", "hypertension": "synthetic_30d_review_event", "ckd": "synthetic_30d_review_event"}

def sigmoid(z):
    return 1 / (1 + math.exp(-max(-60, min(60, z))))

def train(rows, indication, seed=20261101, *, governed_splits=None):
    features, label = FEATURES[indication], LABELS[indication]
    splits = [[], [], []]
    for row in rows:
        pid = row["patient_id"]
        if not isinstance(pid, str) or not pid.startswith("synthetic-"):
            raise ValueError("Synthetic-only research boundary")
        y = row[label]
        if y not in (0, 1):
            raise ValueError("Invalid binary label")
        x = [float(row[k]) for k in features]
        if not all(math.isfinite(v) for v in x):
            raise ValueError("Nonfinite feature")
        bucket = int(hashlib.sha256(f"{seed}:{pid}".encode()).hexdigest(), 16) % 100
        splits[0 if bucket < 60 else 1 if bucket < 80 else 2].append((x, int(y)))
    if governed_splits is not None:
        if set(governed_splits) != {'train', 'validation', 'test'}:
            raise ValueError('Invalid governed split names')
        groups = [r['patient_id'] for part in governed_splits.values() for r in part]
        if len(groups) != len(set(groups)) or sorted(groups) != sorted(r['patient_id'] for r in rows):
            raise ValueError('Governed split membership mismatch')
        original = {r['patient_id']: r for r in rows}
        for part in governed_splits.values():
            for row in part:
                if row != original[row['patient_id']]:
                    raise ValueError('Governed split content mismatch')
        splits = [
            [([float(r[k]) for k in features], int(r[label])) for r in governed_splits[name]]
            for name in ('train', 'validation', 'test')
        ]
    fit, val, test = splits
    if any(len({y for _, y in part}) != 2 for part in splits):
        raise ValueError("INSUFFICIENT_SAMPLE: every split requires both classes")
    means = [sum(x[i] for x, _ in fit) / len(fit) for i in range(len(features))]
    scales = [math.sqrt(sum((x[i] - means[i]) ** 2 for x, _ in fit) / len(fit)) or 1 for i in range(len(features))]
    def transform(x):
        return [1.0] + [(v-m)/s for v,m,s in zip(x,means,scales)]
    w = [0.0] * (len(features) + 1)
    for _ in range(500):
        grad = [0.0] * len(w)
        for x, y in fit:
            z = transform(x)
            err = sigmoid(sum(a*b for a,b in zip(w,z)))-y
            for i in range(len(w)):
                grad[i] += err*z[i]
        w = [a - 0.05 * (g / len(fit) + (0.01 * a if i else 0)) for i, (a, g) in enumerate(zip(w, grad))]
    def evaluate(part):
        from app.research_evaluation import reliability_report, research_abstention, bootstrap_ci, subgroup_evaluation, auroc
        pairs = [(sigmoid(sum(a*b for a,b in zip(w,transform(x)))),y) for x,y in part]
        pos = [p for p,y in pairs if y]
        neg = [p for p,y in pairs if not y]
        ranked = auroc([y for _, y in pairs], [p for p, _ in pairs])
        prevalence = sum(y for _, y in fit) / len(fit)
        return {"reliability": reliability_report([y for _, y in pairs], [p for p, _ in pairs]),
                "abstention": research_abstention([(x, p, y) for (x, y), (p, _) in zip(part, pairs)], means, scales),
                "auroc_ci": bootstrap_ci([y for _, y in pairs], [p for p, _ in pairs]),
                "age_subgroups": subgroup_evaluation([{"age_band": "under_65" if x[2] < 65 else "65_plus"} for x, _ in part], [y for _, y in pairs], [p for p, _ in pairs], "age_band", minimum_n=30),
                "n":len(pairs), "accuracy":sum((p >= 0.5) == bool(y) for p,y in pairs)/len(pairs),
                "brier":sum((p-y)**2 for p,y in pairs)/len(pairs),
                "auroc":ranked.value if ranked.status == "PASS" else sum((a > b)+0.5*(a == b) for a in pos for b in neg)/(len(pos)*len(neg)),
                "prevalence":len(pos)/len(pairs),
                "constant_baseline_brier":sum((prevalence-y)**2 for _,y in pairs)/len(pairs)}
    from app.research_evaluation import fit_research_calibrator, apply_research_calibrator, reliability_report
    validation_predictions = [sigmoid(sum(a*b for a,b in zip(w,transform(x)))) for x, _ in val]
    fitted = fit_research_calibrator([y for _, y in val], validation_predictions)
    calibration_evidence = {"fit_partition": "validation", "evaluation_partition": "test", "fit": fitted}
    if fitted["status"] == "RESEARCH_FITTED":
        test_predictions = [sigmoid(sum(a*b for a,b in zip(w,transform(x)))) for x, _ in test]
        calibrated = apply_research_calibrator(test_predictions, fitted)
        labels = [y for _, y in test]
        calibration_evidence.update(raw_brier=sum((p-y)**2 for p,y in zip(test_predictions,labels))/len(labels),
                                    calibrated_brier=sum((p-y)**2 for p,y in zip(calibrated,labels))/len(labels),
                                    calibrated_reliability=reliability_report(labels, calibrated))
    return {"calibration_evidence": calibration_evidence, "schema_version":"supervised-baseline-v2", "indication":indication, "seed":seed,
            "features":features, "label":label, "weights":w, "means":means, "scales":scales,
            "train_count":len(fit), "validation":evaluate(val), "test":evaluate(test),
            "synthetic_only":True, "clinical_use_authorized":False, "status":"EXPERIMENTAL"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("indication", choices=FEATURES)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.ml_governance import load_governed_dataset, deterministic_group_split, canonical_hash
    dataset = load_governed_dataset(f"wysh.synthetic.{args.indication}.review.v1")
    if set(dataset.feature_names) != set(FEATURES[args.indication]) or dataset.label_name != LABELS[args.indication]:
        raise ValueError("Registered schema does not match indication")
    result = train(dataset.rows, args.indication, governed_splits=deterministic_group_split(dataset))
    result.update(dataset_id=dataset.dataset_id, dataset_version=dataset.version,
                  dataset_sha256=dataset.asset_sha256, registry_sha256=dataset.registry_hash,
                  split_policy=dataset.split_policy, evidence_status="INSUFFICIENT_SAMPLE",
                  calibration_status="NOT_CALIBRATED")
    result["provenance_hash"] = canonical_hash(result)
    with args.output.open("x") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    main()
