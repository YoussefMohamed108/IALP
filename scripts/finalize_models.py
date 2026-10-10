"""Build and verify the local IALP model release registry.

This script never trains on new data. It verifies the approved artifacts, exports the
engagement network to TorchScript, runs representative inference, and writes a
machine-readable release report under data/.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MODELS = ROOT / "data" / "models"
EVALUATIONS = ROOT / "data" / "evaluations"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def artifact(path: Path, *, hash_file: bool = True) -> dict:
    if not path.is_file():
        raise FileNotFoundError(path)
    result = {"path": path.relative_to(ROOT).as_posix(), "bytes": path.stat().st_size}
    if hash_file:
        result["sha256"] = sha256(path)
    return result


def export_engagement() -> Path:
    import torch

    from ai_services.engagement_model import EngagementNet, IMAGE_SIZE, TEMPORAL_FRAMES, TemporalEngagementNet
    from ai_services.engagement_video_model import EngagementVideoNet

    state_path = MODELS / "engagement" / "model.pt"
    target = state_path.with_name("model.ts")
    metadata = json.loads((state_path.with_name("metadata.json")).read_text(encoding="utf-8"))
    architecture = metadata.get("architecture", "")
    video = architecture.startswith(("r3d_18", "r2plus1d_18"))
    temporal = architecture.startswith("temporal_")
    backbone_name = "r2plus1d_18" if architecture.startswith("r2plus1d_18") else "r3d_18"
    model = EngagementVideoNet(aligned_faces="yunet_aligned" in architecture, backbone_name=backbone_name) if video else TemporalEngagementNet() if temporal else EngagementNet()
    model.load_state_dict(torch.load(state_path, map_location="cpu", weights_only=True))
    model.eval()
    image_size = int(metadata.get("image_size", IMAGE_SIZE))
    if temporal or video:
        exported = torch.jit.script(model)
    else:
        exported = torch.jit.trace(model, torch.zeros(1, 3, image_size, image_size), strict=True)
    torch.jit.save(exported, target)
    return target


def verify_dropout() -> dict:
    from ai_services.contracts import DropoutFeatures, DropoutRequest
    from ai_services.dropout_predictor import runtime

    result = runtime.predict(DropoutRequest(student_id=1, features=DropoutFeatures(
        admission_grade=126.6, previous_qualification_grade=133.1, units_enrolled=6,
        units_evaluated=8, units_approved=6, average_grade=12.4,
        tuition_fees_up_to_date=1, debtor=0, scholarship_holder=0, daytime_attendance=1,
    )))
    return {"passed": 0 <= result.risk_probability <= 1, "sample_level": result.risk_level}


def verify_originality() -> dict:
    from ai_services.contracts import OriginalityRequest, SourceDocument
    from ai_services.originality_checker import runtime

    text = "Backpropagation calculates gradients by applying the chain rule through successive neural network layers. " * 3
    result = runtime.predict(OriginalityRequest(text=text, documents=[SourceDocument(name="lecture.txt", text=text)]))
    return {"passed": result.matched_text_percent > 0 and result.requires_teacher_review, "matched_text_percent": result.matched_text_percent}


def verify_engagement() -> dict:
    import cv2
    import numpy as np
    import torch

    from ai_services.contracts import EngagementRequest
    from ai_services.engagement_detector import runtime

    runtime.device_name = "cuda" if torch.cuda.is_available() else "cpu"
    metadata = json.loads((MODELS / "engagement" / "metadata.json").read_text(encoding="utf-8"))
    frame = np.zeros((96, 96, 3), dtype=np.uint8)
    if "yunet_aligned" in metadata.get("architecture", ""):
        dataset = ROOT / "data" / "datasets" / "raw" / "engagement" / "daisee" / "files" / "DAiSEE" / "DataSet" / "Test"
        sample = next(dataset.rglob("*.avi"), None) if dataset.is_dir() else None
        if sample is not None:
            capture = cv2.VideoCapture(str(sample))
            capture.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(capture.get(cv2.CAP_PROP_FRAME_COUNT)) // 2))
            ok, candidate = capture.read()
            capture.release()
            if ok and candidate is not None:
                frame = candidate
    _ok, encoded = cv2.imencode(".jpg", frame)
    payload = base64.b64encode(encoded).decode()
    result = runtime.predict(EngagementRequest(
        consent=True, image_frames_base64=[payload] * int(metadata.get("frames_per_clip", 1)),
        signals={"active_seconds": 30, "idle_seconds": 5, "focus_changes": 1},
    ))
    return {"passed": result.image_retained is False, "device": runtime.device_name, "confidence": result.confidence}


def verify_statistical_services() -> dict:
    from ai_services.adaptive_difficulty import adapt
    from ai_services.contracts import DifficultyRequest, PathRequest
    from ai_services.path_recommender import recommend

    path = recommend(PathRequest(concepts=[{"concept": "Foundations", "mastery": 0.3}]))
    difficulty = adapt(DifficultyRequest(concept="Foundations", candidates=[{"item_id": "item-1", "difficulty": 0}]))
    return {"passed": bool(path.recommendations) and difficulty.next_item is not None}


def main() -> None:
    dropout_metadata = json.loads((MODELS / "dropout" / "metadata.json").read_text(encoding="utf-8"))
    originality_metadata = json.loads((MODELS / "originality" / "ai_text_metadata.json").read_text(encoding="utf-8"))
    pan_metadata = json.loads((MODELS / "originality" / "pan_evaluation.json").read_text(encoding="utf-8"))
    engagement_metadata = json.loads((MODELS / "engagement" / "metadata.json").read_text(encoding="utf-8"))
    engagement_ts = export_engagement()
    qwen_smoke_path = EVALUATIONS / "qwen_gpu_smoke.json"
    qwen_smoke = json.loads(qwen_smoke_path.read_text(encoding="utf-8")) if qwen_smoke_path.is_file() else None

    report = {
        "registry_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "release_stage": "pre_deployment_candidate",
        "models": [
            {
                "slug": "qwen3-4b", "kind": "pretrained_foundation", "version": "Qwen3-4B",
                "used_by": ["quiz-generator", "automated-grader", "slide-summarizer", "tutoring-chatbot"],
                "status": "approved_local_gpu", "format": "safetensors", "human_review_required": True,
                "artifacts": [artifact(MODELS / "Qwen3-4B" / "config.json"), artifact(MODELS / "Qwen3-4B" / "model.safetensors.index.json")],
                "smoke": {
                    "passed": bool(qwen_smoke and qwen_smoke.get("runtime", {}).get("loaded") and all(name in qwen_smoke for name in ("summary", "quiz", "grader", "tutor"))),
                    "device": qwen_smoke.get("runtime", {}).get("device") if qwen_smoke else None,
                    "report": artifact(qwen_smoke_path) if qwen_smoke else None,
                },
            },
            {
                "slug": "dropout-xgboost", "kind": "locally_trained", "version": dropout_metadata["model_version"],
                "used_by": ["dropout-predictor"], "status": "approved_research_candidate", "format": "xgboost-ubj",
                "metrics": dropout_metadata["test_metrics"], "gate": {"metric": "f1", "minimum": 0.85, "passed": dropout_metadata["test_metrics"]["f1"] >= 0.85},
                "human_review_required": True, "artifacts": [artifact(MODELS / "dropout" / "model.ubj"), artifact(MODELS / "dropout" / "metadata.json")],
                "smoke": verify_dropout(),
            },
            {
                "slug": "originality-stylometry", "kind": "locally_trained", "version": originality_metadata["model_version"],
                "used_by": ["plagiarism-detector"], "status": "approved_screening_candidate", "format": "joblib",
                "metrics": {"held_out_academic": originality_metadata["held_out_academic_metrics"], "pan_matching": {key: pan_metadata[key] for key in ("precision", "recall", "f1")}},
                "gate": {"metric": "held_out_precision", "minimum": 0.9, "passed": originality_metadata["held_out_academic_metrics"]["precision"] >= 0.9},
                "human_review_required": True, "artifacts": [artifact(MODELS / "originality" / "ai_text_detector.joblib"), artifact(MODELS / "originality" / "ai_text_metadata.json")],
                "smoke": verify_originality(),
            },
            {
                "slug": "minilm-l6-v2", "kind": "pretrained_embedding", "version": "all-MiniLM-L6-v2",
                "used_by": ["plagiarism-detector", "tutoring-chatbot", "knowledge-service"], "status": "approved_local_embedding",
                "format": "safetensors", "artifacts": [artifact(MODELS / "originality" / "all-MiniLM-L6-v2" / "model.safetensors")],
            },
            {
                "slug": "daisee-engagement", "kind": "locally_trained", "version": engagement_metadata["model_version"],
                "used_by": ["engagement-detector"], "status": "experimental_assistive_only", "format": "torchscript+state_dict",
                "metrics": engagement_metadata["test_metrics"],
                "gate": {
                    "metric": "four_class_accuracy",
                    "minimum": engagement_metadata.get("gates", {}).get("external_four_class_reference_accuracy", 0.6359),
                    "passed": engagement_metadata.get("gates", {}).get("meets_external_reference", False),
                },
                "human_review_required": True, "image_retention": False,
                "artifacts": [
                    artifact(MODELS / "engagement" / "model.pt"),
                    artifact(engagement_ts),
                    artifact(MODELS / "engagement" / "metadata.json"),
                    artifact(MODELS / "engagement" / "face_detection_yunet_2023mar.onnx"),
                ],
                "smoke": verify_engagement(),
            },
            {
                "slug": "learning-algorithms", "kind": "deterministic_statistical", "version": "collaborative-path-1.0.0+rasch-map-1.0.0",
                "used_by": ["path-recommender", "adaptive-difficulty"], "status": "approved_research_candidate", "smoke": verify_statistical_services(),
            },
        ],
    }
    report["all_artifact_smokes_passed"] = all(model.get("smoke", {"passed": True})["passed"] for model in report["models"])
    EVALUATIONS.mkdir(parents=True, exist_ok=True)
    (MODELS / "registry.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (EVALUATIONS / "model_release_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"models": len(report["models"]), "all_artifact_smokes_passed": report["all_artifact_smokes_passed"], "registry": "data/models/registry.json"}, indent=2))
    if not report["all_artifact_smokes_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
