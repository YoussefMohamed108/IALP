"""Audit the completed bounded follow-up; no training or new inference."""
from datetime import datetime, timezone
import json

import numpy as np

from scripts.engagement_backbone_data import ROOT, cache_directory, inventory, save_json, sha256
from scripts.train_engagement_balanced import ACTIVE, OUTPUT, read
from scripts.train_engagement_backbones import aggregate, better, paired_subject_intervals, score, selection_key, stable_family
from scripts.verify_engagement_backbone_results import require, same_metrics, verify_predictions


def main():
    protocol = read(OUTPUT / "protocol.json")
    report = read(OUTPUT / "report.json")
    selection = read(OUTPUT / "selection.json")
    require(read(OUTPUT / "status.json")["phase"] == "complete", "Study still running")
    active = {name: sha256(ACTIVE / name) for name in protocol["active_artifacts"]}
    require(active == protocol["active_artifacts"], "Active model changed")
    for name, digest in protocol["source_sha256"].items():
        require(sha256(ROOT / name) == digest, f"Source changed: {name}")
    rows = inventory()
    for split, values in rows.items():
        observed = {"clips": len(values), "fingerprint": cache_directory(split, values).name,
            "distribution": np.bincount([r[2][1] for r in values], minlength=4).tolist()}
        require(observed == protocol["inventory"][split], "Inventory changed")
        cached = read(cache_directory(split, values) / "baseline8.json")
        require(cached["clip_ids"] == [r[0] for r in values] and cached["labels"] == [r[2][1] for r in values], "Cache mismatch")
    baseline = read(OUTPUT / "baseline-validation.json")
    hashes = {"baseline": verify_predictions(OUTPUT / "baseline-validation-predictions.npz", rows["validation"], baseline)}
    run_summaries, family_summaries = [], []
    for family in selection["families"]:
        require(sorted(r["seed"] for r in family["runs"]) == sorted(protocol["seeds"]), "Wrong seeds")
        for run in family["runs"]:
            directory = OUTPUT / f"{run['name']}-seed{run['seed']}"
            require(read(directory / "result.json") == run, "Result differs from selection")
            require(sha256(directory / "best.pt") == run["weights_sha256"], "Checkpoint changed")
            history = read(directory / "history.json")
            require([h["epoch"] for h in history] == list(range(1, run["epochs"] + 1)), "Missing epochs")
            require(run["epochs"] <= protocol["epochs"], "Unbounded training")
            best = max(history, key=lambda h: selection_key(h["validation"], baseline))
            require(best["epoch"] == run["best_epoch"], "Wrong selected epoch")
            same_metrics(best["validation"], run["validation"])
            require(better(run["validation"], baseline) == run["validation_gate"], "Wrong run gate")
            hashes[directory.name] = verify_predictions(directory / "validation-predictions.npz", rows["validation"], run["validation"])
            run_summaries.append(run)
        same_metrics(aggregate(family["runs"]), family["mean_validation"])
        require(stable_family(family["runs"], baseline) == family["stable_gate"], "Wrong family gate")
        family_summaries.append({"name": family["name"], "mean_validation": family["mean_validation"],
            "stable_gate": family["stable_gate"], "passing_seeds": sum(r["validation_gate"] for r in family["runs"])})
    require(len(run_summaries) == len(protocol["tau"]) * len(protocol["seeds"]), "Missing runs")
    eligible = [f for f in selection["families"] if f["stable_gate"]]
    expected = None
    if eligible:
        family = max(eligible, key=lambda f: score(f["mean_validation"]))
        expected = max((r for r in family["runs"] if r["validation_gate"]), key=lambda r: score(r["validation"]))
    require(selection["selected"] == expected, "Wrong validation selection")
    comparison = read(OUTPUT / "test-comparison.json")
    if expected is None:
        require(comparison["candidate"] is None and not comparison["eligible_for_runtime_verification"], "Unexpected eligibility")
        require(not (OUTPUT / "candidate-test-predictions.npz").exists(), "Rejected model saw test")
        previous = ACTIVE / "backbone-study-20261014"
        hashes["historical-baseline-test"] = verify_predictions(previous / "baseline-test-predictions.npz", rows["test"], comparison["baseline"])
    else:
        for name, key in (("baseline", "baseline"), ("candidate", "candidate")):
            hashes[name + "-test"] = verify_predictions(OUTPUT / f"{name}-test-predictions.npz", rows["test"], comparison[key])
        with np.load(OUTPUT / "baseline-test-predictions.npz") as old, np.load(OUTPUT / "candidate-test-predictions.npz") as new:
            interval = paired_subject_intervals(old["labels"], old["logits"], new["logits"], [r[1].parent.parent.name for r in rows["test"]])
        require(interval == comparison["paired_uncertainty"], "Bootstrap mismatch")
        new = comparison["candidate"]
        passed = better(new, comparison["baseline"]) and new["accuracy"] > new["majority_accuracy"] and interval["accuracy_delta_ci95"][0] > 0
        require(passed == comparison["eligible_for_runtime_verification"], "Wrong test decision")
    require(report["baseline_validation"] == baseline and report["families"] == selection["families"]
        and report["selected"] == expected and report["test_comparison"] == comparison
        and report["active_artifacts_unchanged"] and not report["promoted"] and not comparison["promoted"], "Final report mismatch")
    receipt = {"verified_at_utc": datetime.now(timezone.utc).isoformat(), "passed": True,
        "method": "Independent confusion-count recomputation, ID/label/hash/protocol/gate verification; no new inference",
        "active_artifacts": active, "prediction_sha256": hashes, "baseline_validation": baseline,
        "families": family_summaries, "runs": run_summaries, "test_comparison": comparison,
        "seconds": report["seconds"], "decision": report["decision"], "promoted": False}
    destination = ROOT / "output/engagement-minority-review/final-verification.json"
    save_json(destination, receipt)
    print(json.dumps({"passed": True, "receipt": str(destination), "families": family_summaries,
        "decision": report["decision"], "seconds": report["seconds"]}, indent=2))


if __name__ == "__main__":
    main()
