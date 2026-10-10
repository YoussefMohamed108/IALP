from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np
import xgboost as xgb
from fastapi import FastAPI, HTTPException

from .contracts import DropoutRequest, DropoutResponse, RiskFactor


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = Path(os.getenv("IALP_DROPOUT_MODEL_DIR", PROJECT_ROOT / "data" / "models" / "dropout"))
MODEL_PATH = MODEL_DIR / "model.ubj"
METADATA_PATH = MODEL_DIR / "metadata.json"

LABELS = {
    "application_mode": "Application route",
    "application_order": "Application preference order",
    "course_code": "Course",
    "daytime_attendance": "Daytime attendance",
    "previous_qualification": "Previous qualification",
    "previous_qualification_grade": "Previous qualification grade",
    "admission_grade": "Admission grade",
    "debtor": "Outstanding debt status",
    "tuition_fees_up_to_date": "Tuition status",
    "scholarship_holder": "Scholarship status",
    "units_credited": "First-semester credited units",
    "units_enrolled": "First-semester enrolled units",
    "units_evaluated": "First-semester evaluated units",
    "units_approved": "First-semester approved units",
    "average_grade": "First-semester average grade",
    "units_without_evaluations": "Units without evaluation",
}


class DropoutRuntime:
    def __init__(self) -> None:
        if not MODEL_PATH.is_file() or not METADATA_PATH.is_file():
            raise RuntimeError(f"Dropout model artifact is missing from {MODEL_DIR}")
        self.metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
        self.features: list[str] = self.metadata["feature_names"]
        self.medians: dict[str, float] = self.metadata["feature_medians"]
        self.threshold = float(self.metadata["decision_threshold"])
        self.model = xgb.Booster()
        self.model.load_model(MODEL_PATH)
        # Training uses CUDA. CPU inference keeps the small independent service
        # responsive without competing with Qwen for VRAM.
        self.model.set_param({"device": os.getenv("IALP_DROPOUT_DEVICE", "cpu"), "nthread": 4})

    def predict(self, request: DropoutRequest) -> DropoutResponse:
        supplied = request.features.model_dump()
        values = [float(supplied[name]) if supplied.get(name) is not None else float(self.medians[name]) for name in self.features]
        matrix = xgb.DMatrix(np.asarray([values], dtype=np.float32), feature_names=self.features)
        probability = float(self.model.predict(matrix)[0])
        contributions = self.model.predict(matrix, pred_contribs=True)[0]
        base_probability = 1.0 / (1.0 + math.exp(-float(contributions[-1])))
        ordered = sorted(zip(self.features, values, contributions[:-1]), key=lambda item: abs(float(item[2])), reverse=True)[:5]
        factors = []
        for feature, value, contribution in ordered:
            direction = "increases_risk" if contribution >= 0 else "reduces_risk"
            label = LABELS.get(feature, feature.replace("_", " ").title())
            effect = "raised" if contribution >= 0 else "lowered"
            factors.append(RiskFactor(
                feature=feature,
                label=label,
                value=round(float(value), 4),
                shap_value=round(float(contribution), 6),
                direction=direction,
                explanation=f"{label} {effect} this estimate relative to the model baseline; this is an association, not a cause.",
            ))
        boundaries = self.metadata.get("risk_boundaries", {"medium": 0.35, "high": 0.65})
        level = "high" if probability >= boundaries["high"] else "medium" if probability >= boundaries["medium"] else "low"
        return DropoutResponse(
            risk_probability=round(probability, 6),
            risk_level=level,
            warning_triggered=probability >= self.threshold,
            decision_threshold=self.threshold,
            base_probability=round(base_probability, 6),
            top_factors=factors,
            model_version=self.metadata["model_version"],
        )


runtime = DropoutRuntime()
app = FastAPI(title="IALP Dropout Predictor", version="1.0.0")


@app.get("/health")
def health() -> dict:
    return {
        "status": "healthy",
        "module": "dropout-predictor",
        "model_version": runtime.metadata["model_version"],
        "device": os.getenv("IALP_DROPOUT_DEVICE", "cpu"),
        "test_f1": runtime.metadata["test_metrics"]["f1"],
    }


@app.get("/metadata")
def metadata() -> dict:
    return runtime.metadata


@app.post("/predict", response_model=DropoutResponse)
def predict(request: DropoutRequest) -> DropoutResponse:
    try:
        return runtime.predict(request)
    except (ValueError, xgb.core.XGBoostError) as error:
        raise HTTPException(status_code=422, detail="The supplied student signals could not be evaluated") from error
