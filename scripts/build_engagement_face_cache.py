"""Create leakage-safe YuNet-aligned DAiSEE clip caches from original videos."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.train_engagement_model import usable_rows, cache_fingerprint


MODEL = ROOT / "data" / "models" / "engagement" / "face_detection_yunet_2023mar.onnx"
CACHE = ROOT / "data" / "cache" / "engagement"
REFERENCE = np.asarray(
    [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]],
    dtype=np.float32,
)


def aligned_clip(path: Path, detector, frames: int, size: int) -> tuple[np.ndarray | None, int]:
    capture = cv2.VideoCapture(str(path))
    decoded = []
    fallbacks = 0
    last_transform = None
    try:
        total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if total <= 0:
            return None, frames
        positions = np.linspace(max(0, total * 0.06), max(0, total * 0.94 - 1), frames).astype(int)
        for position in positions:
            capture.set(cv2.CAP_PROP_POS_FRAMES, int(position))
            ok, image = capture.read()
            if not ok or image is None:
                return None, frames
            height, width = image.shape[:2]
            detector.setInputSize((width, height))
            faces = detector.detect(image)[1]
            transform = None
            if faces is not None and len(faces):
                face = max(faces, key=lambda row: float(row[2] * row[3]))
                landmarks = np.asarray(
                    [[face[4], face[5]], [face[6], face[7]], [face[8], face[9]], [face[10], face[11]], [face[12], face[13]]],
                    dtype=np.float32,
                )
                transform, _inliers = cv2.estimateAffinePartial2D(landmarks, REFERENCE, method=cv2.LMEDS)
                if transform is not None:
                    last_transform = transform
            if transform is None:
                transform = last_transform
                fallbacks += 1
            if transform is not None:
                face_image = cv2.warpAffine(image, transform, (size, size), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            else:
                y_end = int(height * 0.90)
                x_start, x_end = int(width * 0.20), int(width * 0.80)
                face_image = cv2.resize(image[:y_end, x_start:x_end], (size, size), interpolation=cv2.INTER_AREA)
            decoded.append(cv2.cvtColor(face_image, cv2.COLOR_BGR2RGB))
        return np.asarray(decoded, dtype=np.uint8), fallbacks
    finally:
        capture.release()


def build(split: str, frames: int, size: int, seed: int) -> dict:
    name = split.lower()
    rows = usable_rows(split, None, seed)
    output_path = CACHE / f"{name}-faces-yunet-v2-{frames}x{size}-{cache_fingerprint(rows)}.npy"
    index_path = output_path.with_suffix(".json")
    if output_path.is_file() and index_path.is_file():
        return json.loads(index_path.read_text(encoding="utf-8"))["statistics"]
    output = np.lib.format.open_memmap(output_path, mode="w+", dtype=np.uint8, shape=(len(rows), frames, size, size, 3))
    detector = cv2.FaceDetectorYN.create(str(MODEL), "", (640, 480), 0.60, 0.3, 5000)
    identifiers, labels = [], []
    fallback_frames = 0
    started = time.perf_counter()
    for index, (clip_id, path, target) in enumerate(rows):
        clip, fallbacks = aligned_clip(path, detector, frames, size)
        if clip is None:
            raise RuntimeError(f"Could not decode {path}")
        output[index] = clip
        identifiers.append(clip_id)
        labels.append(target)
        fallback_frames += fallbacks
        completed = index + 1
        if completed % 250 == 0 or completed == len(rows):
            print(f"{split}: aligned {completed}/{len(rows)} clips in {time.perf_counter() - started:.1f}s", flush=True)
    output.flush()
    del output
    statistics = {
        "split": split,
        "clips": len(rows),
        "frames": len(rows) * frames,
        "fallback_frames": fallback_frames,
        "face_detection_rate": round(1.0 - fallback_frames / max(len(rows) * frames, 1), 6),
    }
    index_path.write_text(json.dumps({"clip_ids": identifiers, "labels": labels, "statistics": statistics}), encoding="utf-8")
    return statistics


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=8)
    parser.add_argument("--size", type=int, default=112)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if not MODEL.is_file():
        raise SystemExit(f"Missing YuNet model: {MODEL}")
    CACHE.mkdir(parents=True, exist_ok=True)
    report = {split: build(split, args.frames, args.size, args.seed) for split in ("Train", "Validation", "Test")}
    target = CACHE / "face-cache-report.json"
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
