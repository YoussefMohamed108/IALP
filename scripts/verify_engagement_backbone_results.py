"""Read-only study audit; writes only a separate verification receipt.

No training, inference, model promotion, downloads, or test-based selection.
Run with: python -m scripts.verify_engagement_backbone_results
"""
from datetime import datetime, timezone
import json

import numpy as np

from scripts.engagement_backbone_data import ROOT, cache_directory, inventory, save_json, sha256
from scripts.train_engagement_backbones import (
    ACTIVE, DEFAULT_OUTPUT, PRETRAINED, aggregate, better, selection_key, stable_family,
)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def same_metrics(actual, expected):
    for key, value in actual.items():
        require(np.allclose(value, expected[key], rtol=0, atol=1e-10), f"Metric mismatch: {key}")


def verify_predictions(path, rows, expected):
    with np.load(path, allow_pickle=False) as saved:
        labels, logits, ids = saved["labels"], saved["logits"], saved["clip_ids"]
    require(ids.tolist() == [r[0] for r in rows], f"Clip order mismatch: {path}")
    require(labels.tolist() == [r[2][1] for r in rows], f"Label mismatch: {path}")
    require(logits.shape == (len(rows), 4) and np.isfinite(logits).all(), "Invalid logits")
    # Independent confusion-count calculation, not the training metric helper.
    matrix = np.zeros((4, 4), dtype=np.int64)
    np.add.at(matrix, (labels, logits.argmax(1)), 1)
    recall = matrix.diagonal() / np.maximum(matrix.sum(1), 1)
    f1 = 2 * matrix.diagonal() / np.maximum(matrix.sum(1) + matrix.sum(0), 1)
    actual = {
        "accuracy": matrix.trace() / len(rows), "macro_f1": f1.mean(),
        "balanced_accuracy": recall.mean(), "per_class_recall": recall,
        "confusion_matrix": matrix, "samples": len(rows),
        "majority_accuracy": matrix.sum(1).max() / len(rows),
    }
    same_metrics(actual, expected)
    return sha256(path)


def main():
    study = DEFAULT_OUTPUT
    protocol, selection, report, comparison, status = [read(study / name) for name in (
        "protocol.json", "selection.json", "report.json", "test-comparison.json", "status.json")]
    require(status["phase"] == "complete", "Study has not completed")
    active = {name: sha256(ACTIVE / name) for name in protocol["active_artifacts"]}
    require(active == protocol["active_artifacts"], "Active model changed")
    for name, digest in protocol["source_sha256"].items():
        require(sha256(ROOT / "scripts" / name) == digest, f"Locked source changed: {name}")
    for name, digest in protocol["pretrained"]["files"].items():
        require(sha256(PRETRAINED / name) == digest, f"Pretrained source changed: {name}")
    rows = inventory()  # Includes full CSV counts and cross-split identity checks.
    dataset = {}
    for split, values in rows.items():
        directory = cache_directory(split, values)
        item = {"clips": len(values), "fingerprint": directory.name,
                "distribution": np.bincount([r[2][1] for r in values], minlength=4).tolist()}
        require(item == protocol["inventory"][split], f"Inventory changed: {split}")
        dataset[split] = {**item, "participants": len({r[1].parent.parent.name for r in values})}
        indexes = ["index.json"] if split == "train" else ["baseline8.json"]
        if split == "validation":
            indexes.append("index.json")
        for filename in indexes:
            index = read(directory / filename)
            require(index["clip_ids"] == [r[0] for r in values], "Cache ID mismatch")
            require(index["labels"] == [r[2][1] for r in values], "Cache label mismatch")
            if filename == "index.json":
                require(index["subjects"] == [r[1].parent.parent.name for r in values], "Cache subject mismatch")
                require(index["frames"] == 16, "Wrong temporal frame count")
        for name, frames, size in (("face", 16, 112), ("raw", 16, 224)) if split != "test" else ():
            array = np.load(directory / f"{name}.npy", mmap_mode="r", allow_pickle=False)
            require(array.shape == (len(values), frames, size, size, 3) and array.dtype == np.uint8,
                    f"Wrong cache shape: {split}/{name}")
        if split != "train":
            array = np.load(directory / "baseline8.npy", mmap_mode="r", allow_pickle=False)
            require(array.shape == (len(values), 8, 112, 112, 3) and array.dtype == np.uint8,
                    "Wrong baseline cache shape")

    baseline = read(study / "baseline-validation.json")
    receipts = {"baseline-validation-predictions.npz": verify_predictions(
        study / "baseline-validation-predictions.npz", rows["validation"], baseline)}
    runs = {}
    for path in sorted(study.glob("*/result.json")):
        result = read(path)
        require(sha256(path.parent / "best.pt") == result["weights_sha256"], "Checkpoint changed")
        require(result["history"] == read(path.parent / "history.json"), "History changed")
        history = result["history"]
        require([r["epoch"] for r in history] == list(range(1, result["epochs"] + 1)), "Missing epochs")
        chosen = max(history, key=lambda r: selection_key(r["validation"], baseline))
        require(chosen["epoch"] == result["best_epoch"], "Wrong selected epoch")
        same_metrics(chosen["validation"], result["validation"])
        require(better(result["validation"], baseline) == result["validation_gate"], "Wrong trial gate")
        receipts[path.parent.name] = verify_predictions(
            path.parent / "validation-predictions.npz", rows["validation"], result["validation"])
        runs[path.parent.name] = result
    require(len(runs) == 7, "Expected two R3D screening runs and five further seed runs")
    screened = [runs[f"{name}-seed42"] for name in ("r3d-face", "r3d-body")]
    winner = max(screened, key=lambda r: selection_key(r["validation"], baseline))
    require(selection["families"][0]["name"] == winner["name"], "Wrong R3D screening choice")
    families = []
    for family in selection["families"]:
        require(sorted(r["seed"] for r in family["runs"]) == sorted(protocol["seeds"]), "Missing seeds")
        for run in family["runs"]:
            require(run == runs[f"{run['name']}-seed{run['seed']}"], "Embedded run differs")
        same_metrics(aggregate(family["runs"]), family["mean_validation"])
        require(stable_family(family["runs"], baseline) == family["stable_gate"], "Wrong family gate")
        families.append({"name": family["name"], "mean_validation": family["mean_validation"],
            "passing_seeds": sum(r["validation_gate"] for r in family["runs"]),
            "stable_gate": family["stable_gate"]})
    # This receipt intentionally verifies this study's failed-validation path.
    require(all(not f["stable_gate"] for f in families) and selection["selected"] is None,
            "An eligible study needs the separate matched-test/runtime review")
    require(not (study / "candidate-test-predictions.npz").exists(), "Unexpected candidate test access")
    receipts["baseline-test-predictions.npz"] = verify_predictions(
        study / "baseline-test-predictions.npz", rows["test"], comparison["baseline"])
    require(comparison["test_clips"] == len(rows["test"]), "Wrong test size")
    require(comparison["candidate"] is None and not comparison["eligible_for_runtime_verification"]
            and not comparison["promoted"], "Unsafe final decision")
    require(report["families"] == selection["families"] and report["selected"] is None
            and report["baseline_validation"] == baseline and report["test_comparison"] == comparison
            and report["deployed_weights_unchanged"] and not report["promoted"], "Inconsistent final report")
    receipt = {"verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "passed": True, "method": "Independent confusion counts from frozen predictions, IDs, hashes, and selection audit; no new inference",
        "study": str(study), "dataset": dataset, "active_artifacts": active,
        "source_hashes_unchanged": True, "pretrained_hashes_unchanged": True,
        "prediction_sha256": receipts, "completed_runs": len(runs), "families": families,
        "paired_participant_bootstrap": "Not reached: no eligible validation candidate",
        "runtime_verification": "Not applicable: no replacement attempted", "promoted": False}
    output = ROOT / "output/engagement-backbone-audit/final-verification.json"
    save_json(output, receipt)
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
