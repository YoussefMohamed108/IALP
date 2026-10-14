"""Local train-only review pack; never changes labels or uses model predictions."""
import base64
from collections import Counter
import csv
import html
from io import BytesIO
import json

import numpy as np
from PIL import Image, ImageDraw

from scripts.engagement_backbone_data import ROOT, cache_directory, inventory, save_json


def main():
    rows = inventory()["train"]
    cache = cache_directory("train", rows)
    index = json.loads((cache / "baseline8.json").read_text())
    if index["clip_ids"] != [r[0] for r in rows] or index["labels"] != [r[2][1] for r in rows]:
        raise ValueError("Train cache identity mismatch")
    pixels = np.load(cache / "baseline8.npy", mmap_mode="r", allow_pickle=False)
    output = ROOT / "output/engagement-minority-review"
    output.mkdir(parents=True, exist_ok=True)
    cards, review = [], []
    counts = {}
    for level in (0, 1):
        selected = [(i, r) for i, r in enumerate(rows) if r[2][1] == level]
        participants = Counter(r[1].parent.parent.name for _, r in selected)
        counts[str(level)] = {"clips": len(selected), "participants": len(participants),
            "largest_participant_share": max(participants.values()) / len(selected)}
        for i, row in selected:
            clip_id, path, _ = row
            montage = Image.new("RGB", (336, 132), "white")
            for position, frame in enumerate((0, 3, 7)):
                montage.paste(Image.fromarray(pixels[i, frame]), (112 * position, 20))
            ImageDraw.Draw(montage).text((4, 3), f"Original class {level} | {clip_id}", fill="black")
            encoded = BytesIO()
            montage.save(encoded, format="JPEG", quality=85)
            uri = base64.b64encode(encoded.getvalue()).decode("ascii")
            safe_id = html.escape(clip_id)
            cards.append(f'<article><h2>{safe_id}</h2><p>Original class {level}; participant '
                f'{html.escape(path.parent.parent.name)}</p><img alt="Three sampled training face crops" '
                f'src="data:image/jpeg;base64,{uri}"><p>Review the original video before judging the label.</p></article>')
            review.append({"clip_id": clip_id, "participant_id": path.parent.parent.name,
                "original_engagement_label": level, "original_video": str(path),
                "crop_usable_yes_no_uncertain": "", "label_agreement_yes_no_uncertain": "",
                "reviewer_1_label": "", "reviewer_2_label": "", "notes": ""})
    csv_path = output / "training-minority-review.csv"
    # Human annotations must never be overwritten by another pack build.
    if not csv_path.exists():
        with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(review[0]))
            writer.writeheader()
            writer.writerows(review)
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        rated = sum(bool(row.get("reviewer_1_label", "").strip() or row.get("reviewer_2_label", "").strip())
                    for row in csv.DictReader(stream))
    page = '''<!doctype html><html lang="en"><meta charset="utf-8"><title>DAiSEE training minority review</title>
<style>body{font:16px system-ui;margin:32px;background:#f4f6f9;color:#172b45}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(350px,1fr));gap:16px}article{background:white;padding:16px;border:1px solid #ccd6e2;border-radius:8px}h2{font-size:16px}img{max-width:100%}</style>
<h1>Training-only minority-class review</h1><p>247 original clips: 34 very-low and 213 low-engagement labels. No labels have been changed. This is a crop/annotation review aid, not model predictions or evidence of a person's mental state.</p>
<p>Inspect the original videos, use two independent human reviewers, record uncertainty, and never relabel just to agree with a model. Blank review columns are in training-minority-review.csv. This file is local only; do not publish participant images.</p><main>'''
    (output / "index.html").write_text(page + "\n".join(cards) + "</main></html>", encoding="utf-8")
    save_json(output / "audit.json", {"split": "train", "test_accessed": False,
        "images_published": False, "labels_changed": False, "rows_with_human_ratings": rated,
        "distribution": counts, "review_rows": len(review), "cache_fingerprint": cache.name})
    print(json.dumps({"output": str(output), "classes": counts, "rows": len(review)}, indent=2))


if __name__ == "__main__":
    main()
