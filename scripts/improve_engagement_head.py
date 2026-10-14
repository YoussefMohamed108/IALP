"""GPU feature extraction and validation-selected regularized engagement head.

No deployed artifact is replaced. The existing test set is a historical
regression set, not a newly unseen benchmark. Never use its scores for selection.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_services.engagement_video_model import EngagementVideoNet
from scripts.train_engagement_video_model import make_loader, prepare
from scripts.model_quality import classification_metrics, engagement_acceptance, assert_disjoint

OUT = ROOT / "data/models/engagement/quality-candidate-20261013"


@torch.inference_mode()
def features(model, split, device, legacy=False):
    loader, dataset = make_loader(split, 16, False, True, legacy=legacy)
    captured = []
    handle = model.backbone.fc.register_forward_pre_hook(lambda module, args: captured.append(args[0].float().cpu().numpy()))
    scores = []
    try:
        for index, (frames, targets) in enumerate(loader):
            with torch.autocast("cuda", dtype=torch.bfloat16):
                scores.append(model(prepare(frames, device, False)).float().cpu().numpy())
            if index % 50 == 0:
                print(f"GPU extraction {split}: {min((index+1)*16,len(dataset))}/{len(dataset)}", flush=True)
    finally:
        handle.remove()
    return np.concatenate(captured), dataset.targets.numpy(), np.concatenate(scores), dataset.clip_ids


def main():
    if not torch.cuda.is_available():
        raise SystemExit("CUDA required for this experiment")
    OUT.mkdir(parents=True, exist_ok=True)
    if (OUT / "report.json").exists():
        raise SystemExit("Experiment already completed; do not rerun against its test results")
    started = time.perf_counter()
    device = torch.device("cuda")
    torch.set_num_threads(6)
    model = EngagementVideoNet(aligned_faces=True).to(device).eval()
    source = ROOT / "data/models/engagement/model.pt"
    model.load_state_dict(torch.load(source, map_location="cpu", weights_only=True))
    metadata = json.loads(source.with_name("metadata.json").read_text())
    extracted = {split: features(model, split, device) for split in ("train", "validation")}
    assert_disjoint({s: v[3] for s, v in extracted.items()})
    train_x, train_y, _, _ = extracted["train"]
    val_x, val_y, baseline_logits, _ = extracted["validation"]
    scaler = StandardScaler().fit(train_x)
    train_x, val_x = scaler.transform(train_x), scaler.transform(val_x)
    baseline_validation = classification_metrics(val_y, baseline_logits)
    candidates = []
    best = None
    # Predeclared finite search. No test features/labels loaded until locked.
    for regularization in (.001, .01, .1, 1.):
        for exponent in (0., .25, .5):
            counts = np.bincount(train_y, minlength=4)
            weights = (counts.mean() / np.maximum(counts, 1)) ** exponent
            classifier = LogisticRegression(C=regularization, solver="lbfgs", max_iter=500, random_state=42)
            classifier.fit(train_x, train_y, sample_weight=weights[train_y])
            metrics = classification_metrics(val_y, classifier.decision_function(val_x))
            score = .6 * metrics["accuracy"] + .4 * metrics["macro_f1"]
            row = {"C": regularization, "weight_exponent": exponent, "validation": metrics, "score": score}
            candidates.append(row)
            print(json.dumps(row), flush=True)
            if best is None or score > best[0]:
                best = (score, classifier, row)
    selected = best[1]
    # Persist the selection decision BEFORE loading the test set.
    (OUT / "selection.json").write_text(json.dumps({"selected": best[2], "candidates": candidates}, indent=2))
    test_x, test_y, baseline_test_logits, test_ids = features(model, "test", device)
    assert_disjoint({**{s: v[3] for s, v in extracted.items()}, "test": test_ids})
    candidate_test = classification_metrics(test_y, selected.decision_function(scaler.transform(test_x)))
    baseline_test = classification_metrics(test_y, baseline_test_logits)
    accepted = engagement_acceptance(best[2]["validation"], baseline_validation, candidate_test, baseline_test)
    weight = selected.coef_ / scaler.scale_[None, :]
    bias = selected.intercept_ - weight @ scaler.mean_
    with torch.no_grad():
        model.backbone.fc[1].weight.copy_(torch.tensor(weight, dtype=torch.float32, device=device))
        model.backbone.fc[1].bias.copy_(torch.tensor(bias, dtype=torch.float32, device=device))
        model.output_bias.zero_()
    state = {k: v.detach().cpu() for k, v in model.state_dict().items()}
    torch.save(state, OUT / "model.pt")
    torch.jit.save(torch.jit.script(model.cpu().eval()), str(OUT / "model.ts"))
    metadata.update(model_version="daisee-r3d18-regularized-head-1.1.0",
                    generated_at=datetime.now(timezone.utc).isoformat(),
                    validation_metrics={"engagement": best[2]["validation"]},
                    test_metrics={"engagement": candidate_test}, promoted=False)
    metadata["training"] = {"method": "Frozen locally fine-tuned R3D features + regularized four-class logistic head",
                            "selection": best[2], "selection_split": "Official validation only",
                            "source_weight_sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    metadata["gates"] = accepted
    metadata["limitations"].append("Test clips have been evaluated historically; independent external validation still required")
    (OUT / "metadata.json").write_text(json.dumps(metadata, indent=2))
    report = {"baseline_validation": baseline_validation, "baseline_test": baseline_test,
              "selected_validation": best[2]["validation"], "candidate_test": candidate_test,
              "gates": accepted, "device": torch.cuda.get_device_name(0),
              "seconds": time.perf_counter()-started, "promoted": False}
    (OUT / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
