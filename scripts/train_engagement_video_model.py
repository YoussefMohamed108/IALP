"""Train and evaluate a video-native DAiSEE engagement candidate on CUDA."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import shutil
import sys

import numpy as np
import torch
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score
from torch import nn
from torch.utils.data import DataLoader, Dataset


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_services.engagement_video_model import EngagementVideoNet, VIDEO_MEAN, VIDEO_STD


CACHE = ROOT / "data" / "cache" / "engagement"
MODEL_DIR = ROOT / "data" / "models" / "engagement"
CANDIDATE_DIR = MODEL_DIR / "video_candidate"


class ClipDataset(Dataset):
    def __init__(self, split: str, aligned_faces: bool, legacy: bool = False) -> None:
        from scripts.train_engagement_model import usable_rows, cache_fingerprint
        fingerprint=cache_fingerprint(usable_rows(split.title(),None,42))
        name=(f"{split}-faces-yunet-v2-8x112-{fingerprint}.npy" if aligned_faces else f"{split}-raw-v3-all-8x160-{fingerprint}.npy")
        if legacy:
            name=f"{split}-faces-yunet-v1-8x112.npy" if aligned_faces else f"{split}-raw-v2-all-8x160.npy"
        self.path = CACHE / name
        index = json.loads(self.path.with_suffix(".json").read_text(encoding="utf-8"))
        self.targets = torch.tensor([row[1] for row in index["labels"]], dtype=torch.long)
        self.clip_ids = index["clip_ids"]
        self._clips = None

    @property
    def clips(self):
        if self._clips is None:
            self._clips = np.load(self.path, mmap_mode="r")
        return self._clips

    def __len__(self) -> int:
        return len(self.targets)

    def __getitem__(self, index: int):
        return torch.from_numpy(np.array(self.clips[index], copy=True)), self.targets[index]


def make_loader(split: str, batch_size: int, shuffle: bool, aligned_faces: bool, legacy: bool = False) -> tuple[DataLoader, ClipDataset]:
    dataset = ClipDataset(split, aligned_faces, legacy=legacy)
    return DataLoader(dataset, batch_size=batch_size, shuffle=shuffle, num_workers=0, pin_memory=True), dataset


def prepare(frames: torch.Tensor, device: torch.device, augment: bool) -> torch.Tensor:
    images = frames.permute(0, 1, 4, 2, 3).float().div_(255).to(device, non_blocking=True)
    if augment:
        flip = torch.rand(images.shape[0], device=device) < 0.5
        images[flip] = torch.flip(images[flip], dims=(-1,))
        brightness = torch.empty(images.shape[0], 1, 1, 1, 1, device=device).uniform_(0.90, 1.10)
        contrast = torch.empty(images.shape[0], 1, 1, 1, 1, device=device).uniform_(0.90, 1.10)
        means = images.mean(dim=(-2, -1), keepdim=True)
        images = ((images - means) * contrast + means).mul(brightness).clamp(0, 1)
    mean = torch.tensor(VIDEO_MEAN, device=device).view(1, 1, 3, 1, 1)
    standard_deviation = torch.tensor(VIDEO_STD, device=device).view(1, 1, 3, 1, 1)
    return images.sub_(mean).div_(standard_deviation)


def class_weights(targets: torch.Tensor, exponent: float, device: torch.device) -> torch.Tensor:
    counts = torch.bincount(targets, minlength=4).double()
    weights = torch.pow(counts.mean() / counts.clamp_min(1), exponent)
    weights = (weights / weights.mean()).clamp(0.25, 4.0)
    return weights.float().to(device)


def objective(logits: torch.Tensor, targets: torch.Tensor, weights: torch.Tensor, gamma: float) -> torch.Tensor:
    probabilities = torch.softmax(logits, dim=-1)
    selected = probabilities.gather(1, targets[:, None]).squeeze(1).clamp_min(1e-7)
    focal = ((1.0 - selected) ** gamma) * nn.functional.cross_entropy(
        logits, targets, weight=weights, reduction="none", label_smoothing=0.02
    )
    levels = torch.arange(4, device=logits.device, dtype=torch.float32)
    expected = probabilities @ levels
    ordinal = nn.functional.smooth_l1_loss(expected / 3.0, targets.float() / 3.0)
    cumulative_predicted = torch.cumsum(probabilities, dim=-1)[:, :-1]
    cumulative_actual = (levels[None, :-1] >= targets[:, None]).float()
    earth_mover = nn.functional.mse_loss(cumulative_predicted, cumulative_actual)
    return focal.mean() + 0.20 * ordinal + 0.10 * earth_mover


def metric_block(actual: np.ndarray, predicted: np.ndarray) -> dict:
    matrix = confusion_matrix(actual, predicted, labels=range(4))
    return {
        "accuracy": round(float(accuracy_score(actual, predicted)), 4),
        "balanced_accuracy": round(float(balanced_accuracy_score(actual, predicted)), 4),
        "macro_f1": round(float(f1_score(actual, predicted, average="macro", zero_division=0)), 4),
        "per_class_recall": [round(float(value), 4) for value in np.diag(matrix) / np.maximum(matrix.sum(1), 1)],
        "confusion_matrix": matrix.tolist(),
    }


@torch.inference_mode()
def evaluate(model: EngagementVideoNet, loader: DataLoader, device: torch.device) -> tuple[dict, np.ndarray, np.ndarray]:
    model.eval()
    predictions, actual = [], []
    for frames, targets in loader:
        with torch.autocast(device_type="cuda", dtype=torch.bfloat16):
            logits = model(prepare(frames, device, False))
        predictions.append(logits.float().argmax(-1).cpu().numpy())
        actual.append(targets.numpy())
    predicted = np.concatenate(predictions)
    targets = np.concatenate(actual)
    return metric_block(targets, predicted), predicted, targets


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--epochs", type=int, default=16)
    parser.add_argument("--batch-size", type=int, default=6)
    parser.add_argument("--weight-exponent", type=float, default=0.18)
    parser.add_argument("--focal-gamma", type=float, default=1.5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--promote-if-passed", action="store_true")
    parser.add_argument("--aligned-faces", action="store_true")
    parser.add_argument("--backbone", choices=("r3d_18", "r2plus1d_18"), default="r3d_18")
    args = parser.parse_args()
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type != "cuda":
        raise SystemExit("CUDA is required")
    torch.cuda.manual_seed_all(args.seed)
    torch.backends.cudnn.benchmark = True

    train_loader, train_data = make_loader("train", args.batch_size, True, args.aligned_faces)
    validation_loader, validation_data = make_loader("validation", args.batch_size * 2, False, args.aligned_faces)
    test_loader, test_data = make_loader("test", args.batch_size * 2, False, args.aligned_faces)
    model = EngagementVideoNet(pretrained=True, aligned_faces=args.aligned_faces, backbone_name=args.backbone).to(device)
    weights = class_weights(train_data.targets, args.weight_exponent, device)
    head_parameters = list(model.backbone.fc.parameters())
    head_ids = {id(parameter) for parameter in head_parameters}
    backbone_parameters = [parameter for parameter in model.parameters() if id(parameter) not in head_ids]
    optimizer = torch.optim.AdamW(
        [{"params": backbone_parameters, "lr": 2e-5}, {"params": head_parameters, "lr": 3e-4}],
        weight_decay=2e-4,
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs, eta_min=3e-6)
    best_score = -1.0
    best_state = None
    best_validation = None
    patience = 0
    for epoch in range(1, args.epochs + 1):
        model.train()
        running = 0.0
        for frames, targets in train_loader:
            targets = targets.to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type="cuda", dtype=torch.bfloat16):
                logits = model(prepare(frames, device, True))
                loss = objective(logits, targets, weights, args.focal_gamma)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            optimizer.step()
            running += float(loss.detach())
        scheduler.step()
        validation, _predicted, _actual = evaluate(model, validation_loader, device)
        score = 0.60 * validation["accuracy"] + 0.40 * validation["macro_f1"]
        print(f"epoch={epoch} loss={running / len(train_loader):.4f} validation={validation}", flush=True)
        if score > best_score:
            best_score = score
            best_validation = validation
            best_state = {name: value.detach().cpu().clone() for name, value in model.state_dict().items()}
            patience = 0
        else:
            patience += 1
            if patience >= 5:
                break
    model.load_state_dict(best_state)
    model.to(device)
    test_metrics, _test_predictions, _test_actual = evaluate(model, test_loader, device)
    current = json.loads((MODEL_DIR / "metadata.json").read_text(encoding="utf-8"))
    current_metrics = current["test_metrics"]["engagement"]
    majority = float(current["majority_baselines"]["test"]["engagement"]["accuracy"])
    passed = (
        test_metrics["accuracy"] > majority
        and test_metrics["accuracy"] > float(current_metrics["accuracy"])
        and test_metrics["macro_f1"] > float(current_metrics["macro_f1"])
    )
    reference_passed = test_metrics["accuracy"] >= 0.6359
    metadata = {
        "model_version": f"daisee-{args.backbone.replace('_', '')}-k400-yunet-1.0.0" if args.aligned_faces else f"daisee-{args.backbone.replace('_', '')}-k400-1.0.0",
        "architecture": f"{args.backbone}_k400_yunet_aligned_ordinal" if args.aligned_faces else f"{args.backbone}_k400_face_focus_ordinal",
        "dataset": "DAiSEE",
        "tasks": ["engagement"],
        "image_size": 112 if args.aligned_faces else 160,
        "frames_per_clip": 8,
        "model_frames": 16,
        "normalization_mean": list(VIDEO_MEAN),
        "normalization_std": list(VIDEO_STD),
        "device_used_for_training": f"cuda:{torch.cuda.get_device_name(0)}",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "split_sizes": {"train": len(train_data), "validation": len(validation_data), "test": len(test_data)},
        "split_policy": "Official DAiSEE splits; model and hyperparameters selected on validation only",
        "training": {"weight_exponent": args.weight_exponent, "focal_gamma": args.focal_gamma, "epochs_requested": args.epochs},
        "face_alignment": "OpenCV YuNet five-landmark similarity transform" if args.aligned_faces else "fixed upper-central crop",
        "validation_metrics": {"engagement": best_validation},
        "test_metrics": {"engagement": test_metrics},
        "majority_baselines": current["majority_baselines"],
        "gates": {
            "beats_current_and_majority": passed,
            "external_four_class_reference_accuracy": 0.6359,
            "meets_external_reference": reference_passed,
        },
        "limitations": [
            "Severe DAiSEE class imbalance, including only four level-0 usable test clips",
            "Assistive opt-in signal only; no grading, discipline, or access decisions",
            "No image retention",
            "External university pilot validation remains required",
        ],
        "promoted": bool(args.promote_if_passed and passed),
    }
    CANDIDATE_DIR.mkdir(parents=True, exist_ok=True)
    torch.save(best_state, CANDIDATE_DIR / "model.pt")
    scripted = torch.jit.script(model.eval())
    torch.jit.save(scripted, CANDIDATE_DIR / "model.ts")
    (CANDIDATE_DIR / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    if metadata["promoted"]:
        for filename in ("model.pt", "model.ts", "metadata.json"):
            shutil.copy2(CANDIDATE_DIR / filename, MODEL_DIR / filename)
    print(json.dumps(metadata, indent=2), flush=True)
    if not passed:
        raise SystemExit("Video candidate retained but not promoted because it did not beat the current model and majority baseline")


if __name__ == "__main__":
    main()
