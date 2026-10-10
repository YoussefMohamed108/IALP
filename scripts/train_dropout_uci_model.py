from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split


FEATURE_MAP = {
    "Application mode": "application_mode",
    "Application order": "application_order",
    "Course": "course_code",
    "Daytime/evening attendance\t": "daytime_attendance",
    "Previous qualification": "previous_qualification",
    "Previous qualification (grade)": "previous_qualification_grade",
    "Admission grade": "admission_grade",
    "Debtor": "debtor",
    "Tuition fees up to date": "tuition_fees_up_to_date",
    "Scholarship holder": "scholarship_holder",
    "Curricular units 1st sem (credited)": "units_credited",
    "Curricular units 1st sem (enrolled)": "units_enrolled",
    "Curricular units 1st sem (evaluations)": "units_evaluated",
    "Curricular units 1st sem (approved)": "units_approved",
    "Curricular units 1st sem (grade)": "average_grade",
    "Curricular units 1st sem (without evaluations)": "units_without_evaluations",
}
FEATURES = list(FEATURE_MAP.values())


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def metric_set(y_true: np.ndarray, probability: np.ndarray, threshold: float) -> dict[str, float]:
    predicted = probability >= threshold
    return {
        "f1": round(float(f1_score(y_true, predicted)), 4),
        "precision": round(float(precision_score(y_true, predicted, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, predicted, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, probability)), 4),
        "pr_auc": round(float(average_precision_score(y_true, probability)), 4),
    }


def choose_threshold(y_true: np.ndarray, probability: np.ndarray) -> float:
    candidates = np.arange(0.15, 0.81, 0.01)
    scores = [f1_score(y_true, probability >= threshold) for threshold in candidates]
    return float(candidates[int(np.argmax(scores))])


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the first-semester UCI dropout early-warning model.")
    parser.add_argument("--data", type=Path, default=Path("data/datasets/raw/dropout/uci_student_dropout/files/data.csv"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/models/dropout"))
    parser.add_argument("--device", choices=["cuda", "cpu"], default="cuda")
    args = parser.parse_args()

    raw = pd.read_csv(args.data, sep=";")
    raw.columns = [column.strip() for column in raw.columns]
    normalized_map = {source.strip(): target for source, target in FEATURE_MAP.items()}
    # Enrolled is an unresolved outcome, not a negative label. Keeping only known
    # Dropout/Graduate outcomes avoids contaminating supervision.
    raw = raw[raw["Target"].isin(["Dropout", "Graduate"])].copy()
    frame = raw[list(normalized_map) + ["Target"]].rename(columns=normalized_map)
    frame["target"] = (frame.pop("Target") == "Dropout").astype(int)
    x = frame[FEATURES].astype(np.float32)
    y = frame["target"].to_numpy()

    x_train_val, x_test, y_train_val, y_test = train_test_split(x, y, test_size=0.20, stratify=y, random_state=42)
    x_train, x_val, y_train, y_val = train_test_split(x_train_val, y_train_val, test_size=0.20, stratify=y_train_val, random_state=43)
    medians = x_train.median().fillna(0)
    x_train, x_val, x_test = x_train.fillna(medians), x_val.fillna(medians), x_test.fillna(medians)
    negatives, positives = np.bincount(y_train, minlength=2)
    classifier = xgb.XGBClassifier(
        n_estimators=1000,
        max_depth=5,
        learning_rate=0.025,
        min_child_weight=3,
        subsample=0.9,
        colsample_bytree=0.9,
        reg_alpha=0.15,
        reg_lambda=2.0,
        objective="binary:logistic",
        eval_metric="aucpr",
        scale_pos_weight=float(negatives / max(positives, 1)),
        tree_method="hist",
        device=args.device,
        random_state=42,
        n_jobs=8,
        early_stopping_rounds=75,
    )
    classifier.fit(x_train, y_train, eval_set=[(x_val, y_val)], verbose=False)
    validation_probability = classifier.predict_proba(x_val)[:, 1]
    threshold = choose_threshold(y_val, validation_probability)
    test_probability = classifier.predict_proba(x_test)[:, 1]

    args.output_dir.mkdir(parents=True, exist_ok=True)
    classifier.get_booster().save_model(args.output_dir / "model.ubj")
    report = {
        "model_version": "uci-first-semester-xgboost-1.0.0",
        "algorithm": "XGBoost binary classifier with native TreeSHAP explanations",
        "feature_names": FEATURES,
        "feature_medians": {name: round(float(value), 6) for name, value in medians.items()},
        "decision_threshold": round(threshold, 4),
        "risk_boundaries": {"medium": 0.35, "high": 0.65},
        "dataset": {"rows": int(len(frame)), "dropout_rows": int(y.sum()), "source_sha256": sha256(args.data)},
        "split": {"method": "stratified 64% train, 16% validation, 20% held-out test", "train_rows": len(x_train), "validation_rows": len(x_val), "test_rows": len(x_test)},
        "validation_metrics": metric_set(y_val, validation_probability, threshold),
        "test_metrics": metric_set(y_test, test_probability, threshold),
        "training_device": args.device,
        "prediction_horizon": "after first-semester results, before final programme outcome",
        "protected_features_excluded": ["gender", "age", "nationality", "marital_status", "parents_education", "parents_occupation", "disability"],
        "human_review_required": True,
    }
    (args.output_dir / "metadata.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
