"""Corrected full-data R3D then VideoMAE CUDA study with locked evaluation.

Never overwrites deployed artifacts. A successful gate produces an eligible
candidate for runtime verification, not an automatic, untested installation.
Run: .venv/Scripts/python -u -m scripts.train_engagement_backbones
"""
from __future__ import annotations

import argparse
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
from torch import nn
from torch.nn import functional as F
from torch.utils.data import DataLoader

from ai_services.engagement_video_model import EngagementVideoNet, VIDEO_MEAN, VIDEO_STD
from scripts.engagement_backbone_data import (
    ROOT, PixelDataset, baseline_cache, build_cache, cache_directory, inventory, save_json, sha256,
)
from scripts.model_quality import classification_metrics

ACTIVE = ROOT / "data/models/engagement"
DEFAULT_OUTPUT = ACTIVE / "backbone-study-20261014"
PRETRAINED = ROOT / "data/models/pretrained/videomae-base-kinetics"
SEEDS = (42, 89, 20261014)
SPECS = {
    "r3d-face": {"family": "r3d", "view": "face", "epochs": 12, "batch": 16, "accumulate": 1},
    "r3d-body": {"family": "r3d", "view": "raw", "epochs": 12, "batch": 16, "accumulate": 1},
    "videomae-body": {"family": "videomae", "view": "raw", "epochs": 10, "batch": 8, "accumulate": 2},
}


def better(candidate, baseline):
    """Do not trade away balanced performance or either scarce class."""
    return bool(candidate["accuracy"] > baseline["accuracy"]
        and candidate["macro_f1"] > baseline["macro_f1"]
        and candidate["balanced_accuracy"] >= baseline["balanced_accuracy"]
        and all(candidate["per_class_recall"][i] >= baseline["per_class_recall"][i] for i in (0, 1)))


def score(metrics):
    return .6 * metrics["accuracy"] + .4 * metrics["macro_f1"]


def selection_key(metrics, baseline):
    return (better(metrics, baseline), score(metrics))


def aggregate(runs):
    return {key: np.mean([r["validation"][key] for r in runs], axis=0).tolist()
            for key in ("accuracy", "macro_f1", "balanced_accuracy", "per_class_recall")}


def stable_family(runs, baseline):
    return (len(runs) == len(SEEDS) and {r["seed"] for r in runs} == set(SEEDS)
            and better(aggregate(runs), baseline)
            and sum(better(r["validation"], baseline) for r in runs) >= 2)


def paired_subject_intervals(labels, old_logits, new_logits, subjects, repeats=2000):
    """Resample participants, not correlated frames/clips, with a fixed seed."""
    labels, subjects = np.asarray(labels), np.asarray(subjects)
    old_correct = np.asarray(old_logits).argmax(1) == labels
    new_correct = np.asarray(new_logits).argmax(1) == labels
    groups = np.unique(subjects)
    counts = np.asarray([(subjects == g).sum() for g in groups])
    differences = np.asarray([(new_correct[subjects == g].astype(float)
                              - old_correct[subjects == g]).sum() for g in groups])
    rng = np.random.default_rng(20261014)
    chosen = rng.integers(0, len(groups), size=(repeats, len(groups)))
    deltas = differences[chosen].sum(1) / counts[chosen].sum(1)
    return {"accuracy_delta": float(new_correct.mean() - old_correct.mean()),
            "accuracy_delta_ci95": np.quantile(deltas, [.025, .975]).tolist(),
            "participants": len(groups), "resamples": repeats,
            "method": "paired participant-cluster bootstrap; historical test, not fresh external validation"}


def download_pretrained():
    from huggingface_hub import HfApi, snapshot_download
    PRETRAINED.mkdir(parents=True, exist_ok=True)
    receipt = PRETRAINED / "source.json"
    if receipt.exists():
        source = json.loads(receipt.read_text())
        for name, digest in source["files"].items():
            if sha256(PRETRAINED / name) != digest:
                raise ValueError(f"Pretrained checksum mismatch: {name}")
        return source
    repo = "MCG-NJU/videomae-base-finetuned-kinetics"
    revision = HfApi().model_info(repo).sha
    snapshot_download(repo, revision=revision, local_dir=str(PRETRAINED),
        allow_patterns=["config.json", "preprocessor_config.json", "model.safetensors", "README.md", "LICENSE*"])
    required = ("config.json", "preprocessor_config.json", "model.safetensors")
    source = {"repository": repo, "revision": revision, "license": "cc-by-nc-4.0",
              "files": {name: sha256(PRETRAINED / name) for name in required},
              "use": "Non-commercial graduation research; review before commercial redistribution"}
    save_json(receipt, source)
    return source


def map_videomae_checkpoint(state, expected):
    """HF4 q_bias/v_bias -> HF5 Linear biases; original key bias was zero."""
    mapped = dict(state)
    for name in list(mapped):
        if name.endswith(".q_bias") and name.removesuffix("q_bias") + "query.bias" in expected:
            prefix = name.removesuffix("q_bias")
            mapped[prefix + "query.bias"] = mapped.pop(name)
            mapped[prefix + "value.bias"] = mapped.pop(prefix + "v_bias")
            mapped[prefix + "key.bias"] = torch.zeros_like(mapped[prefix + "query.bias"])
    mapped.pop("classifier.weight", None)
    mapped.pop("classifier.bias", None)
    return mapped


class VideoMAECandidate(nn.Module):
    def __init__(self, pretrained=True):
        super().__init__()
        from transformers import VideoMAEConfig, VideoMAEForVideoClassification
        config = VideoMAEConfig.from_pretrained(str(PRETRAINED), local_files_only=True)
        config.num_labels = 4
        config.id2label = {i: str(i) for i in range(4)}
        config.label2id = {str(i): i for i in range(4)}
        config._attn_implementation = "sdpa"
        self.network = VideoMAEForVideoClassification(config)
        if pretrained:
            from safetensors.torch import load_file
            state = map_videomae_checkpoint(load_file(str(PRETRAINED / "model.safetensors")), self.network.state_dict())
            missing, unexpected = self.network.load_state_dict(state, strict=False)
            if set(missing) != {"classifier.weight", "classifier.bias"} or unexpected:
                raise ValueError(f"Unexpected pretrained mismatch: {missing=}, {unexpected=}")

    def forward(self, images):
        b, t, c, h, w = images.shape
        crop = images[:, :, :, :int(h * .9), int(w * .1):int(w * .9)]
        pixels = F.interpolate(crop.reshape(b * t, c, crop.shape[-2], crop.shape[-1]),
                               size=(224, 224), mode="bilinear", align_corners=False)
        return self.network(pixel_values=pixels.reshape(b, t, c, 224, 224)).logits


def make_model(spec, pretrained=True):
    if spec["family"] == "r3d":
        model = EngagementVideoNet(aligned_faces=spec["view"] == "face")
        if pretrained:
            model.load_state_dict(torch.load(ACTIVE / "model.pt", map_location="cpu", weights_only=True))
        # EngagementVideoNet repeats only eight-frame legacy input. All new
        # training inputs contain exactly sixteen different sampled frames.
        return model
    return VideoMAECandidate(pretrained)


def normalization(spec):
    if spec["family"] == "r3d":
        return VIDEO_MEAN, VIDEO_STD
    processor = json.loads((PRETRAINED / "preprocessor_config.json").read_text())
    return processor["image_mean"], processor["image_std"]


def prepare(frames, spec, augment=False):
    images = frames.cuda(non_blocking=True).permute(0, 1, 4, 2, 3).float().div_(255.)
    if augment:
        flip = torch.rand(len(images), device="cuda") < .5
        images[flip] = images[flip].flip(-1)
        brightness = torch.empty(len(images), 1, 1, 1, 1, device="cuda").uniform_(.9, 1.1)
        contrast = torch.empty_like(brightness).uniform_(.9, 1.1)
        means = images.mean((-2, -1), keepdim=True)
        images = ((images - means) * contrast + means).mul_(brightness).clamp_(0, 1)
    mean, std = normalization(spec)
    return (images - images.new_tensor(mean).view(1, 1, 3, 1, 1)) / images.new_tensor(std).view(1, 1, 3, 1, 1)


def loader(directory, spec, shuffle=False, baseline=False):
    dataset = PixelDataset(directory, spec["view"], baseline=baseline)
    result = DataLoader(dataset, batch_size=spec["batch"] * (1 if shuffle else 2),
        shuffle=shuffle, num_workers=2, pin_memory=True, persistent_workers=True)
    return result


@torch.inference_mode()
def evaluate(model, data, spec, destination=None):
    model.eval()
    logits, labels = [], []
    for frames, targets in data:
        with torch.autocast("cuda", dtype=torch.bfloat16):
            result = model(prepare(frames, spec))
        logits.append(result.float().cpu().numpy())
        labels.append(targets.numpy())
    logits, labels = np.concatenate(logits), np.concatenate(labels)
    if not np.isfinite(logits).all():
        raise ValueError("Nonfinite evaluation output")
    if destination is not None:
        np.savez_compressed(destination, logits=logits, labels=labels, clip_ids=np.asarray(data.dataset.ids))
    return classification_metrics(labels, logits)


def set_train_stage(model, spec, epoch):
    model.train()
    for name, parameter in model.named_parameters():
        head = name.startswith("backbone.fc") if spec["family"] == "r3d" else name.startswith("network.classifier")
        late = name.startswith("backbone.layer4") if spec["family"] == "r3d" else any(
            name.startswith(f"network.videomae.encoder.layer.{i}.") for i in (10, 11))
        parameter.requires_grad_(head or (epoch >= 2 and late) or epoch >= 3)
    # BatchNorm statistics from tiny batches are unstable; keep pretrained stats.
    for module in model.modules():
        if isinstance(module, nn.modules.batchnorm._BatchNorm):
            module.eval()
            for parameter in module.parameters():
                parameter.requires_grad_(False)


def train_trial(name, seed, directories, baseline, output):
    spec = SPECS[name]
    directory = output / f"{name}-seed{seed}"
    directory.mkdir(parents=True, exist_ok=True)
    if (directory / "result.json").exists():
        result = json.loads((directory / "result.json").read_text())
        if sha256(directory / "best.pt") != result["weights_sha256"]:
            raise ValueError("Completed checkpoint changed")
        return result
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    model = make_model(spec).cuda()
    if spec["family"] == "videomae":
        model.network.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    train = loader(directories["train"], spec, shuffle=True)
    validation = loader(directories["validation"], spec)
    head, backbone = [], []
    for key, parameter in model.named_parameters():
        (head if ".fc." in key or ".classifier." in key else backbone).append(parameter)
    optimizer = torch.optim.AdamW([{"params": backbone, "lr": 1e-5}, {"params": head, "lr": 1e-4}], weight_decay=.01)
    counts = np.bincount(train.dataset.labels, minlength=4)
    weights = torch.tensor((counts.mean() / np.maximum(counts, 1)) ** .25, device="cuda", dtype=torch.float32)
    weights /= weights.mean()
    weights.clamp_(.25, 4.)
    history, best, best_epoch, start_epoch = [], None, 0, 1
    resume = directory / "resume.pt"
    if resume.exists():
        # This is our local optimizer/RNG checkpoint, never downloaded pickle.
        saved = torch.load(resume, map_location="cpu", weights_only=False)
        model.load_state_dict(saved["model"])
        optimizer.load_state_dict(saved["optimizer"])
        history, best, best_epoch, start_epoch = saved["history"], saved["best"], saved["best_epoch"], saved["epoch"] + 1
        random.setstate(saved["python_rng"])
        np.random.set_state(saved["numpy_rng"])
        torch.set_rng_state(saved["torch_rng"])
        torch.cuda.set_rng_state_all(saved["cuda_rng"])
    started = time.perf_counter()
    save_json(output / "status.json", {"phase": "starting_trial", "model": name, "seed": seed,
        "pid": os.getpid(), "updated_unix": time.time()})
    print(f"TRAIN {name} seed={seed}, {len(train.dataset)} clips, CUDA={torch.cuda.get_device_name(0)}", flush=True)
    for epoch in range(start_epoch, spec["epochs"] + 1):
        set_train_stage(model, spec, epoch)
        for group, initial in zip(optimizer.param_groups, (1e-5, 1e-4)):
            group["lr"] = initial * (.1 + .9 * .5 * (1 + math.cos(math.pi * (epoch - 1) / spec["epochs"])))
        optimizer.zero_grad(set_to_none=True)
        losses = []
        epoch_started = time.perf_counter()
        torch.cuda.reset_peak_memory_stats()
        for step, (frames, targets) in enumerate(train):
            # Scale the last, possibly shorter, accumulation group correctly.
            group_start = step - step % spec["accumulate"]
            group_size = min(spec["accumulate"], len(train) - group_start)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                logits = model(prepare(frames, spec, True))
                loss = F.cross_entropy(logits, targets.cuda(non_blocking=True), weight=weights, label_smoothing=.02)
            if not torch.isfinite(loss):
                raise ValueError(f"Nonfinite loss: {name}/{seed}/{epoch}/{step}")
            (loss / group_size).backward()
            if (step + 1) % spec["accumulate"] == 0 or step + 1 == len(train):
                nn.utils.clip_grad_norm_(model.parameters(), 1.)
                optimizer.step()
                optimizer.zero_grad(set_to_none=True)
            losses.append(float(loss.detach()))
            if (step + 1) % 100 == 0:
                save_json(output / "status.json", {"phase": "training", "model": name, "seed": seed,
                    "epoch": epoch, "batch": step + 1, "batches": len(train),
                    "epoch_seconds": time.perf_counter()-epoch_started, "pid": os.getpid(),
                    "gpu_peak_gb": torch.cuda.max_memory_allocated()/1e9, "updated_unix": time.time()})
                print(f"STEP {name}/{seed} epoch={epoch} {step+1}/{len(train)} loss={np.mean(losses):.4f}", flush=True)
        metrics = evaluate(model, validation, spec)
        row = {"epoch": epoch, "loss": float(np.mean(losses)), "validation": metrics,
            "seconds": time.perf_counter()-epoch_started, "peak_gpu_gb": torch.cuda.max_memory_allocated()/1e9,
            "trainable_parameters": sum(p.numel() for p in model.parameters() if p.requires_grad)}
        history.append(row)
        print(f"EPOCH {name}/{seed} {json.dumps(row)}", flush=True)
        if best is None or selection_key(metrics, baseline) > selection_key(best, baseline):
            best, best_epoch = metrics, epoch
            temporary = directory / "best.pt.tmp"
            torch.save({k: v.detach().cpu() for k, v in model.state_dict().items()}, temporary)
            temporary.replace(directory / "best.pt")
        save_json(directory / "history.json", history)
        saved = {"epoch": epoch, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
            "history": history, "best": best, "best_epoch": best_epoch,
            "python_rng": random.getstate(), "numpy_rng": np.random.get_state(),
            "torch_rng": torch.get_rng_state(), "cuda_rng": torch.cuda.get_rng_state_all()}
        temporary = directory / "resume.pt.tmp"
        torch.save(saved, temporary)
        temporary.replace(resume)
        del saved
        if epoch - best_epoch >= 4:
            break
    model.load_state_dict(torch.load(directory / "best.pt", map_location="cpu", weights_only=True))
    metrics = evaluate(model, validation, spec, directory / "validation-predictions.npz")
    result = {"name": name, "seed": seed, "validation": metrics, "best_epoch": best_epoch,
        "epochs": len(history), "weights_sha256": sha256(directory / "best.pt"),
        "elapsed_seconds_this_invocation": time.perf_counter()-started,
        "history": history, "validation_gate": better(metrics, baseline)}
    save_json(directory / "result.json", result)
    del model, optimizer, train, validation
    gc.collect()
    torch.cuda.empty_cache()
    return result


def baseline_validation(directories, output):
    path = output / "baseline-validation.json"
    if path.exists():
        return json.loads(path.read_text())
    spec = SPECS["r3d-face"]
    model = make_model(spec).cuda()
    data = loader(directories["validation"], spec, baseline=True)
    metrics = evaluate(model, data, spec, output / "baseline-validation-predictions.npz")
    save_json(path, metrics)
    del model, data
    gc.collect()
    torch.cuda.empty_cache()
    print("BASELINE VALIDATION " + json.dumps(metrics), flush=True)
    return metrics


def final_evaluation(selected, rows, output):
    """Selection is saved before the test set is decoded or evaluated."""
    directory = cache_directory("test", rows["test"])
    if selected:
        build_cache("test", rows["test"])
    baseline_cache("test", rows["test"])
    model = make_model(SPECS["r3d-face"]).cuda()
    data = loader(directory, SPECS["r3d-face"], baseline=True)
    old = evaluate(model, data, SPECS["r3d-face"], output / "baseline-test-predictions.npz")
    baseline_ids = data.dataset.ids
    del model, data
    gc.collect()
    torch.cuda.empty_cache()
    if selected is None:
        result = {"baseline": old, "candidate": None, "eligible_for_runtime_verification": False,
                  "promoted": False, "test_clips": len(baseline_ids),
                  "reason": "No stable candidate passed validation; candidate test results remain unopened."}
        save_json(output / "test-comparison.json", result)
        return result
    spec = SPECS[selected["name"]]
    model = make_model(spec, pretrained=False).cuda()
    checkpoint = output / f"{selected['name']}-seed{selected['seed']}" / "best.pt"
    if sha256(checkpoint) != selected["weights_sha256"]:
        raise ValueError("Selected checkpoint changed after selection")
    model.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
    data = loader(directory, spec)
    if data.dataset.ids != baseline_ids:
        raise ValueError("Comparison requires identical clip IDs and ordering")
    new = evaluate(model, data, spec, output / "candidate-test-predictions.npz")
    with np.load(output / "baseline-test-predictions.npz") as a, np.load(output / "candidate-test-predictions.npz") as b:
        if not np.array_equal(a["clip_ids"], b["clip_ids"]) or not np.array_equal(a["labels"], b["labels"]):
            raise ValueError("Mismatched comparison records")
        interval = paired_subject_intervals(a["labels"], a["logits"], b["logits"],
            [row[1].parent.parent.name for row in rows["test"]])
    passed = (better(new, old) and new["accuracy"] > new["majority_accuracy"]
              and interval["accuracy_delta_ci95"][0] > 0)
    # No fallback to a runner-up using test results; this study's decision is final.
    result = {"baseline": old, "candidate": new, "eligible_for_runtime_verification": passed,
        "paired_uncertainty": interval,
        "configured_reference_accuracy": .6359, "published_resnet_tcn_reference": .639,
        "meets_configured_reference": new["accuracy"] >= .6359,
        "promoted": False, "test_clips": len(data.dataset),
        "reason": "Runtime compatibility and parity must pass before replacing any live artifact." if passed else "Candidate failed matched test gate; keep current model."}
    save_json(output / "test-comparison.json", result)
    print("TEST COMPARISON " + json.dumps(result), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--download-only", action="store_true")
    parser.add_argument("--probe", action="store_true", help="One CUDA forward/backward batch per architecture; no training experiment")
    args = parser.parse_args()
    if args.download_only:
        print(json.dumps(download_pretrained(), indent=2))
        return
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is required; will not silently train on CPU")
    torch.set_num_threads(4)
    torch.backends.cudnn.benchmark = True
    if args.probe:
        for name in ("r3d-face", "videomae-body"):
            spec = SPECS[name]
            model = make_model(spec).cuda()
            if spec["family"] == "videomae":
                model.network.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
            set_train_stage(model, spec, 3)
            size = 112 if spec["view"] == "face" else 224
            frames = torch.randint(0, 255, (spec["batch"], 16, size, size, 3), dtype=torch.uint8)
            torch.cuda.reset_peak_memory_stats()
            timings = []
            for _ in range(3):
                model.zero_grad(set_to_none=True)
                start = time.perf_counter()
                with torch.autocast("cuda", dtype=torch.bfloat16):
                    logits = model(prepare(frames, spec))
                    loss = F.cross_entropy(logits, torch.zeros(spec["batch"], dtype=torch.long, device="cuda"))
                loss.backward()
                torch.cuda.synchronize()
                timings.append(time.perf_counter()-start)
            print(json.dumps({"probe": name, "shape": list(logits.shape), "batch_seconds": timings,
                "peak_gb": torch.cuda.max_memory_allocated()/1e9, "finite": bool(torch.isfinite(loss))}), flush=True)
            del model, frames, logits, loss
            gc.collect()
            torch.cuda.empty_cache()
        return
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output / "report.json").exists():
        raise RuntimeError("Study already completed; do not retune against its test results")
    lock = output / "run.lock"
    # Windows kernel file locking releases on crash; prevents two live writers.
    import msvcrt
    with lock.open("a+b") as lock_file:
        lock_file.seek(0)
        if not lock_file.read(1):
            lock_file.write(b"0")
            lock_file.flush()
        lock_file.seek(0)
        msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        started = time.perf_counter()
        try:
            rows = inventory()
            protocol = {"version": 1, "seeds": list(SEEDS), "specs": SPECS,
                "active_weights_sha256": sha256(ACTIVE / "model.pt"),
                "active_artifacts": {n: sha256(ACTIVE / n) for n in ("model.pt", "model.ts", "metadata.json")},
                "source_sha256": {p.name: sha256(p) for p in (Path(__file__), Path(__file__).with_name("engagement_backbone_data.py"))},
                "inventory": {s: {"clips": len(r), "fingerprint": cache_directory(s, r).name,
                    "distribution": np.bincount([x[2][1] for x in r], minlength=4).tolist()} for s, r in rows.items()},
                "pretrained": download_pretrained(), "gpu": torch.cuda.get_device_name(0),
                "torch": torch.__version__, "selection": "R3D face/body seed42 screening; winner replicated, then VideoMAE three seeds. Choose family on validation mean only; choose eligible seed on validation only. Test selected candidate once.",
                "training": "Current R3D initialization; pretrained K400 VideoMAE; CE inverse-frequency exponent .25; no oversampling; head epoch1, late layers epoch2, whole backbone epoch3+; frozen BatchNorm; bf16; patience4; effective batch16",
                "promotion": "Strictly higher accuracy and macro-F1, nondecreasing balanced accuracy and class0/class1 recall on validation and matched test; >=2/3 seeds and mean pass validation; paired participant bootstrap test accuracy delta 95% lower bound >0; no automatic promotion before runtime verification",
                "limitations": ["Previously examined official test is a historical regression set, not a fresh external test", "Only four class0 test clips", "Assistive opt-in only; no grading or discipline"]}
            protocol_path = output / "protocol.json"
            if protocol_path.exists() and json.loads(protocol_path.read_text()) != protocol:
                raise ValueError("Protocol/source/model/inventory changed; preserve the study and use a new output directory")
            save_json(protocol_path, protocol)
            save_json(output / "status.json", {"phase": "preparing_data", "pid": os.getpid(), "updated_unix": time.time()})
            directories = {s: build_cache(s, rows[s]) for s in ("train", "validation")}
            baseline_cache("validation", rows["validation"])
            save_json(output / "status.json", {"phase": "baseline_validation", "pid": os.getpid(), "updated_unix": time.time()})
            baseline = baseline_validation(directories, output)
            screening = [train_trial(n, SEEDS[0], directories, baseline, output) for n in ("r3d-face", "r3d-body")]
            chosen = max(screening, key=lambda r: selection_key(r["validation"], baseline))
            r3d_runs = [chosen] + [train_trial(chosen["name"], s, directories, baseline, output) for s in SEEDS[1:]]
            videomae_runs = [train_trial("videomae-body", s, directories, baseline, output) for s in SEEDS]
            families = [{"name": chosen["name"], "runs": r3d_runs}, {"name": "videomae-body", "runs": videomae_runs}]
            for family in families:
                family["mean_validation"] = aggregate(family["runs"])
                family["stable_gate"] = stable_family(family["runs"], baseline)
            eligible = [f for f in families if f["stable_gate"]]
            selected = None
            if eligible:
                family = max(eligible, key=lambda f: score(f["mean_validation"]))
                selected = max((r for r in family["runs"] if better(r["validation"], baseline)),
                               key=lambda r: score(r["validation"]))
            save_json(output / "selection.json", {"families": families, "selected": selected, "test_opened": False})
            save_json(output / "status.json", {"phase": "final_evaluation", "pid": os.getpid(), "updated_unix": time.time()})
            comparison = final_evaluation(selected, rows, output)
            unchanged = all(sha256(ACTIVE / n) == digest for n, digest in protocol["active_artifacts"].items())
            if not unchanged:
                raise RuntimeError("Deployed weights changed during the study; do not promote")
            report = {"baseline_validation": baseline, "families": families, "selected": selected,
                "test_comparison": comparison, "deployed_weights_unchanged": unchanged, "promoted": False,
                "seconds_this_invocation": time.perf_counter()-started,
                "decision": "Candidate awaits runtime verification" if comparison and comparison["eligible_for_runtime_verification"] else "Keep current model; no candidate passed every gate"}
            save_json(output / "report.json", report)
            save_json(output / "status.json", {"phase": "complete", "decision": report["decision"], "updated_unix": time.time()})
            print("COMPLETE " + report["decision"], flush=True)
        except BaseException as exc:
            save_json(output / "status.json", {"phase": "failed", "error": str(exc), "updated_unix": time.time(), "pid": os.getpid()})
            traceback.print_exc()
            raise


if __name__ == "__main__":
    main()
