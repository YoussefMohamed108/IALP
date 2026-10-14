"""Read-only active PyTorch/TorchScript parity on saved eight-frame inputs."""
from datetime import datetime, timezone
import json
import time

import numpy as np
import torch

from ai_services.engagement_video_model import EngagementVideoNet
from scripts.engagement_backbone_data import ROOT, cache_directory, inventory, save_json, sha256


def main():
    torch.set_num_threads(4)
    active = ROOT / "data/models/engagement"
    metadata = json.loads((active / "metadata.json").read_text())
    hashes = {name: sha256(active / name) for name in ("model.pt", "model.ts", "metadata.json")}
    if metadata["frames_per_clip"] != 8 or "yunet_aligned" not in metadata["architecture"]:
        raise ValueError("This check is for the unchanged eight-frame aligned R3D runtime")
    rows = inventory()["validation"]
    pixels = np.load(cache_directory("validation", rows) / "baseline8.npy", mmap_mode="r", allow_pickle=False)
    positions = [0, len(rows) // 3, 2 * len(rows) // 3, len(rows) - 1]
    tensor = torch.from_numpy(np.array(pixels[positions], copy=True)).permute(0, 1, 4, 2, 3).float() / 255
    mean = torch.tensor(metadata["normalization_mean"]).view(1, 1, 3, 1, 1)
    std = torch.tensor(metadata["normalization_std"]).view(1, 1, 3, 1, 1)
    tensor = (tensor - mean) / std
    model = EngagementVideoNet(aligned_faces=True).eval()
    model.load_state_dict(torch.load(active / "model.pt", map_location="cpu", weights_only=True))
    scripted = torch.jit.load(str(active / "model.ts"), map_location="cpu").eval()
    start = time.perf_counter()
    with torch.inference_mode():
        eager = model(tensor)
        exported = scripted(tensor)
    difference = float((eager - exported).abs().max())
    if not torch.isfinite(exported).all() or not torch.allclose(eager, exported, atol=1e-5, rtol=1e-5):
        raise ValueError(f"Runtime parity failure: {difference}")
    if hashes != {name: sha256(active / name) for name in hashes}:
        raise ValueError("Active artifacts changed during check")
    report = {"verified_at_utc": datetime.now(timezone.utc).isoformat(), "passed": True,
        "model_version": metadata["model_version"], "frames": 8, "device": "cpu",
        "dtype": "float32", "batch": len(positions), "max_absolute_logit_difference": difference,
        "matching_argmax": bool(torch.equal(eager.argmax(1), exported.argmax(1))),
        "seconds_both_forwards": time.perf_counter() - start, "active_artifacts": hashes,
        "clip_ids": [rows[i][0] for i in positions], "camera_activated": False,
        "limitation": "Small export/inference compatibility check, not an accuracy or full webcam benchmark"}
    save_json(ROOT / "output/engagement-minority-review/runtime-parity.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
