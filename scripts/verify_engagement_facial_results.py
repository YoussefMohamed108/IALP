"""Independent data/metric/checkpoint audit for the completed facial study."""
from datetime import datetime, timezone
import hashlib
import json

import numpy as np
import torch

from ai_services.engagement_facial_temporal import FacialEncoder, OrdinalEvidence, feature_statistics
from scripts.engagement_backbone_data import ROOT, inventory, save_json, sha256
from scripts.train_engagement_facial_study import OUTPUT, CACHE, PREVIOUS, ACTIVE, arrays, read


def metrics(labels, logits):
    assert logits.shape == (len(labels), 4) and np.isfinite(logits).all()
    confusion = np.zeros((4, 4), dtype=np.int64)
    np.add.at(confusion, (labels, logits.argmax(1)), 1)
    actual, predicted, correct = confusion.sum(1), confusion.sum(0), confusion.diagonal()
    recalls = correct / actual
    return {"accuracy": float(correct.sum() / len(labels)), "macro_f1": float(np.mean(2 * correct / (actual + predicted))),
        "balanced_accuracy": float(recalls.mean()), "per_class_recall": recalls.tolist(), "confusion_matrix": confusion.tolist()}


def matches(expected, actual):
    for key, value in expected.items():
        assert np.allclose(value, actual[key], atol=1e-12, rtol=0), key


def passes(value, baseline):
    return value["accuracy"] > baseline["accuracy"] and value["macro_f1"] > baseline["macro_f1"] and value["balanced_accuracy"] >= baseline["balanced_accuracy"] \
        and all(value["per_class_recall"][i] >= baseline["per_class_recall"][i] for i in (0, 1))


def rank(value, baseline):
    return passes(value, baseline), .6 * value["accuracy"] + .4 * value["macro_f1"]


@torch.inference_mode()
def reproduce(state, values, spatial):
    encoder = FacialEncoder(state["encoder"]["mean"], state["encoder"]["std"]).cuda().eval()
    encoder.load_state_dict(state["encoder"])
    head = OrdinalEvidence(state["head"]["prior"], state["head"]["r3d_mean"], state["head"]["r3d_std"]).cuda().eval()
    head.load_state_dict(state["head"])
    predictions = []
    for offset in range(0, len(values["features"]), 256):
        features = torch.as_tensor(values["features"][offset:offset+256], device="cuda")
        embedding = torch.as_tensor(spatial["features"][offset:offset+256], device="cuda")
        old = torch.as_tensor(spatial["baseline_logits"][offset:offset+256], device="cuda")
        logits, _ = head(encoder.representation(features), embedding, old, features[:, :, -1].mean(1))
        predictions.append(logits.cpu().numpy())
    return np.concatenate(predictions)


def audit_inputs(protocol):
    for path, expected in protocol["source_sha256"].items():
        assert sha256(ROOT / path) == expected, path
    assert sha256(ROOT / "docs/ENGAGEMENT_FACIAL_SEQUENCE_PROTOCOL_2026-10-14.md") == protocol["document_sha256"]
    assert {name: sha256(ACTIVE / name) for name in protocol["active_artifacts"]} == protocol["active_artifacts"]
    for name, digest in protocol["datasets"].items():
        assert sha256(CACHE / f"{name}.npz") == digest
    assert sha256(CACHE / "cmose-exclusions.json") == protocol["source_exclusions_sha256"]
    assert sha256(ROOT / "data/datasets/raw/engagement/cmose-visual-20261014/final_data_1.json") == "65ef301538bb2d5f8419d45ea6ccbbf971eab4ac0b501b38b7aae216e3c60ef0"
    assert sha256(ROOT / "data/datasets/raw/engagement/cmose-openface-20261014/secondFeature.zip") == "78c29e2b010bf6c780f14e8a22ba8bee825c9859744c58ca063b706bce5c0a0a"
    parser_receipt = CACHE / "cmose-reader-verification.json"
    if parser_receipt.exists():
        parser = read(parser_receipt)
        assert sha256(ROOT / "scripts/prepare_cmose_facial_fast.py") == parser["reader_source_sha256"]
        assert sha256(ROOT / "scripts/engagement_facial_features.py") == parser["standard_transform_sha256"]
        assert len(parser["probes"]) == 4 and all(row["byte_identical_features"] for row in parser["probes"])
    rows = inventory()
    for split in ("train", "validation"):
        values = arrays(CACHE / f"{split}.npz")
        assert values["clip_ids"].tolist() == [row[0] for row in rows[split]]
        assert values["labels"].tolist() == [row[2][1] for row in rows[split]]
        assert values["subjects"].tolist() == [row[1].parent.parent.name for row in rows[split]]
        assert values["features"].shape == (len(rows[split]), 64, 52) and np.isfinite(values["features"]).all()
        for row in rows[split]:
            directory = CACHE / split / row[0]
            receipt = read(directory / "receipt.json")
            assert receipt["sha256"] == sha256(directory / "sequence.npz")
            assert receipt["identity"]["label"] == row[2][1] and receipt["binary_sha256"] == protocol["extractor_binary_sha256"]
        spatial = arrays(PREVIOUS / f"{split}-features.npz")
        for key in ("clip_ids", "labels", "subjects"):
            assert np.array_equal(spatial[key], values[key])
    source = arrays(CACHE / "cmose-train.npz")
    original = read(ROOT / "data/datasets/raw/engagement/cmose-visual-20261014/final_data_1.json")
    label_map = {"Highly Disengage": 0, "Disengage": 1, "Engage": 2, "Highly Engage": 3}
    assert len(set(source["clip_ids"])) == len(source["clip_ids"])
    assert source["features"].shape == (len(source["labels"]), 64, 52) and np.isfinite(source["features"]).all()
    hashes = {hashlib.sha256(sequence.tobytes()).hexdigest() for sequence in source["features"]}
    assert len(hashes) == len(source["labels"])
    for key, label in zip(source["clip_ids"], source["labels"]):
        assert original[key]["split"] == "train" and label == label_map[original[key]["label"]]
    exclusions = read(CACHE / "cmose-exclusions.json")["records"]
    assert len({row["clip_id"] for row in exclusions}) == len(exclusions)
    assert set(source["clip_ids"]) | {row["clip_id"] for row in exclusions} == {key for key, value in original.items() if value["split"] == "train"}
    assert not (set(source["clip_ids"]) & {row["clip_id"] for row in exclusions})
    return arrays(CACHE / "train.npz"), arrays(CACHE / "validation.npz")


def main():
    if not torch.cuda.is_available():
        raise RuntimeError("GPU needed for matched inference audit")
    torch.set_num_threads(4)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    protocol, report = read(OUTPUT / "protocol.json"), read(OUTPUT / "report.json")
    train, validation = audit_inputs(protocol)
    spatial = arrays(PREVIOUS / "validation-features.npz")
    baseline = metrics(validation["labels"], spatial["baseline_logits"])
    matches(baseline, report["baseline_validation"])
    mean, std = feature_statistics(torch.as_tensor(train["features"], device="cuda"))
    spatial_train = torch.as_tensor(arrays(PREVIOUS / "train-features.npz")["features"], device="cuda")
    prior = np.bincount(train["labels"], minlength=4).astype(np.float32) / len(train["labels"])
    checks, eligible = [], []
    for family in report["families"]:
        assert len(family["runs"]) == 3 and {run["seed"] for run in family["runs"]} == {42, 89, 20261014}
        computed = []
        for run in family["runs"]:
            directory = OUTPUT / f"{family['name']}-seed{run['seed']}"
            assert read(directory / "result.json") == run and sha256(directory / "best.pt") == run["weights_sha256"]
            saved = arrays(directory / "validation-predictions.npz")
            for key in ("clip_ids", "labels"):
                assert np.array_equal(saved[key], validation[key])
            result = metrics(saved["labels"], saved["logits"])
            matches(result, run["validation"])
            assert bool(passes(result, baseline)) == run["validation_gate"]
            history = read(directory / "history.json")
            assert [record["epoch"] for record in history] == list(range(1, run["evidence_epochs"] + 1))
            selected = max(history, key=lambda record: rank(record["validation"], baseline))
            assert selected["epoch"] == run["best_epoch"]
            matches(result, selected["validation"])
            state = torch.load(directory / "best.pt", weights_only=True, map_location="cpu")
            assert torch.equal(state["encoder"]["mean"], mean.cpu()) and torch.equal(state["encoder"]["std"], std.cpu())
            assert np.allclose(state["head"]["prior"].numpy(), prior, atol=1e-7)
            assert torch.equal(state["head"]["r3d_mean"], spatial_train.mean(0).cpu())
            assert torch.equal(state["head"]["r3d_std"], spatial_train.std(0).clamp_min(.05).cpu())
            logits = reproduce(state, validation, spatial)
            assert np.allclose(logits, saved["logits"], atol=1e-4, rtol=1e-5)
            matches(metrics(validation["labels"], logits), result)
            checks.append({"condition": family["name"], "seed": run["seed"], "matched_clips": len(logits),
                "max_absolute_logit_difference": float(np.abs(logits - saved["logits"]).max()), "gate": bool(passes(result, baseline))})
            computed.append(result)
        average = {key: np.mean([value[key] for value in computed], axis=0).tolist()
                   for key in ("accuracy", "macro_f1", "balanced_accuracy", "per_class_recall")}
        matches(average, family["mean_validation"])
        stable = passes(average, baseline) and sum(passes(value, baseline) for value in computed) >= 2
        assert bool(stable) == family["stable_gate"]
        if family["name"] == "cmose-facial-transfer":
            control = report["families"][0]["mean_validation"]
            extra = stable and average["accuracy"] > control["accuracy"] and average["macro_f1"] >= control["macro_f1"]
            assert bool(extra) == family["source_specific_gate"]
            stable = extra
        if stable:
            eligible.extend(run for run in family["runs"] if run["validation_gate"])
    selected = max(eligible, key=lambda run: .6 * run["validation"]["accuracy"] + .4 * run["validation"]["macro_f1"]) if eligible else None
    assert selected == report["selected"] == read(OUTPUT / "selection.json")["selected"]
    assert not report["promoted"]
    if selected is None:
        assert not report["test_comparison"]["eligible_for_runtime_verification"]
        assert not (OUTPUT / "candidate-test-predictions.npz").exists() and not (CACHE / "test.npz").exists()
    else:
        values, test_r3d = arrays(CACHE / "test.npz"), arrays(OUTPUT / "test-spatial.npz")
        predictions = arrays(OUTPUT / "candidate-test-predictions.npz")
        for key in ("clip_ids", "labels", "subjects"):
            assert np.array_equal(values[key], test_r3d[key])
        assert np.array_equal(predictions["clip_ids"], values["clip_ids"])
        state = torch.load(OUTPUT / f"{selected['name']}-seed{selected['seed']}" / "best.pt", weights_only=True, map_location="cpu")
        logits = reproduce(state, values, test_r3d)
        assert np.allclose(logits, predictions["logits"], atol=1e-4, rtol=1e-5)
        matches(metrics(values["labels"], logits), report["test_comparison"]["candidate"])
        matches(metrics(values["labels"], test_r3d["baseline_logits"]), report["test_comparison"]["baseline"])
        from scripts.train_engagement_backbones import paired_subject_intervals
        paired = paired_subject_intervals(values["labels"], test_r3d["baseline_logits"], logits, values["subjects"])
        assert paired == report["test_comparison"]["paired_uncertainty"]
        passed = passes(report["test_comparison"]["candidate"], report["test_comparison"]["baseline"]) \
            and report["test_comparison"]["candidate"]["accuracy"] > report["test_comparison"]["candidate"]["majority_accuracy"] \
            and paired["accuracy_delta_ci95"][0] > 0
        assert bool(passed) == report["test_comparison"]["eligible_for_runtime_verification"]
    assert {name: sha256(ACTIVE / name) for name in protocol["active_artifacts"]} == protocol["active_artifacts"]
    receipt = {"verified_at_utc": datetime.now(timezone.utc).isoformat(), "passed": True,
        "verifier_sha256": sha256(__file__), "device": torch.cuda.get_device_name(0), "runs": checks,
        "official_target_ids_and_labels_verified": True, "train_only_source_membership_verified": True,
        "active_artifacts_unchanged": True, "test_evaluated": selected is not None, "decision": report["decision"]}
    save_json(OUTPUT / "verification.json", receipt)
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
