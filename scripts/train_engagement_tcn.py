"""Temporal-convolution candidate using existing pretrained spatial feature cache.

Inspired by spatial + TCN DAiSEE literature, not a claimed paper reproduction.
Frozen eight-frame features and a finite validation-only search keep this run
small and reproducible. No active artifacts are replaced.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

import numpy as np
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_services.engagement_tcn import EngagementTCN
from ai_services.engagement_model import IMAGE_MEAN, IMAGE_STD
from scripts.model_quality import classification_metrics, assert_disjoint, engagement_acceptance
from scripts.train_engagement_video_model import class_weights


def data(split):
    path = ROOT / f"data/cache/engagement/{split}-temporal-v2-all-8x160.npz"
    stored = np.load(path)
    return stored["features"].astype(np.float32), stored["labels"][:, 1], stored["clip_ids"].tolist()


@torch.inference_mode()
def evaluate(model, features, labels):
    model.eval()
    logits = torch.cat([model.from_features(batch).cpu() for batch in features.split(128)]).numpy()
    return classification_metrics(labels, logits)


def main():
    out = ROOT / "data/models/engagement/tcn-candidate-20261013"
    if (out / "report.json").exists():
        raise SystemExit("Do not retune completed experiment against test results")
    if not torch.cuda.is_available():
        raise SystemExit("CUDA required")
    out.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(6)
    torch.manual_seed(2026)
    np.random.seed(2026)
    started = time.perf_counter()
    train_x, train_y, train_ids = data("train")
    val_x, val_y, val_ids = data("validation")
    assert_disjoint({"train": train_ids, "validation": val_ids})
    train_tensor = torch.tensor(train_x, device="cuda")
    val_tensor = torch.tensor(val_x, device="cuda")
    labels = torch.tensor(train_y, device="cuda", dtype=torch.long)
    mean = train_tensor.mean((0,1))
    std = train_tensor.std((0,1)).clamp_min(.05)
    best, history = None, []
    for exponent in (0., .2, .4):
        model = EngagementTCN().cuda()
        model.feature_mean.copy_(mean)
        model.feature_std.copy_(std)
        for parameter in model.encoder.parameters():
            parameter.requires_grad_(False)
        params = [p for p in model.parameters() if p.requires_grad]
        optimizer = torch.optim.AdamW(params, lr=.0003, weight_decay=.02)
        weights = class_weights(labels.cpu(), exponent, torch.device("cuda"))
        local_best, patience = -1., 0
        for epoch in range(1, 31):
            model.train()
            for indices in torch.randperm(len(labels), device="cuda").split(128):
                optimizer.zero_grad(set_to_none=True)
                logits = model.from_features(train_tensor[indices])
                loss = nn.functional.cross_entropy(logits, labels[indices], weight=weights, label_smoothing=.05)
                loss.backward()
                nn.utils.clip_grad_norm_(params, 1)
                optimizer.step()
            metrics = evaluate(model, val_tensor, val_y)
            score = .6*metrics["accuracy"] + .4*metrics["macro_f1"]
            row = {"weight_exponent": exponent, "epoch": epoch, "validation": metrics}
            history.append(row)
            if best is None or score > best[0]:
                best = (score, {k: v.detach().cpu().clone() for k,v in model.state_dict().items()}, row)
            if score > local_best:
                local_best, patience = score, 0
            else:
                patience += 1
            if epoch % 5 == 0:
                print(json.dumps(row), flush=True)
            if patience >= 5:
                break
    (out / "selection.json").write_text(json.dumps({"selected": best[2], "history": history}, indent=2))
    test_x, test_y, test_ids = data("test")
    assert_disjoint({"train": train_ids, "validation": val_ids, "test": test_ids})
    # Frozen encoder is restored to its original pretrained weights, not the
    # random unused encoder initialization carried during feature-head fitting.
    model = EngagementTCN(pretrained=True).cuda().eval()
    state = {k:v for k,v in best[1].items() if not k.startswith("encoder.")}
    model.load_state_dict(state, strict=False)
    test = evaluate(model, torch.tensor(test_x, device="cuda"), test_y)
    current = json.loads((ROOT / "data/models/engagement/metadata.json").read_text())
    gates = engagement_acceptance(best[2]["validation"], current["validation_metrics"]["engagement"], test, current["test_metrics"]["engagement"])
    torch.save(model.cpu().state_dict(), out / "model.pt")
    torch.jit.save(torch.jit.script(model.eval()), str(out / "model.ts"))
    metadata = {**current, "model_version": "daisee-mobilenet-tcn-1.1.0", "architecture": "mobilenet_tcn_raw_views",
                "image_size":160, "normalization_mean":list(IMAGE_MEAN), "normalization_std":list(IMAGE_STD),
                "validation_metrics":{"engagement":best[2]["validation"]}, "test_metrics":{"engagement":test},
                "gates":gates, "promoted":False, "generated_at":datetime.now(timezone.utc).isoformat(),
                "training":{"method":"Frozen MobileNet spatial features, native eight-frame TCN", "selected":best[2]},
                "split_sizes":{"train":len(train_y),"validation":len(val_y),"test":len(test_y)},
                "face_alignment":"raw full-frame and central upper-body views"}
    metadata.pop("model_frames", None)
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2))
    report = {"selected":best[2], "candidate_test":test, "gates":gates,
              "seconds":time.perf_counter()-started,"promoted":False}
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
