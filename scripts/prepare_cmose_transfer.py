"""Download/audit the author's ungated CMOSE visual-feature release only.

No credentials, raw video uploads, audio downloads, or source-code execution.
CMOSE features use their own adapter; they are not treated as R3D features.
"""
from collections import Counter, defaultdict
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
import urllib.request

import numpy as np

from scripts.engagement_backbone_data import ROOT, save_json, sha256

REVISION = "5e951240767f68fd454673b4f7606354fb28f63f"
BASE = f"https://huggingface.co/datasets/cwuau/CMOSE/resolve/{REVISION}"
OUTPUT = ROOT / "data/datasets/raw/engagement/cmose-visual-20261014"
EXPECTED_SHA = "65ef301538bb2d5f8419d45ea6ccbbf971eab4ac0b501b38b7aae216e3c60ef0"
EXPECTED_SIZE = 257198845
LABELS = {"Highly Disengage": 0, "Disengage": 1, "Engage": 2, "Highly Engage": 3}


def read_json_unique(path):
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream, object_pairs_hook=pairs)


def validate_record(clip_id, value):
    match = re.fullmatch(r"video(\d+)_(\d+)_person(\d+)", clip_id)
    if not match or value.get("split") not in {"train", "unlabel", "test"}:
        raise ValueError(f"Unrecognized identity/split: {clip_id}")
    if value.get("label") not in LABELS:
        raise ValueError(f"Unrecognized label: {value.get('label')}")
    vector = np.asarray(value["embeds"], dtype=np.float32)
    if vector.shape != (1024,) or not np.isfinite(vector).all():
        raise ValueError(f"Invalid I3D vector: {clip_id}, {vector.shape}")
    return vector, LABELS[value["label"]], f"video{match[1]}_person{match[3]}"


def download():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    path = OUTPUT / "final_data_1.json"
    if path.exists():
        if path.stat().st_size != EXPECTED_SIZE or sha256(path) != EXPECTED_SHA:
            raise ValueError("Existing dataset differs; preserve it and inspect")
        return path
    partial = path.with_suffix(".json.part")
    offset = partial.stat().st_size if partial.exists() else 0
    if offset > EXPECTED_SIZE:
        raise ValueError("Partial download exceeds expected size")
    if offset < EXPECTED_SIZE:
        # Explicit ranges also avoid a cached 4KB probe response at the same URL.
        request = urllib.request.Request(BASE + "/final_data_1.json?download=true",
            headers={"Range": f"bytes={offset}-{EXPECTED_SIZE-1}"})
        with urllib.request.urlopen(request, timeout=60) as response:
            if response.status == 206 and not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                raise ValueError("Wrong resume range")
            if offset and response.status != 206:
                raise ValueError("Server did not honor download resume; partial preserved")
            with partial.open("ab" if offset else "wb") as stream:
                last = time.monotonic()
                while block := response.read(1024 * 1024):
                    stream.write(block)
                    offset += len(block)
                    if offset > EXPECTED_SIZE:
                        raise ValueError("Unexpected download size")
                    if time.monotonic() - last > 10:
                        print(f"CMOSE: {offset/1e6:.1f}/{EXPECTED_SIZE/1e6:.1f} MB", flush=True)
                        last = time.monotonic()
    if partial.stat().st_size != EXPECTED_SIZE or sha256(partial) != EXPECTED_SHA:
        raise ValueError("Dataset checksum failed; partial preserved")
    partial.rename(path)
    return path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exclude-empty", action="store_true", help="Explicit pretraining audit decision; record every missing vector, never impute")
    parser.add_argument("--exclude-duplicate-groups", action="store_true", help="Exclude all members of exact duplicate groups, including conflicting labels")
    args = parser.parse_args()
    path = download()
    card = OUTPUT / "SOURCE_README.md"
    if not card.exists():
        with urllib.request.urlopen(BASE + "/README.md", timeout=30) as response:
            card.write_bytes(response.read(65536))
    if "license: cc-by-sa-4.0" not in card.read_text(encoding="utf-8"):
        raise ValueError("Expected dataset license absent")
    data = read_json_unique(path)
    counts, subjects, hashes = defaultdict(Counter), defaultdict(set), defaultdict(list)
    vectors, labels, ids, groups, exclusions = [], [], [], [], []
    for clip_id, value in sorted(data.items()):
        if args.exclude_empty and value.get("embeds") == []:
            # Validate ID, split and label only; this dummy is never saved/learned.
            validate_record(clip_id, {**value, "embeds": np.zeros(1024)})
            exclusions.append({"clip_id": clip_id, "split": value["split"], "label": value["label"],
                               "reason": "Author release has empty feature vector; no raw video available to recover it"})
            continue
        vector, label, subject = validate_record(clip_id, value)
        split = value["split"]
        counts[split][label] += 1
        subjects[split].add(subject)
        digest = hashlib.sha256(vector.tobytes()).hexdigest()
        hashes[digest].append((clip_id, split, label))
        if split == "train":
            vectors.append(vector)
            labels.append(label)
            ids.append(clip_id)
            groups.append(subject)
    duplicates = [v for v in hashes.values() if len(v) > 1]
    train_duplicates = [v for v in duplicates if sum(row[1] == "train" for row in v) > 1]
    if train_duplicates and not args.exclude_duplicate_groups:
        save_json(OUTPUT / "duplicate-review.json", {"train_duplicates": train_duplicates})
        raise ValueError("Exact duplicate training vectors need review before use")
    empty_count = len(exclusions)
    if args.exclude_duplicate_groups:
        duplicate_ids = {row[0] for group in duplicates for row in group}
        for group in duplicates:
            for clip_id, split, label in group:
                exclusions.append({"clip_id": clip_id, "split": split, "label": data[clip_id]["label"],
                    "reason": "Exact duplicate embedding group; all members excluded, no label arbitration",
                    "duplicate_group": [r[0] for r in group], "conflicting_labels": len({r[2] for r in group}) > 1})
        keep = [i for i, clip_id in enumerate(ids) if clip_id not in duplicate_ids]
        vectors, labels, ids, groups = [[values[i] for i in keep] for values in (vectors, labels, ids, groups)]
    save_json(OUTPUT / "exclusions.json", {"approved_before_training": True, "records": exclusions,
        "original_source_unchanged": True, "imputed_vectors": 0})
    destination = OUTPUT / "official-train-only.npz"
    arrays = {"features": np.asarray(vectors), "labels": np.asarray(labels, dtype=np.int64),
        "clip_ids": np.asarray(ids), "session_subjects": np.asarray(groups)}
    if destination.exists():
        with np.load(destination, allow_pickle=False) as stored:
            if any(not np.array_equal(stored[name], array) for name, array in arrays.items()):
                raise ValueError("Existing train-only artifact differs")
    else:
        np.savez_compressed(destination, **arrays)
    receipt = {"retrieved_at_utc": datetime.now(timezone.utc).isoformat(), "repository": "cwuau/CMOSE",
        "revision": REVISION, "gated": False, "download_without_credentials": True,
        "license": "CC BY-SA 4.0", "attribution": "Chi-Hsuan Wu et al., CMOSE, CVPR Workshops 2024, pp. 4636-4645",
        "project": "https://jasonwuchi.github.io/CMOSE/", "paper": "https://arxiv.org/abs/2312.09066",
        "source_sha256": sha256(path), "train_npz_sha256": sha256(destination), "source_size": path.stat().st_size,
        "feature_size": 1024, "labels": LABELS, "split_counts": {s: [c[i] for i in range(4)] for s, c in counts.items()},
        "original_rows": len(data), "valid_rows": len(data) - len(exclusions), "excluded_empty_rows": empty_count,
        "excluded_duplicate_rows": len(exclusions) - empty_count,
        "training_label_counts": np.bincount(labels, minlength=4).tolist(),
        "original_label_counts": dict(Counter(v["label"] for v in data.values())),
        "exclusions_sha256": sha256(OUTPUT / "exclusions.json"),
        "session_subject_counts": {s: len(v) for s, v in subjects.items()},
        "session_subject_overlap": {f"{a}/{b}": len(subjects[a] & subjects[b]) for a, b in (("train", "unlabel"), ("train", "test"), ("unlabel", "test"))},
        "duplicate_vectors": len(duplicates), "train_duplicate_vectors": len(train_duplicates),
        "train_only_rows": len(ids), "official_validation_or_test_used_for_learning": False,
        "raw_videos_available_in_release": False,
        "limitations": ["No raw-video encoder fine-tuning possible from features",
            "Session-subject identifiers are not global participant identities",
            "CMOSE random split is not assumed participant-disjoint; no CMOSE generalization claim",
            "Distinct dataset features require separate adapters, never concatenate as interchangeable R3D embeddings",
            "Feature-stream/preprocessing details not fully pinned by dataset authors; separate-domain transfer only"]}
    save_json(OUTPUT / "source-and-audit.json", receipt)
    print(json.dumps(receipt, indent=2), flush=True)


if __name__ == "__main__":
    main()
