"""Independent post-run audit; no training, downloads, or model promotion.

Reads the immutable experiment and reproduces metrics/selected-head inference.
Only writes a new verification receipt beside the experiment artifacts.
"""
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json

import numpy as np
import torch

from ai_services.engagement_transfer import TransferHead
from scripts.engagement_backbone_data import ROOT, cache_directory, inventory, save_json, sha256

ACTIVE = ROOT / "data/models/engagement"
STUDY = ACTIVE / "cmose-transfer-study-20261014"
SOURCE = ROOT / "data/datasets/raw/engagement/cmose-visual-20261014"
LABELS = {"Highly Disengage": 0, "Disengage": 1, "Engage": 2, "Highly Engage": 3}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def arrays(path):
    with np.load(path, allow_pickle=False) as data:
        return {key: data[key].copy() for key in data.files}


def metrics(labels, logits):
    assert logits.shape == (len(labels), 4) and np.isfinite(logits).all()
    confusion = np.zeros((4, 4), dtype=np.int64)
    np.add.at(confusion, (labels, logits.argmax(1)), 1)
    actual, predicted, correct = confusion.sum(1), confusion.sum(0), confusion.diagonal()
    recall = correct / actual
    f1 = np.divide(2 * correct, actual + predicted, out=np.zeros(4), where=(actual + predicted) > 0)
    return {"accuracy": float(correct.sum() / len(labels)), "macro_f1": float(f1.mean()),
            "balanced_accuracy": float(recall.mean()), "per_class_recall": recall.tolist(),
            "confusion_matrix": confusion.tolist()}


def matches(recomputed, reported):
    for key, value in recomputed.items():
        assert np.allclose(value, reported[key], atol=1e-12, rtol=0), key


def passes(candidate, baseline):
    return (candidate["accuracy"] > baseline["accuracy"] and candidate["macro_f1"] > baseline["macro_f1"]
            and candidate["balanced_accuracy"] >= baseline["balanced_accuracy"]
            and all(candidate["per_class_recall"][i] >= baseline["per_class_recall"][i] for i in (0, 1)))


def rank(value, baseline):
    return passes(value, baseline), .6 * value["accuracy"] + .4 * value["macro_f1"]


def audit_source(protocol):
    receipt = read(SOURCE / "source-and-audit.json")
    assert sha256(SOURCE / "source-and-audit.json") == protocol["source_audit_sha256"]
    assert sha256(SOURCE / "final_data_1.json") == receipt["source_sha256"]
    assert sha256(SOURCE / "official-train-only.npz") == receipt["train_npz_sha256"] == protocol["source_train_sha256"]
    assert sha256(SOURCE / "exclusions.json") == receipt["exclusions_sha256"]
    original = read(SOURCE / "final_data_1.json")
    empty, by_hash = set(), defaultdict(list)
    for clip_id, record in original.items():
        if record["embeds"] == []:
            empty.add(clip_id)
            continue
        feature = np.asarray(record["embeds"], dtype=np.float32)
        assert feature.shape == (1024,) and np.isfinite(feature).all()
        by_hash[hashlib.sha256(feature.tobytes()).hexdigest()].append(clip_id)
    duplicate_groups = [group for group in by_hash.values() if len(group) > 1]
    duplicate_ids = {clip_id for group in duplicate_groups for clip_id in group}
    exclusions = read(SOURCE / "exclusions.json")["records"]
    excluded = {row["clip_id"] for row in exclusions}
    assert len(excluded) == len(exclusions) and excluded == empty | duplicate_ids
    for row in exclusions:
        original_row = original[row["clip_id"]]
        assert (row["split"], row["label"]) == (original_row["split"], original_row["label"])
    expected_ids = sorted(key for key, value in original.items() if value["split"] == "train" and key not in excluded)
    saved = arrays(SOURCE / "official-train-only.npz")
    assert saved["clip_ids"].tolist() == expected_ids
    assert saved["labels"].tolist() == [LABELS[original[key]["label"]] for key in expected_ids]
    assert np.array_equal(saved["features"], np.asarray([original[key]["embeds"] for key in expected_ids], dtype=np.float32))
    assert saved["session_subjects"].tolist() == [key.split("_")[0] + "_" + key.split("_")[2] for key in expected_ids]
    assert len(original) == 12197 and len(empty) == 295 and len(duplicate_ids) == 60 and len(duplicate_groups) == 30
    assert len(saved["labels"]) == 8522 and np.bincount(saved["labels"], minlength=4).tolist() == [246, 1560, 5911, 805]
    return saved


@torch.inference_mode()
def main():
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA needed to reproduce the study's inference precision")
    torch.set_num_threads(4)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    protocol, report = read(STUDY / "protocol.json"), read(STUDY / "report.json")
    for path, expected in protocol["source_sha256"].items():
        assert sha256(ROOT / path) == expected, path
    assert sha256(ROOT / "docs/ENGAGEMENT_CMOSE_TRANSFER_PROTOCOL_2026-10-14.md") == protocol["protocol_document_sha256"]
    active = {name: sha256(ACTIVE / name) for name in protocol["active_artifacts"]}
    assert active == protocol["active_artifacts"]
    source, rows = audit_source(protocol), inventory()
    cached = {}
    for split, values in rows.items():
        expected = protocol["inventory"][split]
        assert len(values) == expected["clips"] and cache_directory(split, values).name == expected["fingerprint"]
        assert np.bincount([row[2][1] for row in values], minlength=4).tolist() == expected["distribution"]
        if split == "test":
            continue  # Inventory only; candidate failed validation, so no test inference.
        data = arrays(STUDY / f"{split}-features.npz")
        receipt = read(STUDY / f"{split}-features.json")
        assert receipt["sha256"] == sha256(STUDY / f"{split}-features.npz")
        assert receipt["active_weights"] == active["model.pt"] and receipt["max_baseline_reconstruction_difference"] == 0
        assert data["clip_ids"].tolist() == [row[0] for row in values]
        assert data["labels"].tolist() == [row[2][1] for row in values]
        assert data["subjects"].tolist() == [row[1].parent.parent.name for row in values]
        cached[split] = data
    validation = cached["validation"]
    baseline = metrics(validation["labels"], validation["baseline_logits"])
    matches(baseline, report["baseline_validation"])
    saved_baseline = arrays(STUDY / "baseline-validation-predictions.npz")
    for key in ("labels", "clip_ids"):
        assert np.array_equal(saved_baseline[key], validation[key])
    assert np.array_equal(saved_baseline["logits"], validation["baseline_logits"])
    state = torch.load(ACTIVE / "model.pt", weights_only=True, map_location="cpu")
    tx, sx = [torch.from_numpy(data["features"]).cuda() for data in (cached["train"], source)]
    vx = torch.from_numpy(validation["features"]).cuda()
    run_checks = []
    means = {}
    for family in report["families"]:
        assert {run["seed"] for run in family["runs"]} == {42, 89, 20261014} and len(family["runs"]) == 3
        recomputed_runs = []
        for run in family["runs"]:
            directory = STUDY / f"{family['name']}-seed{run['seed']}"
            assert read(directory / "result.json") == run
            assert sha256(directory / "best.pt") == run["weights_sha256"]
            predictions = arrays(directory / "validation-predictions.npz")
            for key in ("clip_ids", "labels"):
                assert np.array_equal(predictions[key], validation[key])
            computed = metrics(predictions["labels"], predictions["logits"])
            matches(computed, run["validation"])
            assert bool(passes(computed, baseline)) == run["validation_gate"]
            history = read(directory / "history.json")
            assert [row["epoch"] for row in history] == list(range(1, run["epochs"] + 1))
            selected_epoch = max(history, key=lambda row: rank(row["validation"], baseline))
            assert selected_epoch["epoch"] == run["best_epoch"]
            matches(computed, selected_epoch["validation"])
            head = TransferHead(tx.mean(0).cpu(), tx.std(0).clamp_min(.05).cpu(),
                sx.mean(0).cpu(), sx.std(0).clamp_min(.05).cpu(), state["backbone.fc.1.weight"],
                state["backbone.fc.1.bias"] + state["output_bias"]).cuda().eval()
            selected = torch.load(directory / "best.pt", weights_only=True, map_location="cpu")
            for key, value in head.named_buffers():
                assert torch.equal(value.cpu(), selected[key]), f"Training-only buffer mismatch: {key}"
            head.load_state_dict(selected)
            logits = torch.cat([head(batch) for batch in vx.split(512)]).cpu().numpy()
            assert np.allclose(logits, predictions["logits"], atol=1e-5, rtol=1e-5)
            matches(metrics(validation["labels"], logits), computed)
            run_checks.append({"condition": family["name"], "seed": run["seed"], "best_epoch": run["best_epoch"],
                "matched_clips": len(logits), "reproduced_logits_max_abs_difference": float(np.abs(logits - predictions["logits"]).max()),
                "validation_gate": bool(passes(computed, baseline))})
            recomputed_runs.append(computed)
        mean = {key: np.mean([value[key] for value in recomputed_runs], axis=0).tolist()
                for key in ("accuracy", "macro_f1", "balanced_accuracy", "per_class_recall")}
        matches(mean, family["mean_validation"])
        stable = passes(mean, baseline) and sum(passes(value, baseline) for value in recomputed_runs) >= 2
        assert bool(stable) == family["stable_gate"]
        means[family["name"]] = mean
    # This verifier documents the observed failed-validation outcome, not a generic promotion tool.
    assert report["selected"] is None and report["decision"] == "Keep current model" and not report["promoted"]
    assert not report["test_comparison"]["eligible_for_runtime_verification"]
    assert read(STUDY / "test-comparison.json") == report["test_comparison"]
    assert read(STUDY / "selection.json")["selected"] is None
    assert not read(STUDY / "selection.json")["transfer_beats_control_and_baseline"]
    for name in ("test-features.npz", "test-features.json", "baseline-test-predictions.npz", "candidate-test-predictions.npz"):
        assert not (STUDY / name).exists(), "Unexpected test inference after failed validation"
    assert {name: sha256(ACTIVE / name) for name in active} == active
    result = {"verified_at_utc": datetime.now(timezone.utc).isoformat(), "verifier_sha256": sha256(__file__),
        "passed": True, "device": torch.cuda.get_device_name(0), "source_exclusions_and_train_vectors_exact": True,
        "daisee_inventory_and_participant_disjointness_verified": True,
        "protocol_sources_unchanged": True, "active_artifacts": active, "baseline_validation": baseline,
        "runs": run_checks, "means": means, "candidate_test_not_evaluated": True,
        "decision": "Keep current model"}
    save_json(STUDY / "verification.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
