"""Fresh regression metrics for the deployed tabular and AI-text artifacts.

Public benchmark text is never printed; no live student records are used.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.train_dropout_uci_model import FEATURE_MAP, FEATURES, metric_set
from scripts.train_ai_text_detector import load_m4, metrics
from scripts.model_quality import wilson_interval


def dropout():
    path = ROOT / "data/datasets/raw/dropout/uci_student_dropout/files/data.csv"
    metadata = json.loads((ROOT / "data/models/dropout/metadata.json").read_text())
    assert hashlib.sha256(path.read_bytes()).hexdigest() == metadata["dataset"]["source_sha256"]
    raw = pd.read_csv(path, sep=";")
    raw.columns = raw.columns.str.strip()
    raw = raw[raw.Target.isin(["Dropout", "Graduate"])]
    x = raw.rename(columns={key.strip(): value for key, value in FEATURE_MAP.items()})[FEATURES].astype(np.float32)
    y = (raw.Target == "Dropout").astype(int).to_numpy()
    _, test_x, _, test_y = train_test_split(x, y, stratify=y, random_state=42, test_size=.2)
    test_x = test_x.fillna(metadata["feature_medians"])
    booster = xgb.Booster()
    booster.load_model(ROOT / "data/models/dropout/model.ubj")
    booster.set_param({"device": "cpu"})
    probability = booster.predict(xgb.DMatrix(test_x))
    result = metric_set(test_y, probability, metadata["decision_threshold"])
    prediction = probability >= metadata["decision_threshold"]
    result.update(samples=len(test_y), accuracy=float((prediction == test_y).mean()),
                  accuracy_ci95=wilson_interval(int((prediction == test_y).sum()), len(test_y)),
                  minority_prior=float(test_y.mean()), source_hash_verified=True,
                  target_f1=.75, meets_benchmark_target=result["f1"] >= .75,
                  scope="Historical UCI first-semester regression set, not institutional or day-60 behavioral validation")
    return result


def originality():
    root = ROOT / "data/models/originality"
    artifact = joblib.load(root / "ai_text_detector.joblib")
    metadata = json.loads((root / "ai_text_metadata.json").read_text())
    results = {}
    for index, path in enumerate(sorted((ROOT / "data/datasets/raw/integrity/m4/data").glob("peerread_*.jsonl"))):
        texts, labels = load_m4(path, seed=100)
        probability = artifact["classifier"].predict_proba(artifact["features"].transform(texts))[:, 1]
        result = metrics(np.asarray(labels), probability, metadata["review_threshold"])
        result["samples"] = len(labels)
        result["source_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        results[path.stem] = result
        print("Originality cohort", path.stem, json.dumps(result), flush=True)
    return {"review_threshold": metadata["review_threshold"], "academic_generator_cohorts": results,
            "limitations": ["Human essays repeat across generator cohorts; do not pool these rows as independent samples.",
                            "ChatGPT cohort is historical; other generator cohorts are domain-shift checks.",
                            "Screening only, never authorship proof."]}


def main():
    report = {"generated_at": datetime.now(timezone.utc).isoformat(),
              "dropout": dropout(), "originality": originality()}
    output = ROOT / "data/evaluations/classifier-audit-20261013.json"
    output.write_text(json.dumps(report, indent=2))
    print(json.dumps({"dropout": report["dropout"], "output": str(output)}, indent=2), flush=True)


if __name__ == "__main__":
    main()
