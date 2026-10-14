from __future__ import annotations

import argparse
from itertools import chain
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit


CUTOFF_DAY = 60
FEATURES = [
    "studied_credits",
    "previous_attempts",
    "total_clicks_60d",
    "active_days_60d",
    "resources_used_60d",
    "days_inactive_60d",
    "assessments_submitted_60d",
    "average_assessment_score_60d",
    "on_time_submission_rate_60d",
]
KEYS = ["code_module", "code_presentation", "id_student"]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def aggregate_vle(path: Path) -> pd.DataFrame:
    parts: list[pd.DataFrame] = []
    for chunk in pd.read_csv(path, usecols=KEYS + ["id_site", "date", "sum_click"], chunksize=750_000):
        chunk = chunk[(chunk["date"] >= 0) & (chunk["date"] <= CUTOFF_DAY)]
        if chunk.empty:
            continue
        grouped = chunk.groupby(KEYS, as_index=False).agg(
            total_clicks_60d=("sum_click", "sum"),
            active_days_60d=("date", lambda values: tuple(values.unique())),
            resources_used_60d=("id_site", lambda values: tuple(values.unique())),
            last_activity_day=("date", "max"),
        )
        parts.append(grouped)
    if not parts:
        return pd.DataFrame(columns=KEYS + ["total_clicks_60d", "active_days_60d", "resources_used_60d", "last_activity_day"])
    combined = pd.concat(parts, ignore_index=True)
    return combined.groupby(KEYS, as_index=False).agg(
        total_clicks_60d=("total_clicks_60d", "sum"),
        # Uniqueness is global, not additive across CSV chunks. Summing chunk
        # counts inflated behavioral evidence for students crossing boundaries.
        active_days_60d=("active_days_60d", lambda groups: len(set(chain.from_iterable(groups)))),
        resources_used_60d=("resources_used_60d", lambda groups: len(set(chain.from_iterable(groups)))),
        last_activity_day=("last_activity_day", "max"),
    )


def aggregate_assessments(data_dir: Path) -> pd.DataFrame:
    assessment_map = pd.read_csv(data_dir / "assessments.csv")
    submissions = pd.read_csv(data_dir / "studentAssessment.csv")
    joined = submissions.merge(assessment_map, on="id_assessment", how="inner")
    joined = joined[(joined["date_submitted"] >= 0) & (joined["date_submitted"] <= CUTOFF_DAY)]
    joined["on_time"] = ((joined["date"].isna()) | (joined["date_submitted"] <= joined["date"])).astype(float)
    return joined.groupby(KEYS, as_index=False).agg(
        assessments_submitted_60d=("id_assessment", "nunique"),
        average_assessment_score_60d=("score", "mean"),
        on_time_submission_rate_60d=("on_time", "mean"),
    )


def build_dataset(data_dir: Path) -> tuple[pd.DataFrame, dict[str, str | int]]:
    info = pd.read_csv(data_dir / "studentInfo.csv")
    registration = pd.read_csv(data_dir / "studentRegistration.csv")
    frame = info.merge(registration[KEYS + ["date_unregistration"]], on=KEYS, how="left")

    # At day 60, students who already unregistered are known outcomes rather than
    # future risks. Removing them prevents outcome timing from leaking into training.
    frame = frame[frame["date_unregistration"].isna() | (frame["date_unregistration"] > CUTOFF_DAY)].copy()
    frame["target"] = (frame["final_result"] == "Withdrawn").astype(int)
    frame = frame.rename(columns={"num_of_prev_attempts": "previous_attempts"})
    frame = frame.merge(aggregate_vle(data_dir / "studentVle.csv"), on=KEYS, how="left")
    frame = frame.merge(aggregate_assessments(data_dir), on=KEYS, how="left")
    frame["days_inactive_60d"] = CUTOFF_DAY - frame["last_activity_day"].fillna(0).clip(0, CUTOFF_DAY)
    for feature in FEATURES:
        frame[feature] = pd.to_numeric(frame[feature], errors="coerce")
    metadata = {
        "cutoff_day": CUTOFF_DAY,
        "rows": int(len(frame)),
        "positive_rows": int(frame["target"].sum()),
        "unique_students": int(frame["id_student"].nunique()),
    }
    return frame, metadata


def split_groups(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    first = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=42)
    train_val_idx, test_idx = next(first.split(frame, frame["target"], groups=frame["id_student"]))
    train_val = frame.iloc[train_val_idx]
    second = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=43)
    train_rel, val_rel = next(second.split(train_val, train_val["target"], groups=train_val["id_student"]))
    return train_val_idx[train_rel], train_val_idx[val_rel], test_idx


def best_threshold(y_true: np.ndarray, probabilities: np.ndarray) -> float:
    candidates = np.arange(0.15, 0.76, 0.01)
    scores = [f1_score(y_true, probabilities >= threshold) for threshold in candidates]
    return float(candidates[int(np.argmax(scores))])


def metrics(y_true: np.ndarray, probabilities: np.ndarray, threshold: float) -> dict[str, float]:
    predicted = probabilities >= threshold
    return {
        "f1": round(float(f1_score(y_true, predicted)), 4),
        "precision": round(float(precision_score(y_true, predicted, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, predicted, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, probabilities)), 4),
        "pr_auc": round(float(average_precision_score(y_true, probabilities)), 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the leakage-safe OULAD dropout warning model.")
    parser.add_argument("--data-dir", type=Path, default=Path("data/datasets/raw/dropout/oulad/files"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/models/dropout"))
    parser.add_argument("--device", choices=["cuda", "cpu"], default="cuda")
    args = parser.parse_args()

    frame, dataset_metadata = build_dataset(args.data_dir)
    train_idx, val_idx, test_idx = split_groups(frame)
    medians = frame.iloc[train_idx][FEATURES].median().fillna(0).to_dict()

    def matrix(indices: np.ndarray) -> np.ndarray:
        return frame.iloc[indices][FEATURES].fillna(medians).to_numpy(dtype=np.float32)

    x_train, x_val, x_test = matrix(train_idx), matrix(val_idx), matrix(test_idx)
    y_train = frame.iloc[train_idx]["target"].to_numpy()
    y_val = frame.iloc[val_idx]["target"].to_numpy()
    y_test = frame.iloc[test_idx]["target"].to_numpy()
    negatives, positives = np.bincount(y_train, minlength=2)
    classifier = xgb.XGBClassifier(
        n_estimators=900,
        max_depth=6,
        learning_rate=0.035,
        subsample=0.85,
        colsample_bytree=0.85,
        min_child_weight=4,
        reg_lambda=2.0,
        objective="binary:logistic",
        eval_metric="aucpr",
        scale_pos_weight=float(negatives / max(positives, 1)),
        tree_method="hist",
        device=args.device,
        random_state=42,
        n_jobs=8,
        early_stopping_rounds=60,
    )
    classifier.fit(x_train, y_train, eval_set=[(x_val, y_val)], verbose=False)
    val_probability = classifier.predict_proba(x_val)[:, 1]
    threshold = best_threshold(y_val, val_probability)
    test_probability = classifier.predict_proba(x_test)[:, 1]

    args.output_dir.mkdir(parents=True, exist_ok=True)
    classifier.get_booster().save_model(args.output_dir / "model.ubj")
    report = {
        "model_version": "oulad-xgboost-1.1.0",
        "algorithm": "XGBoost binary classifier with TreeSHAP explanations",
        "feature_names": FEATURES,
        "feature_medians": {name: round(float(value), 6) for name, value in medians.items()},
        "decision_threshold": round(threshold, 4),
        "risk_boundaries": {"medium": 0.35, "high": 0.65},
        "dataset": dataset_metadata,
        "split": {
            "method": "grouped by student; 64% train, 16% validation, 20% held-out test",
            "train_rows": int(len(train_idx)),
            "validation_rows": int(len(val_idx)),
            "test_rows": int(len(test_idx)),
        },
        "validation_metrics": metrics(y_val, val_probability, threshold),
        "test_metrics": metrics(y_test, test_probability, threshold),
        "training_device": args.device,
        "behavioral_aggregation": "Globally unique active days and resources across CSV chunks",
        "cutoff_day": CUTOFF_DAY,
        "protected_features_excluded": ["gender", "region", "age_band", "disability", "imd_band"],
        "source_hashes": {name: file_sha256(args.data_dir / name) for name in ("studentInfo.csv", "studentRegistration.csv", "studentAssessment.csv", "studentVle.csv", "assessments.csv")},
    }
    (args.output_dir / "metadata.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
