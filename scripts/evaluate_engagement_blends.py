"""Separate bounded probability-pooling check; no additional training/search.

Two fixed mixture ratios for each of two existing loss families, three seeds.
The experiment and inputs are saved before examining combined predictions.
"""
import json
import time

import numpy as np
from scipy.special import logsumexp
import torch

from scripts.engagement_backbone_data import ROOT, cache_directory, inventory, save_json, sha256
from scripts.model_quality import classification_metrics
from scripts.train_engagement_balanced import ACTIVE, OUTPUT as TRAINING, SPEC, read
from scripts.train_engagement_backbones import (
    aggregate, better, evaluate, loader, make_model, paired_subject_intervals, score, stable_family,
)

OUTPUT = ACTIVE / "blend-study-20261014"
RATIOS = (.25, .5)


def mix_log_probabilities(baseline, candidate, fraction):
    if baseline.shape != candidate.shape or baseline.ndim != 2 or baseline.shape[1] != 4:
        raise ValueError("Mixing requires matched four-class logits")
    if not np.isfinite(baseline).all() or not np.isfinite(candidate).all() or not 0 < fraction < 1:
        raise ValueError("Invalid mixture input")
    old = baseline.astype(np.float64) - logsumexp(baseline.astype(np.float64), axis=1, keepdims=True)
    new = candidate.astype(np.float64) - logsumexp(candidate.astype(np.float64), axis=1, keepdims=True)
    return np.logaddexp(old + np.log1p(-fraction), new + np.log(fraction))


def matching_predictions(path, rows):
    with np.load(path, allow_pickle=False) as saved:
        if saved["clip_ids"].tolist() != [r[0] for r in rows] or saved["labels"].tolist() != [r[2][1] for r in rows]:
            raise ValueError("Prediction identity/order mismatch")
        return saved["logits"].copy(), saved["labels"].copy(), saved["clip_ids"].copy()


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if (OUTPUT / "report.json").exists():
        raise RuntimeError("Completed blend study is immutable")
    import msvcrt
    with (OUTPUT / "run.lock").open("a+b") as lock:
        lock.seek(0)
        if not lock.read(1):
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        if read(TRAINING / "status.json")["phase"] != "complete":
            raise RuntimeError("Wait for all six training runs; no interim model selection")
        source = read(TRAINING / "protocol.json")
        training = read(TRAINING / "report.json")
        source_paths = [ROOT / "scripts/evaluate_engagement_blends.py", ROOT / "scripts/train_engagement_backbones.py",
            ROOT / "scripts/model_quality.py"]
        protocol = {"source_sha256": {str(p.relative_to(ROOT)): sha256(p) for p in source_paths},
            "training_protocol_sha256": sha256(TRAINING / "protocol.json"),
            "ratios": list(RATIOS), "seeds": source["seeds"], "tau": source["tau"],
            "active_artifacts": source["active_artifacts"], "inventory": source["inventory"],
            "method": "Arithmetic probability pooling; no fitted coefficients or extra training",
            "gate": "Same three-seed validation and paired participant-bootstrap test gates as source study",
            "limits": "Four fixed mixture families; no additional ratios, runner-up test selection, or automatic promotion",
            "runtime": "Two eight-frame R3D models, approximately twice inference work; parity required before any deployment",
            "limitations": "Repeated development validation and historical test are not independent prospective evaluation"}
        if (OUTPUT / "protocol.json").exists() and read(OUTPUT / "protocol.json") != protocol:
            raise ValueError("Blend protocol changed")
        save_json(OUTPUT / "protocol.json", protocol)
        for name, digest in source["active_artifacts"].items():
            if sha256(ACTIVE / name) != digest:
                raise ValueError("Active model changed")
        rows = inventory()
        for split, values in rows.items():
            if cache_directory(split, values).name != source["inventory"][split]["fingerprint"]:
                raise ValueError("Data changed")
        sources = {"baseline": TRAINING / "baseline-validation-predictions.npz"}
        for family in training["families"]:
            for run in family["runs"]:
                name = f"{run['name']}-seed{run['seed']}"
                directory = TRAINING / name
                if sha256(directory / "best.pt") != run["weights_sha256"]:
                    raise ValueError("Trained checkpoint changed")
                sources[name] = directory / "validation-predictions.npz"
        inputs = {name: sha256(path) for name, path in sources.items()}
        if (OUTPUT / "inputs.json").exists() and read(OUTPUT / "inputs.json") != inputs:
            raise ValueError("Prediction inputs changed")
        save_json(OUTPUT / "inputs.json", inputs)
        old, labels, ids = matching_predictions(sources["baseline"], rows["validation"])
        baseline = classification_metrics(labels, old)
        families = []
        for trained_family in training["families"]:
            for fraction in RATIOS:
                runs = []
                for trained in trained_family["runs"]:
                    name = f"{trained['name']}-seed{trained['seed']}"
                    new, _, _ = matching_predictions(sources[name], rows["validation"])
                    combined = mix_log_probabilities(old, new, fraction)
                    measured = classification_metrics(labels, combined)
                    run = {"name": f"{trained['name']}-blend{fraction:g}", "seed": trained["seed"],
                        "fraction": fraction, "trained_name": trained["name"], "validation": measured,
                        "weights_sha256": trained["weights_sha256"], "validation_gate": better(measured, baseline)}
                    directory = OUTPUT / f"{run['name']}-seed{run['seed']}"
                    directory.mkdir(exist_ok=True)
                    np.savez_compressed(directory / "validation-predictions.npz", logits=combined, labels=labels, clip_ids=ids)
                    save_json(directory / "result.json", run)
                    runs.append(run)
                families.append({"name": runs[0]["name"], "runs": runs, "mean_validation": aggregate(runs),
                    "stable_gate": stable_family(runs, baseline)})
        eligible = [f for f in families if f["stable_gate"]]
        selected = None
        if eligible:
            family = max(eligible, key=lambda f: score(f["mean_validation"]))
            selected = max((r for r in family["runs"] if r["validation_gate"]), key=lambda r: score(r["validation"]))
        save_json(OUTPUT / "selection.json", {"families": families, "selected": selected})
        comparison = {"candidate": None, "eligible_for_runtime_verification": False,
                      "reason": "No stable mixture passed validation; candidate test not opened"}
        if selected is not None:
            if not torch.cuda.is_available():
                raise RuntimeError("CUDA required for candidate inference")
            torch.set_num_threads(4)
            test = rows["test"]
            old_path = ACTIVE / "backbone-study-20261014/baseline-test-predictions.npz"
            old, labels, ids = matching_predictions(old_path, test)
            model = make_model(SPEC).cuda()
            checkpoint = TRAINING / f"{selected['trained_name']}-seed{selected['seed']}" / "best.pt"
            model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
            evaluate(model, loader(cache_directory("test", test), SPEC, baseline=True), SPEC,
                OUTPUT / "component-test-predictions.npz")
            new, _, _ = matching_predictions(OUTPUT / "component-test-predictions.npz", test)
            combined = mix_log_probabilities(old, new, selected["fraction"])
            np.savez_compressed(OUTPUT / "candidate-test-predictions.npz", logits=combined, labels=labels, clip_ids=ids)
            base, candidate = classification_metrics(labels, old), classification_metrics(labels, combined)
            uncertainty = paired_subject_intervals(labels, old, combined, [r[1].parent.parent.name for r in test])
            passed = (better(candidate, base) and candidate["accuracy"] > candidate["majority_accuracy"]
                and uncertainty["accuracy_delta_ci95"][0] > 0)
            comparison = {"baseline": base, "candidate": candidate, "paired_uncertainty": uncertainty,
                "eligible_for_runtime_verification": passed, "meets_configured_reference": candidate["accuracy"] >= .6359,
                "baseline_predictions_sha256": sha256(old_path)}
        if any(sha256(ACTIVE / n) != digest for n, digest in source["active_artifacts"].items()):
            raise ValueError("Active artifact changed")
        report = {"baseline_validation": baseline, "families": families, "selected": selected,
            "test_comparison": comparison, "promoted": False, "active_artifacts_unchanged": True,
            "decision": "Runtime verification required" if comparison["eligible_for_runtime_verification"] else "Keep current model"}
        save_json(OUTPUT / "report.json", report)
        save_json(OUTPUT / "status.json", {"phase": "complete", "decision": report["decision"], "updated_unix": time.time()})
        print(json.dumps({"decision": report["decision"], "families": [{"name": f["name"],
            "mean_validation": f["mean_validation"], "gate": f["stable_gate"]} for f in families]}, indent=2))


if __name__ == "__main__":
    main()
