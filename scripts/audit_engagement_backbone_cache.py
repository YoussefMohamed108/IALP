"""Create local train-only contact sheets; never modifies labels or clips."""
import json

import numpy as np
from PIL import Image, ImageDraw

from scripts.engagement_backbone_data import ROOT, cache_directory, inventory, save_json


def main():
    rows = inventory()["train"]
    directory = cache_directory("train", rows)
    progress = json.loads((directory / "progress.json").read_text())
    completed = progress["completed"]
    selected = []
    for level in range(4):
        selected.extend([i for i, r in enumerate(rows[:completed]) if r[2][1] == level][:2])
    # Include low-sharpness and face-alignment fallback cases for inspection.
    quality = progress["quality"]
    selected.extend(sorted(range(completed), key=lambda i: quality[i]["min_face_sharpness"])[:2])
    selected.extend(sorted(range(completed), key=lambda i: quality[i]["fallback_frames"], reverse=True)[:2])
    selected = list(dict.fromkeys(selected))
    faces = np.load(directory / "face.npy", mmap_mode="r")
    raw = np.load(directory / "raw.npy", mmap_mode="r")
    sheet = Image.new("RGB", (1040, len(selected) * 150 + 40), "white")
    draw = ImageDraw.Draw(sheet)
    draw.text((12, 10), "TRAIN ONLY: raw + aligned face at positions 0 / 7 / 15. Labels unchanged.", fill="black")
    audit = []
    for row, index in enumerate(selected):
        top = 40 + row * 150
        draw.text((8, top), f"{rows[index][0]}\nclass={rows[index][2][1]}\nfallbacks={quality[index]['fallback_frames']}", fill="black")
        for col, frame in enumerate((0, 7, 15)):
            sheet.paste(Image.fromarray(raw[index, frame]).resize((144, 112)), (155 + col * 290, top))
            sheet.paste(Image.fromarray(faces[index, frame]), (305 + col * 290, top))
        audit.append({"clip_id": rows[index][0], "label": rows[index][2][1], **quality[index]})
    target = ROOT / "output/engagement-backbone-audit"
    target.mkdir(parents=True, exist_ok=True)
    sheet.save(target / "train-contact-sheet.jpg", quality=92)
    save_json(target / "train-contact-sheet.json", {"cached_clips": completed, "selected": audit})
    print(target / "train-contact-sheet.jpg")


if __name__ == "__main__":
    main()
