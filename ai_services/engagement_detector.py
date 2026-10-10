from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from threading import Lock
import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from .contracts import EngagementRequest, EngagementResponse
from .metrics import ServiceMetrics


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = Path(os.getenv("IALP_ENGAGEMENT_MODEL_DIR", PROJECT_ROOT / "data" / "models" / "engagement"))
FACE_MODEL_PATH = Path(os.getenv("IALP_FACE_MODEL_PATH", MODEL_DIR / "face_detection_yunet_2023mar.onnx"))
FACE_REFERENCE = (
    (38.2946, 51.6963), (73.5318, 51.5014), (56.0252, 71.7366), (41.5493, 92.3655), (70.7299, 92.2041),
)


class EngagementRuntime:
    def __init__(self) -> None:
        self.model_path = MODEL_DIR / "model.pt"
        self.torchscript_path = MODEL_DIR / "model.ts"
        self.metadata_path = MODEL_DIR / "metadata.json"
        self.metadata = json.loads(self.metadata_path.read_text(encoding="utf-8")) if self.metadata_path.is_file() else {"model_version": "behavioral-engagement-1.0.0"}
        self.device_name = os.getenv("IALP_ENGAGEMENT_DEVICE", "cpu")
        self._model = None
        self._face_detector = None
        self._lock = Lock()

    @property
    def vision_available(self) -> bool:
        return self.model_path.is_file()

    @property
    def vision_reliability(self) -> float:
        """Use held-out balanced accuracy to calibrate how much vision can influence a result."""
        value = self.metadata.get("test_metrics", {}).get("engagement", {}).get("balanced_accuracy", 0.25)
        return max(0.0, min(float(value), 1.0))

    def model(self):
        if not self.vision_available:
            return None
        with self._lock:
            if self._model is None:
                import torch
                from .engagement_model import EngagementNet, TemporalEngagementNet
                from .engagement_video_model import EngagementVideoNet

                device = torch.device(self.device_name)
                if self.torchscript_path.is_file():
                    model = torch.jit.load(str(self.torchscript_path), map_location=device)
                else:
                    architecture = self.metadata.get("architecture", "")
                    if architecture.startswith(("r3d_18", "r2plus1d_18")):
                        backbone_name = "r2plus1d_18" if architecture.startswith("r2plus1d_18") else "r3d_18"
                        model = EngagementVideoNet(aligned_faces="yunet_aligned" in architecture, backbone_name=backbone_name)
                    elif architecture.startswith("temporal_"):
                        model = TemporalEngagementNet()
                    else:
                        model = EngagementNet()
                    model.load_state_dict(torch.load(self.model_path, map_location=device, weights_only=True))
                model.to(device).eval()
                self._model = model
            return self._model

    def align_face(self, image):
        import cv2
        import numpy as np

        if not FACE_MODEL_PATH.is_file():
            raise ValueError("The face-alignment model is unavailable")
        height, width = image.shape[:2]
        with self._lock:
            if self._face_detector is None:
                self._face_detector = cv2.FaceDetectorYN.create(str(FACE_MODEL_PATH), "", (width, height), 0.60, 0.3, 5000)
            self._face_detector.setInputSize((width, height))
            faces = self._face_detector.detect(image)[1]
        if faces is None or not len(faces):
            raise ValueError("No face was detected in the consented camera frames")
        face = max(faces, key=lambda row: float(row[2] * row[3]))
        landmarks = np.asarray(
            [[face[4], face[5]], [face[6], face[7]], [face[8], face[9]], [face[10], face[11]], [face[12], face[13]]],
            dtype=np.float32,
        )
        reference = np.asarray(FACE_REFERENCE, dtype=np.float32)
        transform, _inliers = cv2.estimateAffinePartial2D(landmarks, reference, method=cv2.LMEDS)
        if transform is None:
            raise ValueError("The detected face could not be aligned")
        return cv2.warpAffine(image, transform, (112, 112), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)

    def image_probabilities(self, encoded_frames: list[str]):
        import cv2
        import numpy as np
        import torch
        from .engagement_model import IMAGE_MEAN, IMAGE_SIZE, IMAGE_STD

        image_size = int(self.metadata.get("image_size", IMAGE_SIZE))
        frame_target = int(self.metadata.get("frames_per_clip", 1))
        video_model = self.metadata.get("architecture", "").startswith(("r3d_18", "r2plus1d_18"))
        decoded = []
        for encoded in encoded_frames[:frame_target]:
            payload = encoded.split(",", 1)[1] if encoded.startswith("data:") and "," in encoded else encoded
            try:
                raw = base64.b64decode(payload, validate=True)
            except (ValueError, TypeError) as error:
                raise ValueError("Invalid image encoding") from error
            image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("Image could not be decoded")
            if video_model and "yunet_aligned" in self.metadata.get("architecture", ""):
                image = self.align_face(image)
            else:
                image = cv2.resize(image, (image_size, image_size), interpolation=cv2.INTER_AREA)
            image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            decoded.append(image)
        if not decoded:
            raise ValueError("At least one image frame is required")
        while len(decoded) < frame_target:
            decoded.append(decoded[-1].copy())
        tensor = torch.from_numpy(np.stack(decoded)).permute(0, 3, 1, 2).unsqueeze(0).float().div_(255)
        mean_values = self.metadata.get("normalization_mean", IMAGE_MEAN)
        std_values = self.metadata.get("normalization_std", IMAGE_STD)
        mean = torch.tensor(mean_values).view(1, 1, 3, 1, 1)
        standard_deviation = torch.tensor(std_values).view(1, 1, 3, 1, 1)
        device = torch.device(self.device_name)
        tensor = tensor.sub_(mean).div_(standard_deviation).to(device)
        model = self.model()
        if model is None:
            raise ValueError("Vision model is unavailable")
        with torch.inference_mode():
            return torch.softmax(model(tensor)[0], dim=-1).cpu().numpy()

    def predict(self, request: EngagementRequest) -> EngagementResponse:
        if not request.consent:
            raise PermissionError("Explicit engagement consent is required")
        signals = request.signals
        total = signals.active_seconds + signals.idle_seconds
        activity_ratio = signals.active_seconds / total if total > 0 else 0.5
        focus_score = max(0.0, 1.0 - min(signals.focus_changes / 12.0, 1.0))
        latency_score = 0.5 if signals.response_latency_seconds is None else max(0.0, min(1.0, 1.0 - signals.response_latency_seconds / 120.0))
        accuracy_score = signals.recent_accuracy if signals.recent_accuracy is not None else 0.5
        behavioral = 0.45 * activity_ratio + 0.20 * focus_score + 0.15 * latency_score + 0.20 * accuracy_score
        used = ["active_idle_ratio", "focus_changes"]
        if signals.response_latency_seconds is not None:
            used.append("response_latency")
        if signals.recent_accuracy is not None:
            used.append("recent_accuracy")
        boredom = max(0.0, min(1.0, 1.0 - behavioral))
        confusion = max(0.0, min(1.0, (1.0 - accuracy_score) * 0.7 + (1.0 - latency_score) * 0.3))
        frustration = max(0.0, min(1.0, confusion * (1.0 - activity_ratio)))
        confidence = 0.45
        encoded_frames = request.image_frames_base64 or ([request.image_base64] if request.image_base64 else [])
        if encoded_frames:
            probabilities = self.image_probabilities(encoded_frames)
            levels = (0.0, 1.0 / 3.0, 2.0 / 3.0, 1.0)
            visual = probabilities @ levels
            if probabilities.ndim == 1:
                visual_engagement = float(visual)
            else:
                boredom, visual_engagement, confusion, frustration = (float(value) for value in visual)
            # DAiSEE is highly imbalanced and the current held-out model is intentionally
            # treated as experimental. Its measured reliability limits both its influence
            # and the confidence exposed to users.
            vision_weight = max(0.15, min(0.40, self.vision_reliability))
            behavioral = vision_weight * visual_engagement + (1.0 - vision_weight) * behavioral
            engagement_probabilities = probabilities if probabilities.ndim == 1 else probabilities[1]
            confidence = min(float(max(engagement_probabilities)), self.vision_reliability + 0.20, 0.60)
            used.append("opt_in_video_burst" if len(encoded_frames) > 1 else "opt_in_snapshot")
        index = max(0.0, min(1.0, behavioral))
        status = "engaged" if index >= 0.67 else "uncertain" if index >= 0.4 else "disengaged"
        return EngagementResponse(
            engagement_index=round(index, 6),
            status=status,
            engagement_level=min(3, max(0, round(index * 3))),
            boredom_probability=round(boredom, 6),
            confusion_probability=round(confusion, 6),
            frustration_probability=round(frustration, 6),
            confidence=round(max(0.0, min(confidence, 1.0)), 6),
            signals_used=used,
            image_retained=False,
            notice="This opt-in signal supports self-reflection and teaching support only. No image is stored, and disabling consent has no penalty.",
            model_version=self.metadata["model_version"],
        )


runtime = EngagementRuntime()
app = FastAPI(title="IALP Opt-in Engagement Detector", version="1.0.0")
metrics = ServiceMetrics("engagement-detector")


@app.get("/health")
def health() -> dict:
    return {
        "status": "healthy", "module": "engagement-detector", "api_version": "v1",
        "model_version": runtime.metadata["model_version"], "vision_available": runtime.vision_available,
        "artifact_format": "torchscript" if runtime.torchscript_path.is_file() else "state_dict" if runtime.model_path.is_file() else "behavioral_only",
        "held_out_engagement_balanced_accuracy": runtime.vision_reliability if runtime.vision_available else None,
        "release_status": "experimental_assistive_only" if runtime.vision_available else "behavioral_only",
    }


@app.post("/predict", response_model=EngagementResponse)
def predict(request: EngagementRequest) -> EngagementResponse:
    started = time.perf_counter()
    try:
        return runtime.predict(request)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    finally:
        metrics.record(time.perf_counter() - started)


@app.get("/metrics", response_class=PlainTextResponse)
def service_metrics() -> str:
    return metrics.render()
