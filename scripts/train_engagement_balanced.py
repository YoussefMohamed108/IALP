"""Bounded long-tail R3D study; never writes active model files.

Two train-prior logit-adjusted losses, three seeds each. Completed studies are
immutable. Candidate test predictions are opened only after stable validation.
"""
import gc
import json
import math
import os
from pathlib import Path
import random
import time
import traceback

import numpy as np
import torch
from torch.nn import functional as F

from scripts.engagement_backbone_data import (
    ROOT, baseline_cache, cache_directory, inventory, save_json, sha256,
)
from scripts.model_quality import classification_metrics
from scripts.train_engagement_backbones import (
    ACTIVE, SEEDS, aggregate, better, evaluate, loader, make_model,
    paired_subject_intervals, prepare, score, selection_key, set_train_stage, stable_family,
)

OUTPUT = ACTIVE / "balanced-study-20261014"
SPEC = {"family": "r3d", "view": "face", "batch": 16}
TAUS = (0.5, 1.0)
MAX_EPOCHS = 12
PATIENCE = 4


def adjusted_loss(logits, targets, counts, tau):
    """Menon et al.: CE(z + tau*log(train prior), y), not post-hoc subtraction.

Use natural sampling, without a second class weight/oversampling correction.
Inference uses unadjusted logits; all class priors come from training only.
"""
    counts = torch.as_tensor(counts, dtype=torch.float32, device=logits.device)
    if counts.shape != (4,) or torch.any(counts <= 0):
        raise ValueError("All four training classes must be represented")
    log_prior = (counts / counts.sum()).log()
    return F.cross_entropy(logits.float() + tau * log_prior, targets)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_weights(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    torch.save(value, temporary)
    temporary.replace(path)


def run_trial(tau, seed, directories, baseline):
    name = f"r3d-face8-logit{tau:g}"
    directory = OUTPUT / f"{name}-seed{seed}"
    directory.mkdir(exist_ok=True)
    if (directory / "result.json").exists():
        result = read(directory / "result.json")
        if sha256(directory / "best.pt") != result["weights_sha256"]:
            raise ValueError("Completed checkpoint changed")
        return result
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    model = make_model(SPEC).cuda()
    train = loader(directories["train"], SPEC, shuffle=True, baseline=True)
    validation = loader(directories["validation"], SPEC, baseline=True)
    counts = np.bincount(train.dataset.labels, minlength=4)
    head, backbone = [], []
    for key, parameter in model.named_parameters():
        (head if ".fc." in key else backbone).append(parameter)
    optimizer = torch.optim.AdamW([
        {"params": backbone, "lr": 1e-5}, {"params": head, "lr": 1e-4}], weight_decay=.01)
    history, best, best_epoch, start_epoch = [], None, 0, 1
    resume = directory / "resume.pt"
    if resume.exists():
        # Trusted locally generated checkpoint, never a downloaded pickle.
        saved = torch.load(resume, map_location="cpu", weights_only=False)
        model.load_state_dict(saved["model"])
        optimizer.load_state_dict(saved["optimizer"])
        history, best, best_epoch = saved["history"], saved["best"], saved["best_epoch"]
        start_epoch = saved["epoch"] + 1
        random.setstate(saved["python_rng"])
        np.random.set_state(saved["numpy_rng"])
        torch.set_rng_state(saved["torch_rng"])
        torch.cuda.set_rng_state_all(saved["cuda_rng"])
        del saved
    started = time.perf_counter()
    print(f"TRAIN {name}/{seed}, CUDA={torch.cuda.get_device_name(0)}", flush=True)
    for epoch in range(start_epoch, MAX_EPOCHS + 1):
        if best_epoch and epoch - 1 - best_epoch >= PATIENCE:
            break
        set_train_stage(model, SPEC, epoch)
        for group, initial in zip(optimizer.param_groups, (1e-5, 1e-4)):
            group["lr"] = initial * (.1 + .9 * .5 * (1 + math.cos(math.pi * (epoch - 1) / MAX_EPOCHS)))
        losses = []
        tick = time.perf_counter()
        torch.cuda.reset_peak_memory_stats()
        for step, (frames, targets) in enumerate(train):
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                logits = model(prepare(frames, SPEC, True))
            loss = adjusted_loss(logits, targets.cuda(non_blocking=True), counts, tau)
            if not torch.isfinite(loss):
                raise ValueError("Nonfinite loss")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.)
            optimizer.step()
            losses.append(float(loss.detach()))
            if (step + 1) % 100 == 0:
                save_json(OUTPUT / "status.json", {"phase": "training", "name": name,
                    "seed": seed, "epoch": epoch, "batch": step + 1, "batches": len(train),
                    "pid": os.getpid(), "updated_unix": time.time()})
        measured = evaluate(model, validation, SPEC)
        history.append({"epoch": epoch, "loss": float(np.mean(losses)), "validation": measured,
            "seconds": time.perf_counter() - tick, "peak_gpu_gb": torch.cuda.max_memory_allocated() / 1e9})
        if best is None or selection_key(measured, baseline) > selection_key(best, baseline):
            best, best_epoch = measured, epoch
            atomic_weights(directory / "best.pt", {k: v.detach().cpu() for k, v in model.state_dict().items()})
        save_json(directory / "history.json", history)
        atomic_weights(resume, {"epoch": epoch, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
            "history": history, "best": best, "best_epoch": best_epoch, "python_rng": random.getstate(),
            "numpy_rng": np.random.get_state(), "torch_rng": torch.get_rng_state(), "cuda_rng": torch.cuda.get_rng_state_all()})
        print(f"EPOCH {name}/{seed} {json.dumps(history[-1])}", flush=True)
    model.load_state_dict(torch.load(directory / "best.pt", map_location="cpu", weights_only=True))
    measured = evaluate(model, validation, SPEC, directory / "validation-predictions.npz")
    result = {"name": name, "seed": seed, "tau": tau, "validation": measured,
        "validation_gate": better(measured, baseline), "best_epoch": best_epoch, "epochs": len(history),
        "weights_sha256": sha256(directory / "best.pt"), "seconds_this_invocation": time.perf_counter() - started}
    save_json(directory / "result.json", result)
    del model, optimizer, train, validation
    gc.collect()
    torch.cuda.empty_cache()
    return result


def final_test(selected, rows, baseline_test):
    if selected is None:
        return {"candidate": None, "baseline": baseline_test, "eligible_for_runtime_verification": False,
            "reason": "No stable validation candidate; candidate test not opened", "promoted": False}
    directory = cache_directory("test", rows["test"])
    baseline_cache("test", rows["test"])
    data = loader(directory, SPEC, baseline=True)
    model = make_model(SPEC).cuda()
    old = evaluate(model, data, SPEC, OUTPUT / "baseline-test-predictions.npz")
    checkpoint = OUTPUT / f"{selected['name']}-seed{selected['seed']}" / "best.pt"
    if sha256(checkpoint) != selected["weights_sha256"]:
        raise ValueError("Selected checkpoint changed")
    model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
    new = evaluate(model, data, SPEC, OUTPUT / "candidate-test-predictions.npz")
    with np.load(OUTPUT / "baseline-test-predictions.npz") as a, np.load(OUTPUT / "candidate-test-predictions.npz") as b:
        if not np.array_equal(a["clip_ids"], b["clip_ids"]) or not np.array_equal(a["labels"], b["labels"]):
            raise ValueError("Paired evaluation identity mismatch")
        uncertainty = paired_subject_intervals(a["labels"], a["logits"], b["logits"],
            [r[1].parent.parent.name for r in rows["test"]])
    eligible = (better(new, old) and new["accuracy"] > new["majority_accuracy"]
                and uncertainty["accuracy_delta_ci95"][0] > 0)
    return {"baseline": old, "candidate": new, "paired_uncertainty": uncertainty,
        "eligible_for_runtime_verification": eligible, "promoted": False,
        "meets_configured_reference": new["accuracy"] >= .6359}


def main():
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required; no CPU training fallback")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if (OUTPUT / "report.json").exists():
        raise RuntimeError("Completed study is immutable; do not rerun")
    import msvcrt
    with (OUTPUT / "run.lock").open("a+b") as stream:
        stream.seek(0)
        if not stream.read(1):
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        started = time.perf_counter()
        try:
            torch.set_num_threads(4)
            torch.backends.cudnn.benchmark = True
            rows = inventory()
            previous = ACTIVE / "backbone-study-20261014"
            old_protocol = read(previous / "protocol.json")
            active_hashes = {n: sha256(ACTIVE / n) for n in ("model.pt", "model.ts", "metadata.json")}
            if active_hashes != old_protocol["active_artifacts"]:
                raise ValueError("Baseline changed since previous audit")
            source_files = [Path(__file__), ROOT / "scripts/train_engagement_backbones.py",
                ROOT / "scripts/engagement_backbone_data.py", ROOT / "scripts/build_engagement_face_cache.py",
                ROOT / "scripts/train_engagement_model.py", ROOT / "scripts/model_quality.py",
                ROOT / "ai_services/engagement_video_model.py"]
            protocol = {"version": 1, "seeds": list(SEEDS), "tau": list(TAUS), "epochs": MAX_EPOCHS,
                "patience": PATIENCE, "active_artifacts": active_hashes,
                "source_sha256": {str(p.relative_to(ROOT)): sha256(p) for p in source_files},
                "inventory": {s: {"clips": len(v), "fingerprint": cache_directory(s, v).name,
                    "distribution": np.bincount([r[2][1] for r in v], minlength=4).tolist()} for s, v in rows.items()},
                "gpu": torch.cuda.get_device_name(0), "torch": str(torch.__version__),
                "frames": 8, "sampling": "Native YuNet 8 samples over 6%-94%, legacy repeat to 16 inside network",
                "loss": "CE(logits + tau*log(training prior), labels); natural sampling, no additional weights or smoothing",
                "training": "Current weights; head/late/full progressive unfreeze; frozen BN; AdamW 1e-5 backbone/1e-4 head; wd .01; cosine; BF16; batch16",
                "selection": "Same strict nonregression gate; >=2/3 seeds and family mean pass; choose family/seed on validation only",
                "test_gate": "Matched IDs, nonregression, beat majority, paired participant bootstrap 95% delta lower bound >0; no automatic promotion",
                "reference": "https://arxiv.org/abs/2007.07314",
                "limitations": ["Validation repeatedly used for development", "Test is historical, not fresh", "Only 4 class0 test clips"]}
            if protocol["inventory"] != old_protocol["inventory"]:
                raise ValueError("Data inventory changed")
            if (OUTPUT / "protocol.json").exists() and read(OUTPUT / "protocol.json") != protocol:
                raise ValueError("Protocol changed during experiment")
            save_json(OUTPUT / "protocol.json", protocol)
            save_json(OUTPUT / "status.json", {"phase": "cache_preparation", "pid": os.getpid(), "updated_unix": time.time()})
            directories = {s: cache_directory(s, rows[s]) for s in ("train", "validation")}
            for split in directories:
                baseline_cache(split, rows[split])
            model = make_model(SPEC).cuda()
            baseline = evaluate(model, loader(directories["validation"], SPEC, baseline=True), SPEC,
                OUTPUT / "baseline-validation-predictions.npz")
            save_json(OUTPUT / "baseline-validation.json", baseline)
            del model
            gc.collect()
            torch.cuda.empty_cache()
            families = []
            for tau in TAUS:
                runs = [run_trial(tau, seed, directories, baseline) for seed in SEEDS]
                families.append({"name": runs[0]["name"], "runs": runs, "mean_validation": aggregate(runs),
                    "stable_gate": stable_family(runs, baseline)})
            eligible = [f for f in families if f["stable_gate"]]
            selected = None
            if eligible:
                family = max(eligible, key=lambda f: score(f["mean_validation"]))
                selected = max((r for r in family["runs"] if r["validation_gate"]), key=lambda r: score(r["validation"]))
            save_json(OUTPUT / "selection.json", {"families": families, "selected": selected})
            # Historical baseline may be reported even if no candidate qualifies.
            comparison = final_test(selected, rows, read(previous / "test-comparison.json")["baseline"])
            save_json(OUTPUT / "test-comparison.json", comparison)
            if any(sha256(ACTIVE / n) != digest for n, digest in active_hashes.items()):
                raise ValueError("Active artifact changed during study")
            report = {"baseline_validation": baseline, "families": families, "selected": selected,
                "test_comparison": comparison, "active_artifacts_unchanged": True, "promoted": False,
                "seconds": time.perf_counter() - started,
                "decision": "Runtime verification required" if comparison["eligible_for_runtime_verification"] else "Keep current model"}
            save_json(OUTPUT / "report.json", report)
            save_json(OUTPUT / "status.json", {"phase": "complete", "decision": report["decision"], "updated_unix": time.time()})
            print("COMPLETE " + report["decision"], flush=True)
        except BaseException as error:
            save_json(OUTPUT / "status.json", {"phase": "failed", "error": str(error), "pid": os.getpid(), "updated_unix": time.time()})
            traceback.print_exc()
            raise


if __name__ == "__main__":
    main()
