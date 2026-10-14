"""Versioned, resumable full-inventory video caches for backbone experiments.

Research data only: no writes to the deployed model or application database.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import threading
import time

import cv2
import numpy as np
import torch
from torch.utils.data import Dataset

from scripts.build_engagement_face_cache import MODEL, REFERENCE, aligned_clip
from scripts.train_engagement_model import usable_rows, label_rows, cache_fingerprint

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/cache/engagement/backbones-v1"
LOCAL = threading.local()


def save_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def inventory():
    rows = {s: usable_rows(s.title(), None, 42) for s in ("train", "validation", "test")}
    subjects = {}
    for split, values in rows.items():
        if len(values) != len(label_rows(split.title())):
            raise ValueError(f"Missing labelled clips in {split}")
        if len({v[0] for v in values}) != len(values):
            raise ValueError(f"Duplicate clip IDs in {split}")
        subjects[split] = {p.parent.parent.name for _, p, _ in values}
    for a, b in (("train", "validation"), ("train", "test"), ("validation", "test")):
        if subjects[a] & subjects[b]:
            raise ValueError(f"Participant leakage: {a}/{b}")
        if {v[0] for v in rows[a]} & {v[0] for v in rows[b]}:
            raise ValueError(f"Clip leakage: {a}/{b}")
    return rows


def frame_positions(total, frames=16):
    positions = np.linspace(max(0, total * .06), max(0, total * .94 - 1), frames).astype(int)
    if len(set(positions)) != frames:
        raise ValueError("Not enough distinct source frames")
    return positions


def detector():
    if not hasattr(LOCAL, "detector"):
        LOCAL.detector = cv2.FaceDetectorYN.create(str(MODEL), "", (640, 480), .60, .3, 5000)
    return LOCAL.detector


def decode(row):
    clip_id, path, _ = row
    capture = cv2.VideoCapture(str(path))
    faces, raw, fallback, transforms, sharpness = [], [], 0, None, []
    try:
        total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        for position in frame_positions(total):
            capture.set(cv2.CAP_PROP_POS_FRAMES, int(position))
            ok, frame = capture.read()
            if not ok or frame is None:
                raise ValueError(f"Decode failed: {clip_id}, frame {position}")
            h, w = frame.shape[:2]
            face_detector = detector()
            face_detector.setInputSize((w, h))
            found = face_detector.detect(frame)[1]
            transform = None
            if found is not None and len(found):
                face = max(found, key=lambda f: float(f[2] * f[3]))
                transform, _ = cv2.estimateAffinePartial2D(face[4:14].reshape(5, 2), REFERENCE, method=cv2.LMEDS)
                if transform is not None:
                    transforms = transform
            if transform is None:
                fallback += 1
                transform = transforms
            if transform is None:
                crop = cv2.resize(frame[:int(h * .9), int(w * .2):int(w * .8)], (112, 112))
            else:
                crop = cv2.warpAffine(frame, transform, (112, 112), borderMode=cv2.BORDER_REFLECT)
            sharpness.append(float(cv2.Laplacian(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()))
            faces.append(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
            raw.append(cv2.cvtColor(cv2.resize(frame, (224, 224), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB))
        return np.asarray(faces), np.asarray(raw), {"clip_id": clip_id, "fallback_frames": fallback,
            "min_face_sharpness": min(sharpness), "source_frames": total}
    finally:
        capture.release()


def cache_directory(split, rows):
    return CACHE / f"{split}-{cache_fingerprint(rows)}"


def build_cache(split, rows, workers=6):
    directory = cache_directory(split, rows)
    directory.mkdir(parents=True, exist_ok=True)
    index_path = directory / "index.json"
    expected = {"clip_ids": [r[0] for r in rows], "labels": [r[2][1] for r in rows],
                "subjects": [r[1].parent.parent.name for r in rows], "frames": 16,
                "fingerprint": cache_fingerprint(rows), "version": 1}
    if index_path.exists():
        saved = json.loads(index_path.read_text())
        if any(saved[k] != v for k, v in expected.items()):
            raise ValueError(f"Stale cache index: {index_path}")
        for name, size in (("face", 112), ("raw", 224)):
            pixels = np.load(directory / f"{name}.npy", mmap_mode="r")
            if pixels.shape != (len(rows), 16, size, size, 3) or pixels.dtype != np.uint8:
                raise ValueError(f"Invalid cache array: {name}")
        return directory
    progress_path = directory / "progress.json"
    progress = json.loads(progress_path.read_text()) if progress_path.exists() else {"completed": 0, "quality": []}
    arrays = {}
    for name, size in (("face", 112), ("raw", 224)):
        path = directory / f"{name}.npy"
        arrays[name] = np.lib.format.open_memmap(path, mode="r+" if path.exists() else "w+",
            dtype=np.uint8, shape=(len(rows), 16, size, size, 3))
    cv2.setNumThreads(1)
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for start in range(progress["completed"], len(rows), 24):
            batch = list(pool.map(decode, rows[start:start + 24]))
            for offset, (faces, raw, quality) in enumerate(batch):
                arrays["face"][start + offset] = faces
                arrays["raw"][start + offset] = raw
                progress["quality"].append(quality)
            for value in arrays.values():
                value.flush()
            progress["completed"] = start + len(batch)
            save_json(progress_path, progress)
            if progress["completed"] % 240 == 0 or progress["completed"] == len(rows):
                print(f"CACHE {split}: {progress['completed']}/{len(rows)}, {time.perf_counter()-started:.0f}s", flush=True)
    save_json(index_path, {**expected, "quality": progress["quality"],
        "fallback_frames": sum(q["fallback_frames"] for q in progress["quality"]),
        "preprocessing": "native-resolution YuNet face112; full-frame raw224; 16 distinct positions 6%-94%"})
    return directory


def baseline_cache(split, rows, workers=6):
    """Exact legacy 8-frame preprocessing, but complete official inventory."""
    directory = cache_directory(split, rows)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "baseline8.npy"
    done = directory / "baseline8.json"
    if done.exists():
        index = json.loads(done.read_text())
        if index["clip_ids"] != [r[0] for r in rows] or index["labels"] != [r[2][1] for r in rows]:
            raise ValueError("Baseline index mismatch")
        return path
    output = np.lib.format.open_memmap(path, mode="w+", dtype=np.uint8, shape=(len(rows), 8, 112, 112, 3))
    def one(row):
        clip, count = aligned_clip(row[1], detector(), 8, 112)
        if clip is None:
            raise ValueError(f"Baseline decode failed: {row[0]}")
        return clip
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for start in range(0, len(rows), 24):
            batch = list(pool.map(one, rows[start:start + 24]))
            output[start:start + len(batch)] = np.stack(batch)
            if (start + len(batch)) % 240 == 0:
                print(f"BASELINE CACHE {split}: {start + len(batch)}/{len(rows)}", flush=True)
    output.flush()
    save_json(done, {"clip_ids": [r[0] for r in rows], "labels": [r[2][1] for r in rows]})
    return path


class PixelDataset(Dataset):
    def __init__(self, directory, view="face", baseline=False):
        directory = Path(directory)
        self.path = directory / ("baseline8.npy" if baseline else f"{view}.npy")
        index = json.loads((directory / ("baseline8.json" if baseline else "index.json")).read_text())
        self.ids, self.labels = index["clip_ids"], np.asarray(index["labels"], dtype=np.int64)
        self._pixels = None

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, index):
        if self._pixels is None:
            self._pixels = np.load(self.path, mmap_mode="r")
        return torch.from_numpy(np.array(self._pixels[index], copy=True)), int(self.labels[index])


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


if __name__ == "__main__":
    cv2.setNumThreads(1)
    for split, rows in inventory().items():
        if split == "test":
            continue
        build_cache(split, rows)
        if split == "validation":
            baseline_cache(split, rows)
