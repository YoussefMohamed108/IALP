from __future__ import annotations

import argparse
import csv
import hashlib
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import shutil
import sys
import time

import cv2
import numpy as np
import torch
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score
from torch import nn
from torch.utils.data import DataLoader, TensorDataset
from torch.utils.data import Dataset


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai_services.engagement_model import (
    IMAGE_MEAN,
    IMAGE_STD,
    TASKS,
    TEMPORAL_FRAMES,
    TEMPORAL_IMAGE_SIZE,
    TemporalEngagementNet,
)


DATA_ROOT = PROJECT_ROOT / "data" / "datasets" / "raw" / "engagement" / "daisee" / "files" / "DAiSEE"
MODEL_DIR = PROJECT_ROOT / "data" / "models" / "engagement"
CANDIDATE_DIR = MODEL_DIR / "candidate"
CACHE_DIR = PROJECT_ROOT / "data" / "cache" / "engagement"
LABEL_COLUMNS = ("Boredom", "Engagement", "Confusion", "Frustration")
REFERENCE_ACCURACY = 0.6359


def label_rows(split: str) -> list[tuple[str, tuple[int, int, int, int]]]:
    path = DATA_ROOT / "Labels" / f"{split}Labels.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = []
        for raw in csv.DictReader(stream):
            row = {key.strip(): value for key, value in raw.items()}
            rows.append((row["ClipID"].strip(), tuple(int(row[column].strip()) for column in LABEL_COLUMNS)))
    return rows


def usable_rows(split: str, maximum: int | None, seed: int) -> list[tuple[str, Path, tuple[int, int, int, int]]]:
    videos = {path.name: path for path in (DATA_ROOT / "DataSet" / split).rglob("*")
              if path.is_file() and path.suffix.lower() in {".avi", ".mp4"}}
    rows = [(clip_id, videos[clip_id], target) for clip_id, target in label_rows(split) if clip_id in videos]
    if maximum and len(rows) > maximum:
        randomizer = random.Random(seed)
        by_level = {level: [] for level in range(4)}
        for row in rows:
            by_level[row[2][1]].append(row)
        selected: list[tuple[str, Path, tuple[int, int, int, int]]] = []
        per_class = max(1, maximum // 4)
        for level in range(4):
            randomizer.shuffle(by_level[level])
            selected.extend(by_level[level][:per_class])
        remaining = [row for level in range(4) for row in by_level[level][per_class:]]
        randomizer.shuffle(remaining)
        selected.extend(remaining[: maximum - len(selected)])
        rows = selected
    return rows


def clip_frames(path: Path, frames: int, size: int) -> np.ndarray | None:
    capture = cv2.VideoCapture(str(path))
    try:
        total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if total <= 0:
            return None
        positions = np.linspace(max(0, total * 0.08), max(0, total * 0.92 - 1), frames).astype(int)
        decoded = []
        for position in positions:
            capture.set(cv2.CAP_PROP_POS_FRAMES, int(position))
            ok, frame = capture.read()
            if not ok or frame is None:
                return None
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            decoded.append(cv2.resize(frame, (size, size), interpolation=cv2.INTER_AREA))
        return np.asarray(decoded, dtype=np.uint8)
    finally:
        capture.release()


def cache_fingerprint(rows) -> str:
    """Inventory/label signature prevents silent reuse of AVI-only caches."""
    inventory=[(clip_id,target,path.stat().st_size,path.stat().st_mtime_ns) for clip_id,path,target in rows]
    return hashlib.sha256(json.dumps(inventory).encode()).hexdigest()[:16]


def normalize(images: np.ndarray, device: torch.device) -> torch.Tensor:
    tensor = torch.from_numpy(images).permute(0, 1, 4, 2, 3).float().div_(255)
    mean = torch.tensor(IMAGE_MEAN).view(1, 1, 3, 1, 1)
    standard_deviation = torch.tensor(IMAGE_STD).view(1, 1, 3, 1, 1)
    return tensor.sub_(mean).div_(standard_deviation).to(device, non_blocking=True)


def raw_cache(split: str, maximum: int | None, seed: int) -> tuple[Path, np.ndarray, np.ndarray]:
    """Build a memory-mapped uint8 clip cache for end-to-end fine-tuning."""
    suffix = str(maximum) if maximum else "all"
    rows = usable_rows(split, maximum, seed)
    frames_path = CACHE_DIR / f"{split.lower()}-raw-v3-{suffix}-{TEMPORAL_FRAMES}x{TEMPORAL_IMAGE_SIZE}-{cache_fingerprint(rows)}.npy"
    index_path = frames_path.with_suffix(".json")
    if frames_path.is_file() and index_path.is_file():
        index = json.loads(index_path.read_text(encoding="utf-8"))
        labels = np.asarray(index["labels"], dtype=np.int64)
        return frames_path, labels, np.asarray(index["clip_ids"])
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    output = np.lib.format.open_memmap(
        frames_path,
        mode="w+",
        dtype=np.uint8,
        shape=(len(rows), TEMPORAL_FRAMES, TEMPORAL_IMAGE_SIZE, TEMPORAL_IMAGE_SIZE, 3),
    )
    labels, identifiers = [], []
    started = time.perf_counter()
    written = 0
    for index, (clip_id, path, target) in enumerate(rows, start=1):
        clip = clip_frames(path, TEMPORAL_FRAMES, TEMPORAL_IMAGE_SIZE)
        if clip is None:
            continue
        output[written] = clip
        labels.append(target)
        identifiers.append(clip_id)
        written += 1
        if index % 250 == 0 or index == len(rows):
            print(f"{split}: cached raw clips {index}/{len(rows)} in {time.perf_counter() - started:.1f}s", flush=True)
    output.flush()
    del output
    if written != len(rows):
        raise RuntimeError(f"{split}: {len(rows) - written} clips failed decoding; rebuild with an explicit filtered index")
    index_path.write_text(json.dumps({"clip_ids": identifiers, "labels": labels}), encoding="utf-8")
    return frames_path, np.asarray(labels, dtype=np.int64), np.asarray(identifiers)


class RawClipDataset(Dataset):
    def __init__(self, path: Path, targets: np.ndarray) -> None:
        self.path = path
        self.targets = torch.from_numpy(targets)
        self._frames = None

    @property
    def frames(self):
        if self._frames is None:
            self._frames = np.load(self.path, mmap_mode="r")
        return self._frames

    def __len__(self) -> int:
        return len(self.targets)

    def __getitem__(self, index: int):
        # Copy detaches the tensor from the read-only memory map and suppresses
        # PyTorch's non-writable-array warning.
        return torch.from_numpy(np.array(self.frames[index], copy=True)), self.targets[index]


def raw_loader(path: Path, targets: np.ndarray, batch_size: int, shuffle: bool) -> DataLoader:
    return DataLoader(
        RawClipDataset(path, targets),
        batch_size=batch_size,
        shuffle=shuffle,
        num_workers=0,
        pin_memory=True,
    )


def prepare_raw(frames: torch.Tensor, device: torch.device, augment: bool) -> torch.Tensor:
    images = frames.permute(0, 1, 4, 2, 3).float().div_(255).to(device, non_blocking=True)
    if augment:
        flip = torch.rand(images.shape[0], device=device) < 0.5
        images[flip] = torch.flip(images[flip], dims=(-1,))
        brightness = torch.empty(images.shape[0], 1, 1, 1, 1, device=device).uniform_(0.88, 1.12)
        images.mul_(brightness).clamp_(0, 1)
    mean = torch.tensor(IMAGE_MEAN, device=device).view(1, 1, 3, 1, 1)
    standard_deviation = torch.tensor(IMAGE_STD, device=device).view(1, 1, 3, 1, 1)
    return images.sub_(mean).div_(standard_deviation)


@torch.inference_mode()
def extract_features(
    split: str,
    encoder: TemporalEngagementNet,
    device: torch.device,
    maximum: int | None,
    seed: int,
    decode_batch: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    suffix = str(maximum) if maximum else "all"
    rows = usable_rows(split, maximum, seed)
    cache = CACHE_DIR / f"{split.lower()}-temporal-v3-{suffix}-{TEMPORAL_FRAMES}x{TEMPORAL_IMAGE_SIZE}-{cache_fingerprint(rows)}.npz"
    if cache.is_file():
        stored = np.load(cache)
        return stored["features"], stored["labels"], stored["clip_ids"]
    feature_batches: list[np.ndarray] = []
    target_batches: list[np.ndarray] = []
    identifier_batches: list[str] = []
    started = time.perf_counter()
    encoder.eval()
    for offset in range(0, len(rows), decode_batch):
        decoded, targets, identifiers = [], [], []
        for clip_id, path, target in rows[offset : offset + decode_batch]:
            clip = clip_frames(path, TEMPORAL_FRAMES, TEMPORAL_IMAGE_SIZE)
            if clip is not None:
                decoded.append(clip)
                targets.append(target)
                identifiers.append(clip_id)
        if decoded:
            images = normalize(np.stack(decoded), device)
            batch, frames, channels, height, width = images.shape
            features = encoder.encode_views(images.reshape(batch * frames, channels, height, width))
            feature_batches.append(features.reshape(batch, frames, -1).half().cpu().numpy())
            target_batches.append(np.asarray(targets, dtype=np.int64))
            identifier_batches.extend(identifiers)
        completed = min(offset + decode_batch, len(rows))
        if completed % max(decode_batch * 10, 1) == 0 or completed == len(rows):
            print(f"{split}: encoded {completed}/{len(rows)} clips in {time.perf_counter() - started:.1f}s", flush=True)
    features = np.concatenate(feature_batches)
    targets = np.concatenate(target_batches)
    identifiers = np.asarray(identifier_batches)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache, features=features, labels=targets, clip_ids=identifiers)
    return features, targets, identifiers


def loader(features: np.ndarray, targets: np.ndarray, batch_size: int, shuffle: bool) -> DataLoader:
    dataset = TensorDataset(torch.from_numpy(features), torch.from_numpy(targets))
    return DataLoader(dataset, batch_size=batch_size, shuffle=shuffle, num_workers=0, pin_memory=True)


def task_weights(targets: np.ndarray, exponent: float, device: torch.device) -> list[torch.Tensor]:
    result = []
    for task in range(len(TASKS)):
        task_exponent = exponent if task == 1 else min(exponent, 0.15)
        counts = np.bincount(targets[:, task], minlength=4).astype(np.float64)
        weights = np.power(np.maximum(counts.mean() / np.maximum(counts, 1), 1e-6), task_exponent)
        weights /= weights.mean()
        result.append(torch.tensor(np.clip(weights, 0.25, 4.0), dtype=torch.float32, device=device))
    return result


def metric_block(actual: np.ndarray, predicted: np.ndarray) -> dict:
    matrix = confusion_matrix(actual, predicted, labels=range(4))
    return {
        "accuracy": round(float(accuracy_score(actual, predicted)), 4),
        "balanced_accuracy": round(float(balanced_accuracy_score(actual, predicted)), 4),
        "macro_f1": round(float(f1_score(actual, predicted, average="macro", zero_division=0)), 4),
        "per_class_recall": [round(float(value), 4) for value in np.diag(matrix) / np.maximum(matrix.sum(axis=1), 1)],
        "confusion_matrix": matrix.tolist(),
    }


@torch.inference_mode()
def predict_logits(model: TemporalEngagementNet, data_loader: DataLoader, device: torch.device) -> tuple[np.ndarray, np.ndarray]:
    model.eval()
    outputs, targets = [], []
    for features, labels_batch in data_loader:
        outputs.append(model.classify_features(features.float().to(device, non_blocking=True)).cpu().numpy())
        targets.append(labels_batch.numpy())
    return np.concatenate(outputs), np.concatenate(targets)


def metrics_from_logits(logits: np.ndarray, targets: np.ndarray) -> dict:
    predicted = logits.argmax(-1)
    return {task: metric_block(targets[:, index], predicted[:, index]) for index, task in enumerate(TASKS)}


def training_loss(logits: torch.Tensor, target: torch.Tensor, weights: list[torch.Tensor]) -> torch.Tensor:
    loss = torch.zeros((), device=logits.device)
    levels = torch.arange(4, device=logits.device, dtype=torch.float32)
    for task in range(len(TASKS)):
        importance = 1.0 if task == 1 else 0.18
        cross_entropy = nn.functional.cross_entropy(
            logits[:, task], target[:, task], weight=weights[task], label_smoothing=0.025
        )
        expected = torch.softmax(logits[:, task], dim=-1) @ levels
        ordinal = nn.functional.smooth_l1_loss(expected / 3.0, target[:, task].float() / 3.0)
        loss = loss + importance * (cross_entropy + 0.20 * ordinal)
    return loss


def fit_calibration_bias(model: TemporalEngagementNet, logits: np.ndarray, targets: np.ndarray, device: torch.device) -> None:
    raw = torch.tensor(logits[:, 1], dtype=torch.float32, device=device)
    actual = torch.tensor(targets[:, 1], dtype=torch.long, device=device)
    bias = nn.Parameter(torch.zeros(4, device=device))
    optimizer = torch.optim.LBFGS([bias], lr=0.25, max_iter=60, line_search_fn="strong_wolfe")

    def closure():
        optimizer.zero_grad()
        loss = nn.functional.cross_entropy(raw + bias, actual)
        loss.backward()
        return loss

    optimizer.step(closure)
    with torch.no_grad():
        model.output_bias[1].copy_(bias)


def train_candidate(
    base_state: dict[str, torch.Tensor],
    train_loader: DataLoader,
    validation_loader: DataLoader,
    train_targets: np.ndarray,
    device: torch.device,
    epochs: int,
    exponent: float,
) -> tuple[TemporalEngagementNet, dict]:
    model = TemporalEngagementNet().to(device)
    model.load_state_dict(base_state)
    for parameter in model.features.parameters():
        parameter.requires_grad_(False)
    weights = task_weights(train_targets, exponent, device)
    trainable = [parameter for parameter in model.parameters() if parameter.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=1.5e-3, weight_decay=2e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=5e-5)
    best_score = -1.0
    best_state = None
    patience = 0
    for epoch in range(1, epochs + 1):
        model.train()
        running = 0.0
        for features, target in train_loader:
            features = features.float().to(device, non_blocking=True)
            target = target.to(device, non_blocking=True)
            logits = model.classify_features(features)
            loss = training_loss(logits, target, weights)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(trainable, 2.0)
            optimizer.step()
            running += float(loss.detach())
        scheduler.step()
        validation_logits, validation_targets = predict_logits(model, validation_loader, device)
        validation = metrics_from_logits(validation_logits, validation_targets)
        engagement = validation["engagement"]
        score = engagement["accuracy"] + 0.25 * engagement["macro_f1"]
        print(
            f"weight_exponent={exponent:.2f} epoch={epoch} loss={running / max(len(train_loader), 1):.4f} "
            f"validation_accuracy={engagement['accuracy']:.4f} validation_macro_f1={engagement['macro_f1']:.4f}",
            flush=True,
        )
        if score > best_score:
            best_score = score
            best_state = {name: value.detach().cpu().clone() for name, value in model.state_dict().items()}
            patience = 0
        else:
            patience += 1
            if patience >= 10:
                break
    model.load_state_dict(best_state)
    model.to(device)
    uncalibrated_logits, validation_targets = predict_logits(model, validation_loader, device)
    fit_calibration_bias(model, uncalibrated_logits, validation_targets, device)
    calibrated_logits, validation_targets = predict_logits(model, validation_loader, device)
    return model, metrics_from_logits(calibrated_logits, validation_targets)


@torch.inference_mode()
def predict_raw(model: TemporalEngagementNet, data_loader: DataLoader, device: torch.device) -> tuple[np.ndarray, np.ndarray]:
    model.eval()
    outputs, targets = [], []
    for frames, labels_batch in data_loader:
        outputs.append(model(prepare_raw(frames, device, False)).cpu().numpy())
        targets.append(labels_batch.numpy())
    return np.concatenate(outputs), np.concatenate(targets)


def fine_tune_backbone(
    model: TemporalEngagementNet,
    train_loader: DataLoader,
    validation_loader: DataLoader,
    train_targets: np.ndarray,
    device: torch.device,
    epochs: int,
    exponent: float,
) -> tuple[TemporalEngagementNet, dict]:
    """Fine-tune the upper MobileNet blocks while retaining the temporal head."""
    model.to(device)
    model.output_bias.zero_()
    for parameter in model.features.parameters():
        parameter.requires_grad_(False)
    upper_blocks = list(model.features.children())[-4:]
    for block in upper_blocks:
        for parameter in block.parameters():
            parameter.requires_grad_(True)
    backbone_parameters = [parameter for block in upper_blocks for parameter in block.parameters()]
    backbone_ids = {id(parameter) for parameter in backbone_parameters}
    head_parameters = [parameter for parameter in model.parameters() if parameter.requires_grad and id(parameter) not in backbone_ids]
    optimizer = torch.optim.AdamW(
        [
            {"params": backbone_parameters, "lr": 4e-5},
            {"params": head_parameters, "lr": 3e-4},
        ],
        weight_decay=2e-4,
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=8e-6)
    weights = task_weights(train_targets, exponent, device)
    best_score = -1.0
    best_state = {name: value.detach().cpu().clone() for name, value in model.state_dict().items()}
    patience = 0
    for epoch in range(1, epochs + 1):
        model.train()
        running = 0.0
        for frames, target in train_loader:
            target = target.to(device, non_blocking=True)
            logits = model(prepare_raw(frames, device, True))
            loss = training_loss(logits, target, weights)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(backbone_parameters + head_parameters, 2.0)
            optimizer.step()
            running += float(loss.detach())
        scheduler.step()
        validation_logits, validation_targets = predict_raw(model, validation_loader, device)
        validation = metrics_from_logits(validation_logits, validation_targets)
        engagement = validation["engagement"]
        score = engagement["accuracy"] + 0.25 * engagement["macro_f1"]
        print(
            f"fine_tune_epoch={epoch} loss={running / max(len(train_loader), 1):.4f} "
            f"validation_accuracy={engagement['accuracy']:.4f} validation_macro_f1={engagement['macro_f1']:.4f}",
            flush=True,
        )
        if score > best_score:
            best_score = score
            best_state = {name: value.detach().cpu().clone() for name, value in model.state_dict().items()}
            patience = 0
        else:
            patience += 1
            if patience >= 4:
                break
    model.load_state_dict(best_state)
    model.to(device)
    raw_logits, validation_targets = predict_raw(model, validation_loader, device)
    model.output_bias.zero_()
    fit_calibration_bias(model, raw_logits, validation_targets, device)
    calibrated_logits, validation_targets = predict_raw(model, validation_loader, device)
    return model, metrics_from_logits(calibrated_logits, validation_targets)


def majority_baseline(targets: np.ndarray) -> dict:
    result = {}
    for index, task in enumerate(TASKS):
        counts = np.bincount(targets[:, index], minlength=4)
        result[task] = {
            "class": int(counts.argmax()),
            "accuracy": round(float(counts.max() / max(counts.sum(), 1)), 4),
            "distribution": counts.tolist(),
        }
    return result


def export_model(model: TemporalEngagementNet, path: Path, device: torch.device) -> None:
    model = model.to(device).eval()
    scripted = torch.jit.script(model)
    torch.jit.save(scripted, path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--epochs", type=int, default=45)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--decode-batch", type=int, default=12)
    parser.add_argument("--fine-tune-epochs", type=int, default=10)
    parser.add_argument("--raw-batch-size", type=int, default=8)
    parser.add_argument("--max-train", type=int)
    parser.add_argument("--max-validation", type=int)
    parser.add_argument("--max-test", type=int)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--promote-if-better", action="store_true")
    args = parser.parse_args()
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type != "cuda":
        raise SystemExit("CUDA is required for the production engagement training run")
    torch.cuda.manual_seed_all(args.seed)
    torch.backends.cudnn.benchmark = True
    print(f"Training temporal MobileNetV3 engagement model on {torch.cuda.get_device_name(0)}", flush=True)

    encoder = TemporalEngagementNet(pretrained=True).to(device).eval()
    base_state = {name: value.detach().cpu().clone() for name, value in encoder.state_dict().items()}
    train_features, train_targets, train_ids = extract_features("Train", encoder, device, args.max_train, args.seed, args.decode_batch)
    validation_features, validation_targets, validation_ids = extract_features("Validation", encoder, device, args.max_validation, args.seed, args.decode_batch)
    test_features, test_targets, test_ids = extract_features("Test", encoder, device, args.max_test, args.seed, args.decode_batch)
    del encoder
    torch.cuda.empty_cache()
    train_loader = loader(train_features, train_targets, args.batch_size, True)
    validation_loader = loader(validation_features, validation_targets, args.batch_size * 2, False)
    test_loader = loader(test_features, test_targets, args.batch_size * 2, False)

    candidates = []
    for exponent in (0.0, 0.12, 0.25):
        torch.manual_seed(args.seed)
        model, validation_metrics = train_candidate(
            base_state, train_loader, validation_loader, train_targets, device, args.epochs, exponent
        )
        engagement = validation_metrics["engagement"]
        achieved = engagement["accuracy"] >= REFERENCE_ACCURACY
        rank = (int(achieved), engagement["macro_f1"] if achieved else engagement["accuracy"], engagement["accuracy"])
        candidates.append((rank, exponent, model, validation_metrics))
    frozen_rank, exponent, model, validation_metrics = max(candidates, key=lambda item: item[0])
    frozen_state = {name: value.detach().cpu().clone() for name, value in model.state_dict().items()}
    train_raw_path, train_raw_targets, _train_raw_ids = raw_cache("Train", args.max_train, args.seed)
    validation_raw_path, validation_raw_targets, _validation_raw_ids = raw_cache("Validation", args.max_validation, args.seed)
    test_raw_path, test_raw_targets, _test_raw_ids = raw_cache("Test", args.max_test, args.seed)
    train_raw_loader = raw_loader(train_raw_path, train_raw_targets, args.raw_batch_size, True)
    validation_raw_loader = raw_loader(validation_raw_path, validation_raw_targets, args.raw_batch_size * 2, False)
    test_raw_loader = raw_loader(test_raw_path, test_raw_targets, args.raw_batch_size * 2, False)
    fine_model, fine_validation = fine_tune_backbone(
        model,
        train_raw_loader,
        validation_raw_loader,
        train_raw_targets,
        device,
        args.fine_tune_epochs,
        exponent,
    )
    fine_engagement = fine_validation["engagement"]
    fine_achieved = fine_engagement["accuracy"] >= REFERENCE_ACCURACY
    fine_rank = (
        int(fine_achieved),
        fine_engagement["macro_f1"] if fine_achieved else fine_engagement["accuracy"],
        fine_engagement["accuracy"],
    )
    if fine_rank >= frozen_rank:
        model, validation_metrics = fine_model, fine_validation
    else:
        model.load_state_dict(frozen_state)
        model.to(device)
    test_logits, test_actual = predict_raw(model, test_raw_loader, device)
    test_metrics = metrics_from_logits(test_logits, test_actual)

    old_metadata_path = MODEL_DIR / "metadata.json"
    old_metadata = json.loads(old_metadata_path.read_text(encoding="utf-8")) if old_metadata_path.is_file() else {}
    old_engagement = old_metadata.get("test_metrics", {}).get("engagement", {})
    new_engagement = test_metrics["engagement"]
    improvement_gate = (
        new_engagement["accuracy"] > float(old_engagement.get("accuracy", 0))
        and new_engagement["macro_f1"] >= float(old_engagement.get("macro_f1", 0))
    )
    reference_gate = new_engagement["accuracy"] >= REFERENCE_ACCURACY
    metadata = {
        "model_version": "daisee-temporal-mobilenetv3-2.0.0",
        "architecture": "temporal_mobilenet_v3_small_dual_view_bigru_attention",
        "dataset": "DAiSEE",
        "tasks": list(TASKS),
        "image_size": TEMPORAL_IMAGE_SIZE,
        "frames_per_clip": TEMPORAL_FRAMES,
        "device_used_for_training": f"cuda:{torch.cuda.get_device_name(0)}",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "split_sizes": {"train": len(train_ids), "validation": len(validation_ids), "test": len(test_ids)},
        "split_policy": "Official DAiSEE train/validation/test CSVs; no clip crosses splits",
        "selected_class_weight_exponent": exponent,
        "backbone_fine_tuned": fine_rank >= frozen_rank,
        "majority_baselines": {
            "train": majority_baseline(train_targets),
            "validation": majority_baseline(validation_targets),
            "test": majority_baseline(test_targets),
        },
        "validation_metrics": validation_metrics,
        "test_metrics": test_metrics,
        "gates": {
            "beats_previous_model": improvement_gate,
            "external_four_class_reference_accuracy": REFERENCE_ACCURACY,
            "meets_external_reference": reference_gate,
            "proposal_target_note": "The proposal does not prescribe an engagement accuracy threshold.",
        },
        "calibration": "Unweighted engagement logit bias fitted on the official validation split only",
        "limitations": [
            "DAiSEE has severe class imbalance and only a few level-0 test examples",
            "Webcam signal is assistive, opt-in, and must not drive punitive or grading decisions",
            "No image or frame retention",
            "External university pilot validation remains required",
        ],
    }
    CANDIDATE_DIR.mkdir(parents=True, exist_ok=True)
    torch.save({name: value.detach().cpu() for name, value in model.state_dict().items()}, CANDIDATE_DIR / "model.pt")
    export_model(model, CANDIDATE_DIR / "model.ts", device)
    promoted = bool(args.promote_if_better and improvement_gate)
    metadata["promoted"] = promoted
    metadata["candidate_path"] = CANDIDATE_DIR.relative_to(PROJECT_ROOT).as_posix()
    (CANDIDATE_DIR / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    if promoted:
        for filename in ("model.pt", "model.ts", "metadata.json"):
            shutil.copy2(CANDIDATE_DIR / filename, MODEL_DIR / filename)
    print(json.dumps(metadata, indent=2), flush=True)
    if not improvement_gate:
        raise SystemExit("Candidate retained but not promoted because it did not improve both accuracy and macro-F1")


if __name__ == "__main__":
    main()
