"""Resumable local OpenFace extraction and train-only CMOSE preparation.

No camera, global installs, label edits or candidate test inference. ZIP CSVs
are streamed; local reduced NPZ caches retain all DAiSEE clip identities.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import zipfile

import cv2
import numpy as np

from scripts.engagement_backbone_data import ROOT, cache_directory, inventory, save_json, sha256
from scripts.engagement_facial_features import FRAMES, SPAN, NAMES, read_csv, sequences
from scripts.prepare_openface_research_assets import DATA, TOOL

CACHE = ROOT / "data/cache/engagement/facial-openface64-20261014"
LOCAL = threading.local()
LABELS = {"Highly Disengage": 0, "Disengage": 1, "Engage": 2, "Highly Engage": 3}


def dependency():
    receipt = json.loads((TOOL / "source.json").read_text())
    binary = ROOT / receipt["binary"]
    if sha256(binary) != receipt["binary_sha256"]:
        raise ValueError("OpenFace binary changed")
    return binary


def reduced_video(path, destination):
    capture = cv2.VideoCapture(str(path))
    writer = None
    try:
        total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        if total <= 0 or fps <= 0 or (total - 1) / fps < SPAN - .1:
            raise ValueError("Invalid/short local video")
        center = (total - 1) / fps / 2
        positions = np.rint(np.linspace((center - SPAN / 2) * fps, (center + SPAN / 2) * fps, FRAMES)).astype(int)
        if len(set(positions.tolist())) != FRAMES or positions[0] < 0 or positions[-1] >= total:
            raise ValueError("Insufficient distinct input frames")
        for position in positions:
            capture.set(cv2.CAP_PROP_POS_FRAMES, int(position))
            ok, image = capture.read()
            if not ok:
                raise ValueError("Video sampling decode failure")
            height, width = image.shape[:2]
            if width > 480:
                image = cv2.resize(image, (480, max(2, round(height * 480 / width / 2) * 2)), interpolation=cv2.INTER_AREA)
            h, w = image.shape[:2]
            if writer is None:
                writer = cv2.VideoWriter(str(destination), cv2.VideoWriter_fourcc(*"MJPG"), (FRAMES - 1) / SPAN, (w, h))
                if not writer.isOpened():
                    raise ValueError("Cannot create temporary research video")
            writer.write(image)
        return positions.astype(np.float64) / fps
    finally:
        capture.release()
        if writer is not None:
            writer.release()


def local_one(split, row, binary):
    clip_id, path, target = row
    directory = CACHE / split / clip_id
    directory.mkdir(parents=True, exist_ok=True)
    done, artifact = directory / "receipt.json", directory / "sequence.npz"
    identity = {"clip_id": clip_id, "label": target[1], "participant": path.parent.parent.name,
        "size": path.stat().st_size, "mtime_ns": path.stat().st_mtime_ns}
    if done.exists():
        receipt = json.loads(done.read_text())
        if receipt["identity"] != identity or receipt["sha256"] != sha256(artifact) or receipt["binary_sha256"] != sha256(binary):
            raise ValueError("Completed clip artifact differs")
        return receipt
    temporary = directory / "sampled-input.avi"
    original_times = reduced_video(path, temporary)
    csv_path = directory / "sampled-input.csv"
    command = [str(binary), "-f", str(temporary), "-out_dir", str(directory), "-mloc", "model/main_clnf_general.txt", "-pose", "-gaze", "-aus", "-2Dfp"]
    environment = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    started = time.perf_counter()
    with (directory / "extractor.log").open("w", encoding="utf-8") as log:
        process = subprocess.run(command, cwd=binary.parent, env=environment, stdout=log, stderr=subprocess.STDOUT,
            timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
    if process.returncode or not csv_path.exists():
        raise RuntimeError(f"OpenFace extraction failed for {clip_id}; see preserved log")
    output, quality = sequences(read_csv(csv_path.read_bytes()), original_times)
    np.savez_compressed(artifact, features=output, timestamps=original_times)
    receipt = {"identity": identity, "quality": quality, "sha256": sha256(artifact), "binary_sha256": sha256(binary),
        "csv_sha256": sha256(csv_path), "seconds": time.perf_counter() - started,
        "method": "OpenFace 2.2.0 bundled CLNF, 64 MJPEG samples, at most 480px wide; gaze/pose/AU/2D", "model": "main_clnf_general.txt"}
    save_json(done, receipt)
    # These two exact files were just generated for this clip. Keep logs/receipts/NPZ.
    # Their reduced measurements/checksums are retained; original videos untouched.
    if not temporary.resolve().is_relative_to(CACHE.resolve()) or not csv_path.resolve().is_relative_to(CACHE.resolve()):
        raise ValueError("Temporary cleanup outside research cache")
    temporary.unlink()
    csv_path.unlink()
    return receipt


def prepare_local(split, workers):
    binary, rows = dependency(), inventory()[split]
    destination = CACHE / f"{split}.npz"
    if destination.exists():
        verify_cache(destination, rows)
        print(f"LOCAL {split} already complete", flush=True)
        return
    cv2.setNumThreads(1)
    receipts = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(local_one, split, row, binary): row for row in rows}
        for future in as_completed(jobs):
            row = jobs[future]
            receipts[row[0]] = future.result()
            if len(receipts) % 100 == 0 or len(receipts) == len(rows):
                print(f"LOCAL {split} {len(receipts)}/{len(rows)}", flush=True)
                save_json(CACHE / "status.json", {"phase": "extracting", "split": split, "completed": len(receipts), "total": len(rows), "pid": os.getpid()})
    vectors = []
    for row in rows:
        with np.load(CACHE / split / row[0] / "sequence.npz", allow_pickle=False) as values:
            vectors.append(values["features"])
    np.savez_compressed(destination, features=np.stack(vectors), labels=np.asarray([row[2][1] for row in rows]),
        clip_ids=np.asarray([row[0] for row in rows]), subjects=np.asarray([row[1].parent.parent.name for row in rows]))
    save_json(destination.with_suffix(".json"), {"sha256": sha256(destination), "binary_sha256": sha256(binary), "schema": list(NAMES),
        "frames": FRAMES, "span": SPAN, "clips": len(rows), "fingerprint": cache_directory(split, rows).name,
        "quality": {"mean_tracking_valid_fraction": float(np.mean([value["quality"]["tracking_valid_fraction"] for value in receipts.values()])),
                    "under_50_percent_tracking": sum(value["quality"]["tracking_valid_fraction"] < .5 for value in receipts.values())},
        "rows_excluded": 0, "labels_changed": False})


def verify_cache(path, rows):
    receipt = json.loads(path.with_suffix(".json").read_text())
    if receipt["sha256"] != sha256(path) or receipt["schema"] != list(NAMES):
        raise ValueError("Cache checksum/schema changed")
    with np.load(path, allow_pickle=False) as stored:
        if stored["clip_ids"].tolist() != [row[0] for row in rows] or stored["labels"].tolist() != [row[2][1] for row in rows]:
            raise ValueError("Cache ordering or labels changed")


def prepare_source():
    path = DATA / "secondFeature.zip"
    if sha256(path) != "78c29e2b010bf6c780f14e8a22ba8bee825c9859744c58ca063b706bce5c0a0a":
        raise ValueError("CMOSE archive checksum mismatch")
    labels = json.loads((ROOT / "data/datasets/raw/engagement/cmose-visual-20261014/final_data_1.json").read_text())
    destination = CACHE / "cmose-train.npz"
    if destination.exists():
        if sha256(destination) != json.loads(destination.with_suffix(".json").read_text())["sha256"]:
            raise ValueError("CMOSE cache changed")
        return
    ids, vectors, targets, subjects, quality, exclusions = [], [], [], [], [], []
    with zipfile.ZipFile(path) as archive:
        files = [info for info in archive.infolist() if info.filename.lower().endswith(".csv")]
        by_id = {}
        for info in files:
            key = Path(info.filename).stem
            if key in by_id:
                raise ValueError("Duplicate source CSV ID")
            by_id[key] = info
        for key, label in sorted(labels.items()):
            if label["split"] != "train":
                continue
            if key not in by_id:
                raise ValueError("Labelled source CSV missing")
            rows = read_csv(archive.read(by_id[key]))
            try:
                values, stats = sequences(rows)
            except ValueError as error:
                exclusions.append({"clip_id": key, "split": "train", "label": label["label"], "reason": str(error)})
                continue
            ids.append(key)
            vectors.append(values)
            targets.append(LABELS[label["label"]])
            subjects.append(key.split("_")[0] + "_" + key.split("_")[2])
            quality.append(stats)
            if len(ids) % 500 == 0:
                print(f"CMOSE TRAIN prepared {len(ids)}", flush=True)
    # Exclude every member of exact duplicated reduced sequences, before training.
    import hashlib
    groups = {}
    for index, value in enumerate(vectors):
        groups.setdefault(hashlib.sha256(value.tobytes()).hexdigest(), []).append(index)
    repeated = {index for group in groups.values() if len(group) > 1 for index in group}
    for index in sorted(repeated):
        exclusions.append({"clip_id": ids[index], "split": "train", "label": targets[index], "reason": "Exact duplicate reduced sequence; all training members excluded"})
    kept = [index for index in range(len(ids)) if index not in repeated]
    np.savez_compressed(destination, features=np.stack([vectors[index] for index in kept]), labels=np.asarray([targets[index] for index in kept]),
        clip_ids=np.asarray([ids[index] for index in kept]), subjects=np.asarray([subjects[index] for index in kept]))
    save_json(CACHE / "cmose-exclusions.json", {"rules_declared_before_training": True, "records": exclusions})
    save_json(destination.with_suffix(".json"), {"sha256": sha256(destination), "archive_sha256": sha256(path), "schema": list(NAMES),
        "frames": FRAMES, "span": SPAN, "clips": len(kept), "counts": np.bincount([targets[index] for index in kept], minlength=4).tolist(),
        "exclusions": len(exclusions), "exclusions_sha256": sha256(CACHE / "cmose-exclusions.json"),
        "tracking_valid_mean": float(np.mean([quality[index]["tracking_valid_fraction"] for index in kept])),
        "official_validation_test_used": False,
        "source_extractor_version": "Not pinned by CMOSE authors; shared measurement semantics, not proven identical estimator version"})
    print(f"CMOSE TRAIN complete {len(kept)} retained / {len(exclusions)} objective exclusions", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("train", "validation", "test", "cmose"), required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    if args.split == "cmose":
        prepare_source()
    else:
        prepare_local(args.split, args.workers)


if __name__ == "__main__":
    main()
