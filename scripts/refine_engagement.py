"""Bounded GPU fine-tuning with frozen BatchNorm and validation-only selection."""
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_services.engagement_video_model import EngagementVideoNet
from scripts.train_engagement_video_model import make_loader, prepare, class_weights, objective
from scripts.model_quality import classification_metrics, engagement_acceptance, assert_disjoint


def freeze_normalization(model):
    for layer in model.modules():
        if isinstance(layer, nn.modules.batchnorm._BatchNorm):
            layer.eval()
            for parameter in layer.parameters():
                parameter.requires_grad_(False)


@torch.inference_mode()
def evaluate(model, loader, device):
    model.eval()
    logits, labels = [], []
    for frames, targets in loader:
        with torch.autocast("cuda", dtype=torch.bfloat16):
            logits.append(model(prepare(frames, device, False)).float().cpu().numpy())
        labels.append(targets.numpy())
    return classification_metrics(np.concatenate(labels), np.concatenate(logits))


def main():
    if not torch.cuda.is_available():
        raise SystemExit("CUDA required")
    out = ROOT / "data/models/engagement/refined-candidate-20261013"
    if (out / "report.json").exists():
        raise SystemExit("Completed experiment must not be retuned against its test results")
    out.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(89)
    np.random.seed(89)
    torch.set_num_threads(6)
    torch.backends.cudnn.benchmark = True
    device = torch.device("cuda")
    source = ROOT / "data/models/engagement/model.pt"
    metadata = json.loads(source.with_name("metadata.json").read_text())
    baseline = EngagementVideoNet(aligned_faces=True).to(device)
    baseline.load_state_dict(torch.load(source, map_location="cpu", weights_only=True))
    model = copy.deepcopy(baseline)
    for name, parameter in model.named_parameters():
        parameter.requires_grad_(name.startswith(("backbone.layer3", "backbone.layer4", "backbone.fc")))
    freeze_normalization(model)
    model.backbone.fc[0].p = .5
    train, train_data = make_loader("train", 12, True, True)
    val, val_data = make_loader("validation", 24, False, True)
    assert_disjoint({"train": train_data.clip_ids, "validation": val_data.clip_ids})
    baseline_validation = evaluate(baseline, val, device)
    parameters = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(parameters, lr=1e-5, weight_decay=.01)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=8, eta_min=1e-6)
    weights = class_weights(train_data.targets, .35, device)
    best_state, best_metrics, best_epoch = None, None, 0
    history = []
    started = time.perf_counter()
    for epoch in range(1, 9):
        model.train()
        freeze_normalization(model)
        losses = []
        for frames, targets in train:
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                loss = objective(model(prepare(frames, device, True)), targets.to(device), weights, 0.)
            loss.backward()
            nn.utils.clip_grad_norm_(parameters, 1.)
            optimizer.step()
            losses.append(float(loss.detach()))
        scheduler.step()
        metrics = evaluate(model, val, device)
        score = .6 * metrics["accuracy"] + .4 * metrics["macro_f1"]
        row = {"epoch": epoch, "loss": float(np.mean(losses)), "validation": metrics}
        history.append(row)
        print(json.dumps(row), flush=True)
        (out / "training-progress.json").write_text(json.dumps(history, indent=2))
        if best_metrics is None or score > .6 * best_metrics["accuracy"] + .4 * best_metrics["macro_f1"]:
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            best_metrics, best_epoch = metrics, epoch
        if epoch - best_epoch >= 3:
            break
    torch.save(best_state, out / "model.pt")
    (out / "selection.json").write_text(json.dumps({"epoch": best_epoch, "validation": best_metrics}, indent=2))
    model.load_state_dict(best_state)
    test, test_data = make_loader("test", 24, False, True)
    assert_disjoint({"train": train_data.clip_ids, "validation": val_data.clip_ids, "test": test_data.clip_ids})
    old_test = evaluate(baseline, test, device)
    new_test = evaluate(model, test, device)
    gates = engagement_acceptance(best_metrics, baseline_validation, new_test, old_test)
    torch.jit.save(torch.jit.script(model.cpu().eval()), str(out / "model.ts"))
    metadata.update(model_version="daisee-r3d18-frozen-bn-1.1.0",
                    validation_metrics={"engagement": best_metrics}, test_metrics={"engagement": new_test},
                    promoted=False, gates=gates, generated_at=datetime.now(timezone.utc).isoformat())
    metadata["training"] = {"epochs": len(history), "best_epoch": best_epoch, "seed": 89,
                            "method": "Freeze early layers and all BatchNorm; regularized late-layer fine-tuning with CE + ordinal loss",
                            "selection": "validation only; fixed eight-epoch maximum and three-epoch patience",
                            "source_weight_sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    metadata["limitations"].append("Historical test regression set; new independent external validation required")
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2))
    report = {"baseline_validation": baseline_validation, "baseline_test": old_test,
              "candidate_validation": best_metrics, "candidate_test": new_test,
              "gates": gates, "history": history, "seconds": time.perf_counter()-started,
              "device": torch.cuda.get_device_name(0), "promoted": False}
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({"gates": gates, "test": new_test, "seconds": report["seconds"]}), flush=True)


if __name__ == "__main__":
    main()
