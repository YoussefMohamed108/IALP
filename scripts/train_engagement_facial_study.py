"""Fixed six-run CUDA facial/ordinal study; no automatic model promotion."""
from datetime import datetime, timezone
import gc
import json
import math
import os
from pathlib import Path
import random
import subprocess
import time
import traceback

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from ai_services.engagement_facial_temporal import FacialEncoder, OrdinalEvidence, feature_statistics, supervised_contrastive
from scripts.engagement_backbone_data import ROOT, PixelDataset, cache_directory, inventory, save_json, sha256
from scripts.engagement_facial_features import FRAMES, SPAN, NAMES
from scripts.model_quality import classification_metrics
from scripts.prepare_engagement_facial_sequences import CACHE, verify_cache, dependency
from scripts.train_engagement_backbones import make_model, prepare, better, selection_key, aggregate, stable_family, score, paired_subject_intervals

ACTIVE = ROOT / "data/models/engagement"
OUTPUT = ACTIVE / "facial-sequence-study-20261014"
PREVIOUS = ACTIVE / "cmose-transfer-study-20261014"
SEEDS = (42, 89, 20261014)
CONDITIONS = ("daisee-only", "cmose-facial-transfer")
PRETRAIN_EPOCHS, STEPS, HEAD_EPOCHS, PATIENCE, BATCH = 15, 42, 40, 8, 128
PROTOCOL_DOC = ROOT / "docs/ENGAGEMENT_FACIAL_SEQUENCE_PROTOCOL_2026-10-14.md"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def status(phase, **values):
    save_json(OUTPUT / "status.json", {"phase": phase, "pid": os.getpid(), "updated_unix": time.time(), **values})


def arrays(path):
    with np.load(path, allow_pickle=False) as stored:
        return {name: stored[name].copy() for name in stored.files}


def save_state(path, values):
    temporary = path.with_suffix(".tmp")
    torch.save(values, temporary)
    temporary.replace(path)


def resume_state(path, encoder, head, optimizer, stage, epoch, history, best, best_epoch):
    save_state(path, {"encoder": encoder.state_dict(), "head": head.state_dict() if head else None,
        "optimizer": optimizer.state_dict(), "stage": stage, "epoch": epoch, "history": history, "best": best,
        "best_epoch": best_epoch, "rng": torch.get_rng_state(), "cuda_rng": torch.cuda.get_rng_state_all()})


def restore_rng(saved):
    torch.set_rng_state(saved["rng"])
    torch.cuda.set_rng_state_all(saved["cuda_rng"])


def augment(value, std):
    output = value.clone()
    shift = int(torch.randint(-2, 3, (1,), device="cuda"))
    if shift:
        output = torch.roll(output, shift, dims=1)
        if shift > 0:
            output[:, :shift] = 0
        else:
            output[:, shift:] = 0
    mask = output[:, :, -1:]
    output[:, :, :25] += torch.randn_like(output[:, :, :25]) * std[:25] * .02 * mask
    output[:, :, 25:50] = 0
    output[:, 1:, 25:50] = (output[:, 1:, :25] - output[:, :-1, :25]) / (SPAN / (FRAMES - 1)) * mask[:, 1:] * mask[:, :-1]
    return output


def balanced_batch(tx, ty, sx, sy, transfer):
    examples, labels = [], []
    for label in range(4):
        count = 16 if transfer else 32
        candidates = torch.where(ty == label)[0]
        indices = candidates[torch.randint(len(candidates), (count,), device="cuda")]
        examples.append(tx[indices])
        labels.append(torch.full((count,), label, device="cuda", dtype=torch.long))
        if transfer:
            candidates = torch.where(sy == label)[0]
            indices = candidates[torch.randint(len(candidates), (16,), device="cuda")]
            examples.append(sx[indices])
            labels.append(torch.full((16,), label, device="cuda", dtype=torch.long))
    return torch.cat(examples), torch.cat(labels)


@torch.inference_mode()
def representations(encoder, values):
    encoder.eval()
    return torch.cat([encoder.representation(batch) for batch in values.split(256)])


@torch.inference_mode()
def prediction(head, representation, spatial, old_logits, tracking):
    head.eval()
    return torch.cat([head(representation[i:i+512], spatial[i:i+512], old_logits[i:i+512], tracking[i:i+512])[0]
                      for i in range(0, len(representation), 512)]).cpu().numpy()


def run_trial(condition, seed, data, baseline):
    directory = OUTPUT / f"{condition}-seed{seed}"
    directory.mkdir(exist_ok=True)
    if (directory / "result.json").exists():
        completed = read(directory / "result.json")
        if sha256(directory / "best.pt") != completed["weights_sha256"]:
            raise ValueError("Completed trial changed")
        return completed
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    tx, ty, vx, vy, sx, sy, spatial, old, val_spatial, val_old = data
    mean, std = feature_statistics(tx)
    encoder = FacialEncoder(mean, std).cuda()
    resume = directory / "resume.pt"
    saved = torch.load(resume, map_location="cpu", weights_only=False) if resume.exists() else None  # own local optimizer/RNG
    if saved:
        encoder.load_state_dict(saved["encoder"])
    history, best, best_epoch = (saved["history"], saved["best"], saved["best_epoch"]) if saved else ([], None, 0)
    started = time.perf_counter()
    if saved is None or saved["stage"] == "representation":
        optimizer = torch.optim.AdamW(encoder.parameters(), lr=.0003, weight_decay=.01)
        start = 1
        if saved:
            optimizer.load_state_dict(saved["optimizer"])
            restore_rng(saved)
            start = saved["epoch"] + 1
        for epoch in range(start, PRETRAIN_EPOCHS + 1):
            encoder.train()
            losses = []
            for _ in range(STEPS):
                value, labels = balanced_batch(tx, ty, sx, sy, condition == "cmose-facial-transfer")
                optimizer.zero_grad(set_to_none=True)
                views = torch.cat((augment(value, std), augment(value, std)))
                loss = supervised_contrastive(encoder(views), labels.repeat(2))
                if not torch.isfinite(loss):
                    raise ValueError("Nonfinite representation loss")
                loss.backward()
                nn.utils.clip_grad_norm_(encoder.parameters(), 1.)
                optimizer.step()
                losses.append(float(loss.detach()))
            resume_state(resume, encoder, None, optimizer, "representation", epoch, history, best, best_epoch)
            status("representation_training", condition=condition, seed=seed, epoch=epoch)
            print(f"REPRESENTATION {condition}/{seed} epoch={epoch} loss={np.mean(losses):.4f}", flush=True)
        saved = None
    encoder.eval().requires_grad_(False)
    tz, vz = representations(encoder, tx), representations(encoder, vx)
    prior = torch.bincount(ty, minlength=4).float() / len(ty)
    head = OrdinalEvidence(prior, spatial.mean(0), spatial.std(0).clamp_min(.05)).cuda()
    tracking, val_tracking = tx[:, :, -1].mean(1), vx[:, :, -1].mean(1)
    initial = prediction(head, vz, val_spatial, val_old, val_tracking)
    if not np.allclose(initial, val_old.cpu().numpy(), atol=1e-4, rtol=1e-5):
        raise ValueError("Ordinal evidence initialization changed baseline logits")
    optimizer = torch.optim.AdamW(head.parameters(), lr=.0003, weight_decay=.01)
    start = 1
    if saved and saved["stage"] == "evidence":
        head.load_state_dict(saved["head"])
        optimizer.load_state_dict(saved["optimizer"])
        restore_rng(saved)
        start = saved["epoch"] + 1
    counts = torch.bincount(ty, minlength=4).float()
    weights = (counts.mean() / counts).pow(.25)
    weights /= weights.mean()
    ordinal_targets = (ty[:, None] > torch.arange(3, device="cuda")).float()
    positives = ordinal_targets.sum(0)
    positive_weights = ((len(ty) - positives) / positives).sqrt().clamp(.25, 4.)
    teacher = F.softmax(old / 2, dim=-1)
    for epoch in range(start, HEAD_EPOCHS + 1):
        if best_epoch and epoch - best_epoch > PATIENCE:
            break
        head.train()
        losses = []
        for indices in torch.randperm(len(tx), device="cuda").split(BATCH):
            optimizer.zero_grad(set_to_none=True)
            logits, cumulative = head(tz[indices], spatial[indices], old[indices], tracking[indices])
            loss = F.cross_entropy(logits, ty[indices], weight=weights)
            loss += .2 * F.binary_cross_entropy_with_logits(cumulative, ordinal_targets[indices], pos_weight=positive_weights)
            loss += .1 * 4 * F.kl_div(F.log_softmax(logits / 2, dim=-1), teacher[indices], reduction="batchmean")
            if not torch.isfinite(loss):
                raise ValueError("Nonfinite ordinal evidence loss")
            loss.backward()
            nn.utils.clip_grad_norm_(head.parameters(), 1.)
            optimizer.step()
            losses.append(float(loss.detach()))
        logits = prediction(head, vz, val_spatial, val_old, val_tracking)
        metrics = classification_metrics(vy.cpu().numpy(), logits)
        history.append({"epoch": epoch, "loss": float(np.mean(losses)), "validation": metrics})
        if best is None or selection_key(metrics, baseline) > selection_key(best, baseline):
            best, best_epoch = metrics, epoch
            save_state(directory / "best.pt", {"encoder": {key: value.cpu() for key, value in encoder.state_dict().items()},
                "head": {key: value.detach().cpu() for key, value in head.state_dict().items()}})
        save_json(directory / "history.json", history)
        resume_state(resume, encoder, head, optimizer, "evidence", epoch, history, best, best_epoch)
        status("evidence_training", condition=condition, seed=seed, epoch=epoch, best_epoch=best_epoch)
        print(f"EVIDENCE {condition}/{seed} epoch={epoch} acc={metrics['accuracy']:.5f} f1={metrics['macro_f1']:.5f} gate={better(metrics, baseline)}", flush=True)
    selected = torch.load(directory / "best.pt", map_location="cpu", weights_only=True)
    head.load_state_dict(selected["head"])
    logits = prediction(head, vz, val_spatial, val_old, val_tracking)
    metrics = classification_metrics(vy.cpu().numpy(), logits)
    np.savez_compressed(directory / "validation-predictions.npz", logits=logits, labels=vy.cpu().numpy(),
        clip_ids=data.clip_ids if hasattr(data, "clip_ids") else arrays(CACHE / "validation.npz")["clip_ids"])
    result = {"name": condition, "seed": seed, "validation": metrics, "validation_gate": better(metrics, baseline),
        "representation_epochs": PRETRAIN_EPOCHS, "evidence_epochs": len(history), "best_epoch": best_epoch,
        "weights_sha256": sha256(directory / "best.pt"), "seconds_this_invocation": time.perf_counter() - started}
    save_json(directory / "result.json", result)
    del encoder, head, optimizer, tz, vz
    gc.collect()
    torch.cuda.empty_cache()
    return result


@torch.inference_mode()
def test_spatial(rows):
    destination = OUTPUT / "test-spatial.npz"
    if destination.exists():
        return arrays(destination)
    spec = {"family": "r3d", "view": "face", "batch": 16}
    model = make_model(spec).cuda().float().eval()
    dataset = PixelDataset(cache_directory("test", rows), "face", baseline=True)
    if dataset.ids != [row[0] for row in rows]:
        raise ValueError("Test spatial identities changed")
    captured, embeddings, predictions = [], [], []
    hook = model.backbone.avgpool.register_forward_hook(lambda module, args, value: captured.append(value.flatten(1)))
    for pixels, labels in torch.utils.data.DataLoader(dataset, batch_size=32, shuffle=False, num_workers=0):
        captured.clear()
        logits = model(prepare(pixels, spec))
        embeddings.append(captured[0].cpu().numpy())
        predictions.append(logits.cpu().numpy())
    hook.remove()
    result = {"features": np.concatenate(embeddings), "baseline_logits": np.concatenate(predictions),
        "labels": dataset.labels, "clip_ids": np.asarray(dataset.ids), "subjects": np.asarray([row[1].parent.parent.name for row in rows])}
    np.savez_compressed(destination, **result)
    del model
    torch.cuda.empty_cache()
    return result


def main():
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required; no CPU training fallback")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if (OUTPUT / "report.json").exists():
        raise RuntimeError("Completed experiment is immutable")
    import msvcrt
    with (OUTPUT / "run.lock").open("a+b") as lock:
        lock.seek(0)
        if not lock.read(1):
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        started = time.perf_counter()
        try:
            torch.set_num_threads(4)
            torch.backends.cuda.matmul.allow_tf32 = False
            torch.backends.cudnn.allow_tf32 = False
            rows = inventory()
            active = {name: sha256(ACTIVE / name) for name in ("model.pt", "model.ts", "metadata.json")}
            if active != read(PREVIOUS / "protocol.json")["active_artifacts"]:
                raise ValueError("Baseline model changed")
            raw, spatial = {}, {}
            for split in ("train", "validation"):
                verify_cache(CACHE / f"{split}.npz", rows[split])
                raw[split] = arrays(CACHE / f"{split}.npz")
                spatial[split] = arrays(PREVIOUS / f"{split}-features.npz")
                receipt = read(PREVIOUS / f"{split}-features.json")
                if receipt["sha256"] != sha256(PREVIOUS / f"{split}-features.npz") or receipt["active_weights"] != active["model.pt"]:
                    raise ValueError("Audited spatial features changed")
                for key in ("clip_ids", "labels", "subjects"):
                    if not np.array_equal(raw[split][key], spatial[split][key]):
                        raise ValueError("Facial and spatial target identities disagree")
            source = arrays(CACHE / "cmose-train.npz")
            if sha256(CACHE / "cmose-train.npz") != read(CACHE / "cmose-train.json")["sha256"] or (np.bincount(source["labels"], minlength=4) == 0).any():
                raise ValueError("Invalid source cache or missing class")
            sources = [Path(__file__), ROOT / "ai_services/engagement_facial_temporal.py", ROOT / "scripts/engagement_facial_features.py",
                ROOT / "scripts/prepare_engagement_facial_sequences.py", ROOT / "scripts/train_engagement_backbones.py",
                ROOT / "scripts/engagement_backbone_data.py", ROOT / "scripts/model_quality.py"]
            protocol = {"seeds": list(SEEDS), "conditions": list(CONDITIONS), "active_artifacts": active,
                "document_sha256": sha256(PROTOCOL_DOC), "source_sha256": {str(path.relative_to(ROOT)): sha256(path) for path in sources},
                "datasets": {name: sha256(CACHE / f"{name}.npz") for name in ("train", "validation", "cmose-train")},
                "source_exclusions_sha256": sha256(CACHE / "cmose-exclusions.json"), "extractor_binary_sha256": sha256(dependency()),
                "device": torch.cuda.get_device_name(0), "torch": str(torch.__version__), "precision": "float32, TF32 disabled",
                "frames": FRAMES, "span": SPAN, "schema": list(NAMES), "pretraining_epochs": PRETRAIN_EPOCHS,
                "pretraining_steps": STEPS, "head_max_epochs": HEAD_EPOCHS, "patience": PATIENCE, "batch": BATCH}
            if (OUTPUT / "protocol.json").exists() and read(OUTPUT / "protocol.json") != protocol:
                raise ValueError("Locked study protocol changed")
            save_json(OUTPUT / "protocol.json", protocol)
            baseline = classification_metrics(raw["validation"]["labels"], spatial["validation"]["baseline_logits"])
            save_json(OUTPUT / "baseline-validation.json", baseline)
            convert = lambda value: torch.as_tensor(value, device="cuda")
            data = tuple(convert(value) for value in (raw["train"]["features"], raw["train"]["labels"], raw["validation"]["features"],
                raw["validation"]["labels"], source["features"], source["labels"], spatial["train"]["features"], spatial["train"]["baseline_logits"],
                spatial["validation"]["features"], spatial["validation"]["baseline_logits"]))
            families = []
            for condition in CONDITIONS:
                trials = [run_trial(condition, seed, data, baseline) for seed in SEEDS]
                families.append({"name": condition, "runs": trials, "mean_validation": aggregate(trials), "stable_gate": stable_family(trials, baseline)})
            control, transfer = families
            transfer["source_specific_gate"] = bool(transfer["stable_gate"] and transfer["mean_validation"]["accuracy"] > control["mean_validation"]["accuracy"]
                and transfer["mean_validation"]["macro_f1"] >= control["mean_validation"]["macro_f1"])
            eligible = [family for family in families if family["stable_gate"] and (family["name"] == "daisee-only" or family["source_specific_gate"])]
            selected = max((trial for family in eligible for trial in family["runs"] if trial["validation_gate"]), key=lambda value: score(value["validation"])) if eligible else None
            save_json(OUTPUT / "selection.json", {"families": families, "selected": selected, "selection_frozen_before_candidate_test": True})
            comparison = {"candidate": None, "eligible_for_runtime_verification": False, "promoted": False, "reason": "No stable validation-eligible family; candidate test not evaluated"}
            if selected is not None:
                status("selected_test_preparation", condition=selected["name"], seed=selected["seed"])
                subprocess.run([str(ROOT / ".venv/Scripts/python.exe"), "-u", "-m", "scripts.prepare_engagement_facial_sequences", "--split", "test", "--workers", "6"],
                    cwd=ROOT, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
                verify_cache(CACHE / "test.npz", rows["test"])
                test = arrays(CACHE / "test.npz")
                test_r3d = test_spatial(rows["test"])
                for key in ("clip_ids", "labels", "subjects"):
                    if not np.array_equal(test[key], test_r3d[key]):
                        raise ValueError("Candidate test clip identity mismatch")
                state = torch.load(OUTPUT / f"{selected['name']}-seed{selected['seed']}" / "best.pt", map_location="cpu", weights_only=True)
                encoder = FacialEncoder(state["encoder"]["mean"], state["encoder"]["std"]).cuda().eval()
                encoder.load_state_dict(state["encoder"])
                head = OrdinalEvidence(state["head"]["prior"], state["head"]["r3d_mean"], state["head"]["r3d_std"]).cuda().eval()
                head.load_state_dict(state["head"])
                features = convert(test["features"])
                logits = prediction(head, representations(encoder, features), convert(test_r3d["features"]), convert(test_r3d["baseline_logits"]), features[:, :, -1].mean(1))
                np.savez_compressed(OUTPUT / "candidate-test-predictions.npz", logits=logits, labels=test["labels"], clip_ids=test["clip_ids"])
                old, new = classification_metrics(test["labels"], test_r3d["baseline_logits"]), classification_metrics(test["labels"], logits)
                uncertainty = paired_subject_intervals(test["labels"], test_r3d["baseline_logits"], logits, test["subjects"])
                passed = better(new, old) and new["accuracy"] > new["majority_accuracy"] and uncertainty["accuracy_delta_ci95"][0] > 0
                comparison = {"baseline": old, "candidate": new, "paired_uncertainty": uncertainty, "eligible_for_runtime_verification": bool(passed),
                    "meets_configured_reference": new["accuracy"] >= .6359, "promoted": False}
            if {name: sha256(ACTIVE / name) for name in active} != active:
                raise ValueError("Active model files changed")
            save_json(OUTPUT / "test-comparison.json", comparison)
            report = {"baseline_validation": baseline, "families": families, "selected": selected, "test_comparison": comparison,
                "promoted": False, "active_artifacts_unchanged": True, "seconds": time.perf_counter() - started,
                "completed_at_utc": datetime.now(timezone.utc).isoformat(),
                "decision": "Runtime verification required" if comparison["eligible_for_runtime_verification"] else "Keep current model"}
            save_json(OUTPUT / "report.json", report)
            status("complete", decision=report["decision"])
            print("COMPLETE " + report["decision"], flush=True)
        except BaseException as error:
            status("failed", error=str(error))
            traceback.print_exc()
            raise


if __name__ == "__main__":
    main()
