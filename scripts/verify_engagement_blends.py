"""Audit the fixed blend study without training, inference or model promotion."""
from datetime import datetime, timezone
import json

import numpy as np
from scipy.special import softmax

from scripts.engagement_backbone_data import ROOT, cache_directory, inventory, save_json, sha256
from scripts.evaluate_engagement_blends import OUTPUT, TRAINING, matching_predictions
from scripts.train_engagement_balanced import ACTIVE, read
from scripts.train_engagement_backbones import aggregate, better, paired_subject_intervals, score, stable_family
from scripts.verify_engagement_backbone_results import require, same_metrics, verify_predictions


def main():
    protocol, inputs, selection, report = [read(OUTPUT / name) for name in (
        "protocol.json", "inputs.json", "selection.json", "report.json")]
    require(read(OUTPUT / "status.json")["phase"] == "complete", "Study not complete")
    require(protocol["ratios"] == [.25, .5] and protocol["tau"] == [.5, 1.], "Protocol expanded")
    require(sha256(TRAINING / "protocol.json") == protocol["training_protocol_sha256"], "Training protocol changed")
    for name, digest in protocol["source_sha256"].items():
        require(sha256(ROOT / name) == digest, "Locked blend source changed")
    active = {name: sha256(ACTIVE / name) for name in protocol["active_artifacts"]}
    require(active == protocol["active_artifacts"], "Active model changed")
    rows = inventory()
    for split, values in rows.items():
        observed = {"clips": len(values), "fingerprint": cache_directory(split, values).name,
            "distribution": np.bincount([r[2][1] for r in values], minlength=4).tolist()}
        require(observed == protocol["inventory"][split], "Inventory changed")
    source_paths = {name: TRAINING / ("baseline-validation-predictions.npz" if name == "baseline"
        else f"{name}/validation-predictions.npz") for name in inputs}
    require(len(source_paths) == 7, "Wrong input count")
    require({name: sha256(path) for name, path in source_paths.items()} == inputs, "Prediction input changed")
    baseline = report["baseline_validation"]
    hashes = {"baseline": verify_predictions(source_paths["baseline"], rows["validation"], baseline)}
    old, _, _ = matching_predictions(source_paths["baseline"], rows["validation"])
    families = []
    require(len(selection["families"]) == 4, "Wrong family count")
    for family in selection["families"]:
        require(sorted(r["seed"] for r in family["runs"]) == sorted(protocol["seeds"]), "Wrong seeds")
        for run in family["runs"]:
            directory = OUTPUT / f"{run['name']}-seed{run['seed']}"
            require(read(directory / "result.json") == run, "Saved result differs")
            trained_name = f"{run['trained_name']}-seed{run['seed']}"
            require(sha256(TRAINING / trained_name / "best.pt") == run["weights_sha256"], "Component weights changed")
            new, _, _ = matching_predictions(source_paths[trained_name], rows["validation"])
            fraction = run["fraction"]
            require(fraction in protocol["ratios"], "Unexpected coefficient")
            # Independent arithmetic pooling check, not the study's log-space helper.
            expected = (1 - fraction) * softmax(old.astype(np.float64), axis=1) + fraction * softmax(new.astype(np.float64), axis=1)
            with np.load(directory / "validation-predictions.npz", allow_pickle=False) as saved:
                require(np.allclose(np.exp(saved["logits"]), expected, rtol=1e-12, atol=1e-14), "Pooling mismatch")
            hashes[directory.name] = verify_predictions(directory / "validation-predictions.npz", rows["validation"], run["validation"])
            require(better(run["validation"], baseline) == run["validation_gate"], "Wrong run gate")
        same_metrics(aggregate(family["runs"]), family["mean_validation"])
        require(stable_family(family["runs"], baseline) == family["stable_gate"], "Wrong family gate")
        families.append({"name": family["name"], "mean_validation": family["mean_validation"],
            "passing_seeds": sum(r["validation_gate"] for r in family["runs"]), "stable_gate": family["stable_gate"]})
    eligible = [f for f in selection["families"] if f["stable_gate"]]
    selected = None
    if eligible:
        family = max(eligible, key=lambda f: score(f["mean_validation"]))
        selected = max((r for r in family["runs"] if r["validation_gate"]), key=lambda r: score(r["validation"]))
    require(selection["selected"] == selected, "Wrong frozen selection")
    comparison = report["test_comparison"]
    if selected is None:
        require(comparison["candidate"] is None and not comparison["eligible_for_runtime_verification"], "Unexpected eligibility")
        require(not (OUTPUT / "candidate-test-predictions.npz").exists()
            and not (OUTPUT / "component-test-predictions.npz").exists(), "Rejected blend saw test")
    else:
        old_path = ACTIVE / "backbone-study-20261014/baseline-test-predictions.npz"
        hashes["baseline-test"] = verify_predictions(old_path, rows["test"], comparison["baseline"])
        hashes["candidate-test"] = verify_predictions(OUTPUT / "candidate-test-predictions.npz", rows["test"], comparison["candidate"])
        require(hashes["baseline-test"] == comparison["baseline_predictions_sha256"], "Historical predictions changed")
        old, labels, _ = matching_predictions(old_path, rows["test"])
        new, _, _ = matching_predictions(OUTPUT / "candidate-test-predictions.npz", rows["test"])
        component, _, _ = matching_predictions(OUTPUT / "component-test-predictions.npz", rows["test"])
        fraction = selected["fraction"]
        expected = (1 - fraction) * softmax(old.astype(np.float64), axis=1) + fraction * softmax(component.astype(np.float64), axis=1)
        require(np.allclose(np.exp(new), expected, rtol=1e-12, atol=1e-14), "Test pooling mismatch")
        interval = paired_subject_intervals(labels, old, new, [r[1].parent.parent.name for r in rows["test"]])
        require(interval == comparison["paired_uncertainty"], "Bootstrap mismatch")
        candidate = comparison["candidate"]
        passed = better(candidate, comparison["baseline"]) and candidate["accuracy"] > candidate["majority_accuracy"] and interval["accuracy_delta_ci95"][0] > 0
        require(passed == comparison["eligible_for_runtime_verification"], "Wrong test decision")
    require(report["families"] == selection["families"] and report["selected"] == selected
        and not report["promoted"] and report["active_artifacts_unchanged"], "Report inconsistent")
    receipt = {"verified_at_utc": datetime.now(timezone.utc).isoformat(), "passed": True,
        "method": "Independent probability pooling/confusion counts plus identity, hash, selection and gate verification",
        "families": families, "active_artifacts": active, "prediction_sha256": hashes,
        "test_comparison": comparison, "decision": report["decision"], "promoted": False}
    destination = ROOT / "output/engagement-minority-review/blend-verification.json"
    save_json(destination, receipt)
    print(json.dumps({"passed": True, "receipt": str(destination), "decision": report["decision"]}, indent=2))


if __name__ == "__main__":
    main()
