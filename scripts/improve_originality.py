"""Refit a conservative detector on multiple M4 generators, never on PeerRead.

The old academic test has been evaluated historically. Selection uses only HC3
validation domains. A candidate is saved separately and cannot auto-promote.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import train_ai_text_detector as training


def deduplicate(texts, labels, excluded=None):
    seen = set(excluded or ())
    result, targets = [], []
    for text, label in zip(texts, labels):
        key = hashlib.sha256(training.clean(text).casefold().encode()).hexdigest()
        if key not in seen:
            result.append(text)
            targets.append(label)
            seen.add(key)
    return result, np.asarray(targets), seen


def main():
    out = ROOT / "data/models/originality/multigenerator-candidate-20261013"
    if (out / "report.json").exists():
        raise SystemExit("Completed experiment must not be retuned against its test results")
    out.mkdir(parents=True, exist_ok=True)
    training.MAX_PER_CLASS_PER_SOURCE = 1500
    data = ROOT / "data/datasets/raw/integrity"
    text, labels = [], []
    sources = []
    # Predeclared training domains, disjoint from all PeerRead generator tests.
    for kind, path in [("hc3", data / "hc3_dataset/reddit_eli5.jsonl"), ("hc3", data / "hc3_dataset/open_qa.jsonl")]:
        tx, ty = training.load_hc3(path, seed=101)
        text.extend(tx); labels.extend(ty); sources.append(path.name)
    for path in sorted((data / "m4/data").glob("*.jsonl")):
        if not path.stem.startswith(("arxiv_", "wikihow_", "wikipedia_")):
            continue
        with path.open(encoding="utf8") as handle:
            first = json.loads(next(line for line in handle if line.strip()))
        if not {"human_text", "machine_text"} <= first.keys():
            continue  # Alternate-language/raw schemas are not this English training contract.
        tx, ty = training.load_m4(path, seed=101)
        text.extend(tx); labels.extend(ty); sources.append(path.name)
    val_text, val_y = [], []
    for name in ("wiki_csai", "finance", "medicine"):
        tx, ty = training.load_hc3(data / f"hc3_dataset/{name}.jsonl", seed=102)
        val_text.extend(tx); val_y.extend(ty)
    # Validation hashes get precedence. Remove duplicates from training rather
    # than leaking the validation text into fit, even if sources overlap.
    val_text, val_y, val_keys = deduplicate(val_text, val_y)
    text, labels, train_keys = deduplicate(text, labels, val_keys)
    features = FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1,2), min_df=3, max_df=.985, max_features=55000, sublinear_tf=True, strip_accents="unicode", dtype=np.float32)),
        ("char", TfidfVectorizer(analyzer="char", ngram_range=(3,5), min_df=3, max_df=.995, max_features=55000, sublinear_tf=True, dtype=np.float32)),
    ])
    started = time.perf_counter()
    print(f"Training rows {len(text)}, validation rows {len(val_text)}, sources {len(sources)}", flush=True)
    train_x = features.fit_transform(text)
    val_x = features.transform(val_text)
    best, trials = None, []
    for regularization in (.25, 1., 2.):
        classifier = LogisticRegression(C=regularization, class_weight="balanced", max_iter=500, solver="liblinear", random_state=42)
        classifier.fit(train_x, labels)
        probability = classifier.predict_proba(val_x)[:,1]
        threshold = training.select_high_precision_threshold(val_y, probability)
        metrics = training.metrics(val_y, probability, threshold)
        trial = {"C": regularization, "threshold": threshold, "validation": metrics}
        trials.append(trial)
        print(json.dumps(trial), flush=True)
        score = metrics["f1"] if metrics["precision"] >= .90 else -1
        if best is None or score > best[0]:
            best = (score, classifier, trial)
    (out / "selection.json").write_text(json.dumps({"selected": best[2], "trials": trials}, indent=2))
    artifact = {"features": features, "classifier": best[1]}
    joblib.dump(artifact, out / "ai_text_detector.joblib", compress=3)
    old = joblib.load(ROOT / "data/models/originality/ai_text_detector.joblib")
    original_meta = json.loads((ROOT / "data/models/originality/ai_text_metadata.json").read_text())
    cohorts = {}
    for path in sorted((data / "m4/data").glob("peerread_*.jsonl")):
        tx, ty = training.load_m4(path, seed=100)
        tx, ty, _ = deduplicate(tx, ty, train_keys)
        if not len(ty):
            raise ValueError("Empty academic cohort")
        old_metrics = training.metrics(ty, old["classifier"].predict_proba(old["features"].transform(tx))[:,1], original_meta["review_threshold"])
        new_metrics = training.metrics(ty, artifact["classifier"].predict_proba(features.transform(tx))[:,1], best[2]["threshold"])
        cohorts[path.stem] = {"samples": len(tx), "baseline": old_metrics, "candidate": new_metrics}
        print("Academic cohort", path.stem, json.dumps(cohorts[path.stem]), flush=True)
    old_validation = training.metrics(val_y, old["classifier"].predict_proba(old["features"].transform(val_text))[:,1], original_meta["review_threshold"])
    chat = cohorts["peerread_chatgpt"]["candidate"]
    meta = {**original_meta, "model_version": "hc3-m4-multigenerator-1.1.0",
            "review_threshold": best[2]["threshold"], "training_rows": len(text), "validation_rows": len(val_y),
            "validation_metrics": best[2]["validation"], "held_out_academic_metrics": chat,
            "generated_at": datetime.now(timezone.utc).isoformat(), "promoted": False,
            "training_sources": sources, "academic_generator_cohorts": cohorts,
            "source_split": {"train": sources, "validation": ["hc3:wiki_csai", "hc3:finance", "hc3:medicine"], "test": list(cohorts)},
            "split_policy": "Select C and threshold on validation only; deduplicate normalized hashes across split boundaries",
            "algorithm": "Multi-generator word and character TF-IDF with L2 logistic regression"}
    # Metadata hashes/calibration from the former model must not be attributed
    # to this newly fitted model.
    meta.pop("validation_calibration", None)
    meta.pop("source_hashes", None)
    meta["test_rows"] = cohorts["peerread_chatgpt"]["samples"]
    meta["source_hashes"] = {str(path.relative_to(data)): hashlib.sha256(path.read_bytes()).hexdigest()
                             for path in sorted((data / "m4/data").glob("*.jsonl")) if path.name in sources or path.stem.startswith("peerread_")}
    (out / "ai_text_metadata.json").write_text(json.dumps(meta, indent=2))
    report = {"baseline_validation": old_validation, "candidate_validation": best[2]["validation"],
              "cohorts": cohorts, "seconds": time.perf_counter()-started, "promoted": False,
              "training_rows": len(text), "validation_rows": len(val_text), "selection": best[2]}
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print("Originality experiment complete", flush=True)


if __name__ == "__main__":
    main()
