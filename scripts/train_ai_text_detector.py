from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

import joblib
import numpy as np
from sklearn.calibration import calibration_curve
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.pipeline import FeatureUnion


MIN_CHARS = 180
MAX_PER_CLASS_PER_SOURCE = 5_000


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def clean(value: object) -> str:
    return " ".join(str(value or "").split())[:20_000]


def balanced_sample(human: list[str], machine: list[str], *, seed: int) -> tuple[list[str], list[int]]:
    rng = random.Random(seed)
    human = [clean(text) for text in human if len(clean(text)) >= MIN_CHARS]
    machine = [clean(text) for text in machine if len(clean(text)) >= MIN_CHARS]
    count = min(len(human), len(machine), MAX_PER_CLASS_PER_SOURCE)
    rng.shuffle(human)
    rng.shuffle(machine)
    texts = human[:count] + machine[:count]
    labels = [0] * count + [1] * count
    order = list(range(len(texts)))
    rng.shuffle(order)
    return [texts[index] for index in order], [labels[index] for index in order]


def load_hc3(path: Path, *, seed: int) -> tuple[list[str], list[int]]:
    human: list[str] = []
    machine: list[str] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            human.extend(row.get("human_answers") or [])
            machine.extend(row.get("chatgpt_answers") or [])
    return balanced_sample(human, machine, seed=seed)


def load_m4(path: Path, *, seed: int) -> tuple[list[str], list[int]]:
    human: list[str] = []
    machine: list[str] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if "human_text" not in row and path.stem == "peerread_bloomz":
                # The original M4 BLOOM release uses its review-specific schema,
                # unlike the standardized generator files. Never silently drop
                # this difficult cohort during accuracy evaluation.
                human_value = row.get("human_reviews") or []
                machine_value = row.get("bloom_reviews") or []
            else:
                human_value = row.get("human_text") or []
                machine_value = row.get("machine_text") or []
            human.extend(human_value if isinstance(human_value, list) else [human_value])
            machine.extend(machine_value if isinstance(machine_value, list) else [machine_value])
    return balanced_sample(human, machine, seed=seed)


def load_sources(root: Path, specifications: list[tuple[str, str]]) -> tuple[list[str], np.ndarray, dict[str, int], dict[str, str]]:
    texts: list[str] = []
    labels: list[int] = []
    counts: dict[str, int] = {}
    hashes: dict[str, str] = {}
    for index, (kind, relative) in enumerate(specifications):
        path = root / relative
        source_texts, source_labels = (load_hc3(path, seed=100 + index) if kind == "hc3" else load_m4(path, seed=100 + index))
        name = f"{kind}:{path.stem}"
        texts.extend(source_texts)
        labels.extend(source_labels)
        counts[name] = len(source_texts)
        hashes[relative] = sha256(path)
    return texts, np.asarray(labels, dtype=np.int8), counts, hashes


def select_high_precision_threshold(labels: np.ndarray, probability: np.ndarray) -> float:
    candidates = np.arange(0.50, 0.96, 0.01)
    eligible: list[tuple[float, float]] = []
    all_candidates: list[tuple[float, float, float]] = []
    for threshold in candidates:
        predicted = probability >= threshold
        precision = precision_score(labels, predicted, zero_division=0)
        recall = recall_score(labels, predicted, zero_division=0)
        all_candidates.append((precision, recall, float(threshold)))
        if precision >= 0.90:
            eligible.append((recall, float(threshold)))
    return max(eligible)[1] if eligible else max(all_candidates)[2]


def metrics(labels: np.ndarray, probability: np.ndarray, threshold: float) -> dict[str, float]:
    predicted = probability >= threshold
    return {
        "accuracy": round(float(accuracy_score(labels, predicted)), 4),
        "f1": round(float(f1_score(labels, predicted)), 4),
        "precision": round(float(precision_score(labels, predicted, zero_division=0)), 4),
        "recall": round(float(recall_score(labels, predicted, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(labels, probability)), 4),
        "brier": round(float(brier_score_loss(labels, probability)), 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the conservative IALP AI-text review classifier.")
    parser.add_argument("--data-root", type=Path, default=Path("data/datasets/raw/integrity"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/models/originality"))
    args = parser.parse_args()

    train_sources = [
        ("hc3", "hc3_dataset/reddit_eli5.jsonl"),
        ("hc3", "hc3_dataset/open_qa.jsonl"),
        ("m4", "m4/data/arxiv_chatGPT.jsonl"),
        ("m4", "m4/data/wikihow_chatGPT.jsonl"),
        ("m4", "m4/data/wikipedia_chatgpt.jsonl"),
    ]
    validation_sources = [("hc3", "hc3_dataset/wiki_csai.jsonl")]
    # PeerRead is kept entirely unseen as the academic-domain test set.
    test_sources = [("m4", "m4/data/peerread_chatGPT.jsonl")]
    train_text, train_y, train_counts, train_hashes = load_sources(args.data_root, train_sources)
    validation_text, validation_y, validation_counts, validation_hashes = load_sources(args.data_root, validation_sources)
    test_text, test_y, test_counts, test_hashes = load_sources(args.data_root, test_sources)

    features = FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1, 2), min_df=3, max_df=0.985, max_features=55_000, sublinear_tf=True, strip_accents="unicode")),
        ("char", TfidfVectorizer(analyzer="char", ngram_range=(3, 5), min_df=3, max_df=0.995, max_features=55_000, sublinear_tf=True)),
    ])
    train_x = features.fit_transform(train_text)
    validation_x = features.transform(validation_text)
    test_x = features.transform(test_text)
    classifier = LogisticRegression(C=2.0, class_weight="balanced", max_iter=500, solver="liblinear", random_state=42)
    classifier.fit(train_x, train_y)
    validation_probability = classifier.predict_proba(validation_x)[:, 1]
    threshold = select_high_precision_threshold(validation_y, validation_probability)
    test_probability = classifier.predict_proba(test_x)[:, 1]

    args.output_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({"features": features, "classifier": classifier}, args.output_dir / "ai_text_detector.joblib", compress=3)
    calibration_true, calibration_predicted = calibration_curve(validation_y, validation_probability, n_bins=8, strategy="quantile")
    report = {
        "model_version": "hc3-m4-stylometry-1.0.0",
        "algorithm": "word and character TF-IDF with L2 logistic regression",
        "review_threshold": round(threshold, 4),
        "inconclusive_boundary": 0.35,
        "minimum_characters": MIN_CHARS,
        "training_rows": len(train_text),
        "validation_rows": len(validation_text),
        "test_rows": len(test_text),
        "source_split": {"train": train_counts, "validation": validation_counts, "held_out_test": test_counts},
        "validation_metrics": metrics(validation_y, validation_probability, threshold),
        "held_out_academic_metrics": metrics(test_y, test_probability, threshold),
        "validation_calibration": {"observed": [round(float(value), 4) for value in calibration_true], "predicted": [round(float(value), 4) for value in calibration_predicted]},
        "source_hashes": {**train_hashes, **validation_hashes, **test_hashes},
        "limitations": [
            "Training generators predate many current language models.",
            "A score is not proof of AI authorship and must never be the sole basis for misconduct action.",
            "Short, edited, translated, or domain-shifted text can be misclassified.",
        ],
        "human_review_required": True,
    }
    (args.output_dir / "ai_text_metadata.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
