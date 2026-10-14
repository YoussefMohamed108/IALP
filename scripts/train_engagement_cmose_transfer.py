"""Bounded CUDA CMOSE auxiliary-feature transfer; never auto-promotes weights."""
from datetime import datetime, timezone
import gc
import json
import os
import random
import time
import traceback

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from ai_services.engagement_transfer import TransferHead, centroid_loss, class_centroids, train_statistics
from scripts.engagement_backbone_data import ROOT, PixelDataset, cache_directory, inventory, save_json, sha256
from scripts.model_quality import classification_metrics
from scripts.prepare_cmose_transfer import OUTPUT as SOURCE
from scripts.train_engagement_backbones import (
    ACTIVE, SEEDS, aggregate, better, make_model, paired_subject_intervals, prepare, score, selection_key, stable_family,
)

OUTPUT = ACTIVE / "cmose-transfer-study-20261014"
SPEC = {"family": "r3d", "view": "face", "batch": 16}
MAX_EPOCHS, PATIENCE, WARMUP, BATCH = 30, 6, 10, 128
CONDITIONS = ("target-only", "cmose-transfer")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def status(phase, **values):
    save_json(OUTPUT / "status.json", {"phase": phase, "pid": os.getpid(), "updated_unix": time.time(), **values})


def atomic_weights(path, state):
    temporary = path.with_suffix(path.suffix + ".tmp")
    torch.save(state, temporary)
    temporary.replace(path)


def verify_ids(data, rows):
    if data["clip_ids"].tolist() != [r[0] for r in rows] or data["labels"].tolist() != [r[2][1] for r in rows]:
        raise ValueError("DAiSEE feature identities or labels changed")
    if data["features"].shape != (len(rows), 512) or not np.isfinite(data["features"]).all():
        raise ValueError("Invalid target feature cache")


@torch.inference_mode()
def features_for(split, rows):
    path = OUTPUT / f"{split}-features.npz"
    if path.exists():
        with np.load(path, allow_pickle=False) as stored:
            data = {k: stored[k].copy() for k in stored.files}
        verify_ids(data, rows)
        receipt = read(path.with_suffix(".json"))
        if receipt["sha256"] != sha256(path) or receipt["active_weights"] != sha256(ACTIVE / "model.pt"):
            raise ValueError("Target feature cache changed")
        return data
    model = make_model(SPEC).cuda().float().eval()
    dataset = PixelDataset(cache_directory(split, rows), "face", baseline=True)
    if dataset.ids != [r[0] for r in rows] or dataset.labels.tolist() != [r[2][1] for r in rows]:
        raise ValueError("Pixel cache identity mismatch")
    loader = torch.utils.data.DataLoader(dataset, batch_size=32, num_workers=0, shuffle=False, pin_memory=True)
    captured = []
    handle = model.backbone.avgpool.register_forward_hook(lambda module, args, output: captured.append(output.flatten(1)))
    weight = model.backbone.fc[1].weight
    bias = model.backbone.fc[1].bias + model.output_bias
    vectors, predictions = [], []
    maximum = 0.
    started = time.perf_counter()
    try:
        for index, (pixels, _) in enumerate(loader):
            captured.clear()
            logits = model(prepare(pixels, SPEC))
            feature = captured[0]
            reconstructed = F.linear(feature, weight, bias)
            maximum = max(maximum, float((reconstructed - logits).abs().max()))
            if not torch.allclose(reconstructed, logits, atol=1e-4, rtol=1e-5):
                raise ValueError("Baseline feature/pixel logits disagree")
            vectors.append(feature.cpu().numpy())
            predictions.append(logits.cpu().numpy())
            if index % 20 == 0:
                status("extracting_target_features", split=split, completed=sum(len(v) for v in vectors), total=len(rows))
                print(f"FEATURES {split}: {sum(len(v) for v in vectors)}/{len(rows)}", flush=True)
    finally:
        handle.remove()
    data = {"features": np.concatenate(vectors), "baseline_logits": np.concatenate(predictions),
        "labels": dataset.labels, "clip_ids": np.asarray(dataset.ids),
        "subjects": np.asarray([r[1].parent.parent.name for r in rows])}
    verify_ids(data, rows)
    np.savez_compressed(path, **data)
    save_json(path.with_suffix(".json"), {"sha256": sha256(path), "active_weights": sha256(ACTIVE / "model.pt"),
        "precision": "CUDA float32; TF32 disabled", "max_baseline_reconstruction_difference": maximum,
        "seconds": time.perf_counter() - started, "clips": len(rows), "frames": 8})
    del model, loader, captured
    gc.collect()
    torch.cuda.empty_cache()
    return data


def weights_for(labels):
    counts = torch.bincount(labels, minlength=4).float()
    if not (counts > 0).all():
        raise ValueError("Missing training class")
    weights = (counts.mean() / counts).pow(.25)
    return weights / weights.mean()


def create_head(train_x, source_x):
    target_mean, target_std = train_statistics(train_x)
    source_mean, source_std = train_statistics(source_x)
    state = torch.load(ACTIVE / "model.pt", weights_only=True, map_location="cpu")
    return TransferHead(target_mean.cpu(), target_std.cpu(), source_mean.cpu(), source_std.cpu(),
        state["backbone.fc.1.weight"], state["backbone.fc.1.bias"] + state["output_bias"]).cuda()


@torch.inference_mode()
def predict(model, features):
    model.eval()
    logits = torch.cat([model(batch) for batch in features.split(512)]).cpu().numpy()
    if not np.isfinite(logits).all():
        raise ValueError("Nonfinite logits")
    return logits


def write_resume(path, model, optimizer, stage, epoch, history, best, best_epoch):
    atomic_weights(path, {"model": model.state_dict(), "optimizer": optimizer.state_dict(),
        "stage": stage, "epoch": epoch, "history": history, "best": best, "best_epoch": best_epoch,
        "torch_rng": torch.get_rng_state(), "cuda_rng": torch.cuda.get_rng_state_all(),
        "python_rng": random.getstate(), "numpy_rng": np.random.get_state()})


def restore_random(saved):
    torch.set_rng_state(saved["torch_rng"])
    torch.cuda.set_rng_state_all(saved["cuda_rng"])
    random.setstate(saved["python_rng"])
    np.random.set_state(saved["numpy_rng"])


def run_trial(condition, seed, train, validation, source, baseline):
    directory = OUTPUT / f"{condition}-seed{seed}"
    directory.mkdir(exist_ok=True)
    if (directory / "result.json").exists():
        saved = read(directory / "result.json")
        if sha256(directory / "best.pt") != saved["weights_sha256"]:
            raise ValueError("Completed candidate changed")
        return saved
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    tx, ty = torch.as_tensor(train["features"], device="cuda"), torch.as_tensor(train["labels"], device="cuda")
    vx = torch.as_tensor(validation["features"], device="cuda")
    sx, sy = torch.as_tensor(source["features"], device="cuda"), torch.as_tensor(source["labels"], device="cuda")
    model = create_head(tx, sx)
    with torch.no_grad():
        initial = predict(model, vx)
        if not np.allclose(initial, validation["baseline_logits"], atol=1e-4, rtol=1e-5):
            raise ValueError("New target adapter did not initialize to baseline")
        centroids = class_centroids((tx - model.target_mean) / model.target_std, ty).detach()
        target_teacher = F.softmax(model.baseline(tx) / 2, dim=-1).detach()
    target_weights, source_weights = weights_for(ty), weights_for(sy)
    resume = directory / "resume.pt"
    saved = torch.load(resume, weights_only=False, map_location="cpu") if resume.exists() else None  # own local optimizer/RNG only
    if saved:
        model.load_state_dict(saved["model"])
    history, best, best_epoch = (saved["history"], saved["best"], saved["best_epoch"]) if saved else ([], None, 0)
    started = time.perf_counter()
    if condition == "cmose-transfer" and (saved is None or saved["stage"] == "warmup"):
        for parameter in model.parameters():
            parameter.requires_grad_(False)
        for parameter in model.source_adapter.parameters():
            parameter.requires_grad_(True)
        optimizer = torch.optim.AdamW(model.source_adapter.parameters(), lr=.0003, weight_decay=.01)
        start = 1
        if saved:
            optimizer.load_state_dict(saved["optimizer"])
            restore_random(saved)
            start = saved["epoch"] + 1
        for epoch in range(start, WARMUP + 1):
            model.train()
            losses = []
            for indices in torch.randperm(len(sx), device="cuda").split(BATCH):
                optimizer.zero_grad(set_to_none=True)
                embedding = model.source_embedding(sx[indices])
                loss = F.cross_entropy(model.shared(embedding), sy[indices], weight=source_weights)
                loss = loss + .1 * centroid_loss(embedding, sy[indices], centroids)
                if not torch.isfinite(loss):
                    raise ValueError("Nonfinite source warmup")
                loss.backward()
                nn.utils.clip_grad_norm_(model.source_adapter.parameters(), 1.)
                optimizer.step()
                losses.append(float(loss.detach()))
            write_resume(resume, model, optimizer, "warmup", epoch, history, best, best_epoch)
            status("source_warmup", condition=condition, seed=seed, epoch=epoch)
            print(f"WARMUP {condition}/{seed} epoch={epoch} loss={np.mean(losses):.4f}", flush=True)
        saved = None
    for name, parameter in model.named_parameters():
        parameter.requires_grad_(condition == "cmose-transfer" or not name.startswith("source_adapter"))
    optimizer = torch.optim.AdamW([
        {"params": list(model.target_adapter.parameters()) + list(model.shared.parameters()), "lr": .0001},
        {"params": model.source_adapter.parameters(), "lr": .0003}], weight_decay=.01)
    start = 1
    if saved and saved["stage"] == "joint":
        optimizer.load_state_dict(saved["optimizer"])
        restore_random(saved)
        start = saved["epoch"] + 1
    for epoch in range(start, MAX_EPOCHS + 1):
        if best_epoch and epoch - best_epoch > PATIENCE:
            break
        model.train()
        losses = []
        for indices in torch.randperm(len(tx), device="cuda").split(BATCH):
            optimizer.zero_grad(set_to_none=True)
            logits = model(tx[indices])
            loss = F.cross_entropy(logits, ty[indices], weight=target_weights)
            loss = loss + .2 * 4 * F.kl_div(F.log_softmax(logits / 2, dim=-1), target_teacher[indices], reduction="batchmean")
            if condition == "cmose-transfer":
                source_indices = torch.randint(len(sx), (len(indices),), device="cuda")
                embedding = model.source_embedding(sx[source_indices])
                loss = loss + .5 * F.cross_entropy(model.shared(embedding), sy[source_indices], weight=source_weights)
                loss = loss + .1 * centroid_loss(embedding, sy[source_indices], centroids)
            if not torch.isfinite(loss):
                raise ValueError("Nonfinite joint loss")
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.)
            optimizer.step()
            losses.append(float(loss.detach()))
        logits = predict(model, vx)
        metrics = classification_metrics(validation["labels"], logits)
        history.append({"epoch": epoch, "loss": float(np.mean(losses)), "validation": metrics})
        if best is None or selection_key(metrics, baseline) > selection_key(best, baseline):
            best, best_epoch = metrics, epoch
            atomic_weights(directory / "best.pt", {k: v.detach().cpu() for k, v in model.state_dict().items()})
        save_json(directory / "history.json", history)
        write_resume(resume, model, optimizer, "joint", epoch, history, best, best_epoch)
        status("training", condition=condition, seed=seed, epoch=epoch, best_epoch=best_epoch)
        print(f"EPOCH {condition}/{seed} {epoch} acc={metrics['accuracy']:.5f} f1={metrics['macro_f1']:.5f} gate={better(metrics, baseline)}", flush=True)
    model.load_state_dict(torch.load(directory / "best.pt", weights_only=True, map_location="cpu"))
    logits = predict(model, vx)
    metrics = classification_metrics(validation["labels"], logits)
    np.savez_compressed(directory / "validation-predictions.npz", logits=logits,
        labels=validation["labels"], clip_ids=validation["clip_ids"])
    result = {"name": condition, "seed": seed, "validation": metrics, "validation_gate": better(metrics, baseline),
        "epochs": len(history), "best_epoch": best_epoch, "weights_sha256": sha256(directory / "best.pt"),
        "seconds_this_invocation": time.perf_counter() - started, "source_training_rows": len(sx) if condition == "cmose-transfer" else 0}
    save_json(directory / "result.json", result)
    del model, optimizer, tx, ty, vx, sx, sy
    gc.collect()
    torch.cuda.empty_cache()
    return result


def transfer_beats_control(transfer, control, baseline):
    return bool(transfer["stable_gate"]
        and transfer["mean_validation"]["accuracy"] > control["mean_validation"]["accuracy"]
        and transfer["mean_validation"]["macro_f1"] >= control["mean_validation"]["macro_f1"])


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
            if active != read(ACTIVE / "balanced-study-20261014/protocol.json")["active_artifacts"]:
                raise ValueError("Current model differs from the established baseline")
            audit = read(SOURCE / "source-and-audit.json")
            if sha256(SOURCE / "official-train-only.npz") != audit["train_npz_sha256"] or sha256(SOURCE / "final_data_1.json") != audit["source_sha256"]:
                raise ValueError("CMOSE source changed")
            if sha256(SOURCE / "exclusions.json") != audit["exclusions_sha256"]:
                raise ValueError("CMOSE exclusions changed")
            source_files = [__file__, ROOT / "ai_services/engagement_transfer.py", ROOT / "scripts/prepare_cmose_transfer.py",
                ROOT / "scripts/train_engagement_backbones.py", ROOT / "scripts/engagement_backbone_data.py",
                ROOT / "ai_services/engagement_video_model.py", ROOT / "scripts/model_quality.py"]
            from pathlib import Path
            protocol = {"seeds": list(SEEDS), "conditions": list(CONDITIONS), "epochs": MAX_EPOCHS,
                "patience": PATIENCE, "source_warmup_epochs": WARMUP, "batch_size": BATCH,
                "active_artifacts": active, "source_audit_sha256": sha256(SOURCE / "source-and-audit.json"),
                "source_train_sha256": audit["train_npz_sha256"],
                "source_sha256": {str(Path(p).resolve().relative_to(ROOT)): sha256(p) for p in source_files},
                "protocol_document_sha256": sha256(ROOT / "docs/ENGAGEMENT_CMOSE_TRANSFER_PROTOCOL_2026-10-14.md"),
                "inventory": {s: {"clips": len(v), "fingerprint": cache_directory(s, v).name,
                    "distribution": np.bincount([r[2][1] for r in v], minlength=4).tolist()} for s, v in rows.items()},
                "device": torch.cuda.get_device_name(0), "torch": str(torch.__version__), "precision": "float32, TF32 disabled",
                "loss": "target CE + .2 * T^2 * KL(T=2); transfer adds .5 source CE + .1 class-centroid MSE",
                "training": "Frozen current R3D; separate feature adapters, shared head; AdamW target/shared1e-4, source3e-4, wd.01; inverse frequency^.25 CE",
                "gate": "Same strict three-seed validation gate plus transfer mean beats control; matched paired participant-bootstrap test; no auto promotion",
                "limitations": audit["limitations"] + ["Repeated development validation", "Historical DAiSEE test, only 4 class0 clips",
                    "Cross-dataset participant identity cannot be proven from released features; no identity inference attempted"]}
            if (OUTPUT / "protocol.json").exists() and read(OUTPUT / "protocol.json") != protocol:
                raise ValueError("Study protocol changed during run")
            save_json(OUTPUT / "protocol.json", protocol)
            with np.load(SOURCE / "official-train-only.npz", allow_pickle=False) as stored:
                source = {k: stored[k].copy() for k in stored.files}
            train, validation = features_for("train", rows["train"]), features_for("validation", rows["validation"])
            baseline = classification_metrics(validation["labels"], validation["baseline_logits"])
            save_json(OUTPUT / "baseline-validation.json", baseline)
            np.savez_compressed(OUTPUT / "baseline-validation-predictions.npz", logits=validation["baseline_logits"],
                labels=validation["labels"], clip_ids=validation["clip_ids"])
            families = []
            for condition in CONDITIONS:
                runs = [run_trial(condition, seed, train, validation, source, baseline) for seed in SEEDS]
                families.append({"name": condition, "runs": runs, "mean_validation": aggregate(runs),
                    "stable_gate": stable_family(runs, baseline)})
            control, transfer = families
            selected = max((r for r in transfer["runs"] if r["validation_gate"]), key=lambda r: score(r["validation"])) if transfer_beats_control(transfer, control, baseline) else None
            save_json(OUTPUT / "selection.json", {"families": families, "selected": selected,
                "transfer_beats_control_and_baseline": transfer_beats_control(transfer, control, baseline)})
            comparison = {"candidate": None, "eligible_for_runtime_verification": False,
                "reason": "Transfer did not pass stable validation/control gate; candidate test not opened", "promoted": False}
            if selected is not None:
                test = features_for("test", rows["test"])
                model = create_head(torch.as_tensor(train["features"], device="cuda"), torch.as_tensor(source["features"], device="cuda"))
                model.load_state_dict(torch.load(OUTPUT / f"cmose-transfer-seed{selected['seed']}" / "best.pt", weights_only=True, map_location="cpu"))
                logits = predict(model, torch.as_tensor(test["features"], device="cuda"))
                for name, values in (("baseline", test["baseline_logits"]), ("candidate", logits)):
                    np.savez_compressed(OUTPUT / f"{name}-test-predictions.npz", logits=values, labels=test["labels"], clip_ids=test["clip_ids"])
                old, new = classification_metrics(test["labels"], test["baseline_logits"]), classification_metrics(test["labels"], logits)
                uncertainty = paired_subject_intervals(test["labels"], test["baseline_logits"], logits, test["subjects"])
                passed = better(new, old) and new["accuracy"] > new["majority_accuracy"] and uncertainty["accuracy_delta_ci95"][0] > 0
                comparison = {"baseline": old, "candidate": new, "paired_uncertainty": uncertainty,
                    "eligible_for_runtime_verification": passed, "meets_configured_reference": new["accuracy"] >= .6359, "promoted": False}
            if {n: sha256(ACTIVE / n) for n in active} != active:
                raise ValueError("Active artifact changed")
            save_json(OUTPUT / "test-comparison.json", comparison)
            report = {"baseline_validation": baseline, "families": families, "selected": selected,
                "test_comparison": comparison, "active_artifacts_unchanged": True, "promoted": False,
                "seconds": time.perf_counter() - started, "completed_at_utc": datetime.now(timezone.utc).isoformat(),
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
