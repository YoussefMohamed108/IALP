"""Train-only decoding/tracking audit. Human label review remains independent.

No labels, original clips, accepted caches or existing human review CSV change.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import html
import json
from pathlib import Path
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw

from scripts.engagement_backbone_data import ROOT, detector, inventory, save_json, sha256

OUTPUT = ROOT / "output/engagement-minority-technical-20261014"


def audit(row):
    clip_id, path, target = row
    capture = cv2.VideoCapture(str(path))
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    declared = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    positions = set(np.linspace(max(0, declared * .06), max(0, declared * .94 - 1), 12).astype(int))
    sampled, count, hashes = [], 0, set()
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if count in positions:
                h, w = frame.shape[:2]
                finder = detector()
                finder.setInputSize((w, h))
                found = finder.detect(frame)[1]
                face = max(found, key=lambda item: float(item[2] * item[3])) if found is not None and len(found) else None
                small = cv2.resize(frame, (160, round(h * 160 / w)))
                hashes.add(small.tobytes())
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                sampled.append({"position": count, "face": face is not None,
                    "multiple_faces": found is not None and len(found) > 1,
                    "face_confidence": float(face[-1]) if face is not None else 0.,
                    "face_area_fraction": float(face[2] * face[3] / (w * h)) if face is not None else 0.,
                    "sharpness": float(cv2.Laplacian(gray, cv2.CV_64F).var()),
                    "mean_luminance": float(gray.mean()), "thumbnail": small})
            count += 1
    finally:
        capture.release()
    flags = []
    if count != declared:
        flags.append("decoded_count_differs_from_container_metadata")
    if count == 0 or len(sampled) != len(positions):
        flags.append("missing_decoded_samples")
    face_rate = sum(item["face"] for item in sampled) / max(1, len(sampled))
    if face_rate < .75:
        flags.append("face_detection_below_75_percent")
    if sampled and any(item["multiple_faces"] for item in sampled):
        flags.append("multiple_faces_at_sampled_times")
    if len(hashes) < max(1, len(sampled) // 2):
        flags.append("many_identical_sampled_images")
    sheet = Image.new("RGB", (480, 190), "white")
    for x, item in enumerate(sampled[::max(1, len(sampled) // 3)][:3]):
        image = Image.fromarray(cv2.cvtColor(item["thumbnail"], cv2.COLOR_BGR2RGB))
        sheet.paste(image, (x * 160, 25))
        ImageDraw.Draw(sheet).text((x * 160 + 3, 172), f"Frame {item['position']}; face={item['face']}", fill="black")
    ImageDraw.Draw(sheet).text((4, 4), f"{clip_id} | source label {target[1]}", fill="black")
    thumbnail_path = OUTPUT / "thumbnails" / (clip_id + ".jpg")
    sheet.save(thumbnail_path, quality=85)
    return {"clip_id": clip_id, "participant": path.parent.parent.name, "original_label": target[1],
        "original_path": str(path), "original_sha256": sha256(path), "metadata_frames": declared,
        "decoded_frames": count, "fps": fps, "decoded_seconds": count / fps if fps > 0 else None,
        "sampled_frames": len(sampled), "face_detection_rate": face_rate,
        "sample_quality": [{key: value for key, value in item.items() if key != "thumbnail"} for item in sampled],
        "flags": flags, "thumbnail": str(thumbnail_path.relative_to(OUTPUT)), "human_label_review": "pending"}


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "thumbnails").mkdir(exist_ok=True)
    cv2.setNumThreads(1)
    rows = [row for row in inventory()["train"] if row[2][1] in (0, 1)]
    assert len(rows) == 247
    results, started = [], time.perf_counter()
    with ThreadPoolExecutor(max_workers=6) as pool:
        for result in pool.map(audit, rows):
            results.append(result)
            if len(results) % 40 == 0:
                print(f"TECHNICAL REVIEW {len(results)}/{len(rows)}", flush=True)
    report = {"split": "train", "test_inference": False, "labels_changed": False,
        "originals_changed": False, "human_ratings_fabricated": False, "clips": len(results),
        "flag_counts": dict(Counter(flag for result in results for flag in result["flags"])),
        "flagged_clips": sum(bool(result["flags"]) for result in results),
        "seconds": time.perf_counter() - started, "records": results}
    save_json(OUTPUT / "audit.json", report)
    with (OUTPUT / "technical-review.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        fields = ["clip_id", "participant", "original_label", "metadata_frames", "decoded_frames", "fps",
                  "face_detection_rate", "flags", "human_label_review", "original_path"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows({key: "; ".join(result[key]) if key == "flags" else result[key] for key in fields} for result in results)
    cards = []
    for result in sorted(results, key=lambda item: (not item["flags"], item["original_label"], item["clip_id"])):
        cards.append(f'<article><h2>{html.escape(result["clip_id"])}</h2><p>Original class {result["original_label"]}; '
            f'face detected in {result["face_detection_rate"]:.0%} of samples</p><img src="{html.escape(result["thumbnail"])}" '
            f'alt="Three original training video frames"><p>{html.escape("; ".join(result["flags"]) or "No automated technical flags")}</p>'
            f'<a href="{Path(result["original_path"]).as_uri()}">Open original video</a><p>Human label review: pending</p></article>')
    page = '<!doctype html><html lang="en"><meta charset="utf-8"><title>Minority technical review</title>'
    page += '<style>body{font:16px system-ui;background:#f5f7fa;color:#19314d;margin:24px}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(480px,1fr));gap:18px}article{background:white;padding:16px;border:1px solid #ccd5df;border-radius:10px}h2{font-size:18px}img{max-width:100%}</style>'
    page += f'<h1>247 minority training clips: technical audit</h1><p>{report["flagged_clips"]} clips have automated technical flags. '
    page += 'Flags need inspection; they do not prove that a clip or label is invalid. No original labels were changed.</p>'
    page += '<p>Use the existing training-minority-review.csv for two independent human reviewers. Label ratings remain pending. Local research images; no uploads.</p><main>'
    (OUTPUT / "index.html").write_text(page + "\n".join(cards) + '</main></html>', encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "records"}, indent=2), flush=True)


if __name__ == "__main__":
    main()
