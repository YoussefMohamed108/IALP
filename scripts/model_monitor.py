"""Offline governance check for scheduled model monitoring and retraining triggers."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import hashlib

from sqlalchemy import Integer, cast, func, select


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.database import SessionLocal  # noqa: E402
from app.models import EngagementObservation, ModelFeedback, RiskAssessment  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    report: dict = {"status": "healthy", "triggers": [], "modules": {}}
    registry_path = ROOT / "data" / "models" / "registry.json"
    if registry_path.is_file():
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        integrity = []
        for model in registry["models"]:
            for item in model.get("artifacts", []):
                path = ROOT / item["path"]
                valid = path.is_file() and ("sha256" not in item or sha256(path) == item["sha256"])
                integrity.append({"model": model["slug"], "path": item["path"], "valid": valid})
                if not valid:
                    report["triggers"].append({"module": model["slug"], "reason": "artifact_integrity_failure"})
        report["artifact_integrity"] = integrity
    else:
        report["triggers"].append({"module": "registry", "reason": "model_registry_missing"})
    with SessionLocal() as db:
        rows = db.execute(
            select(ModelFeedback.module, func.count(ModelFeedback.id), func.sum(cast(ModelFeedback.approved, Integer)))
            .group_by(ModelFeedback.module)
        ).all()
        for module, reviews, approvals in rows:
            approval_rate = float(approvals or 0) / reviews
            report["modules"][module] = {"reviews": reviews, "approval_rate": round(approval_rate, 4)}
            if reviews >= 20 and approval_rate < 0.75:
                report["triggers"].append({"module": module, "reason": "staff_approval_below_75_percent"})
        observations = db.scalar(select(func.count(EngagementObservation.id))) or 0
        report["engagement_observations"] = observations
        risks = list(db.scalars(select(RiskAssessment.risk_probability).order_by(RiskAssessment.created_at.desc()).limit(200)))
        if len(risks) >= 40:
            midpoint = len(risks) // 2
            current_mean = sum(risks[:midpoint]) / midpoint
            reference_mean = sum(risks[midpoint:]) / (len(risks) - midpoint)
            shift = abs(current_mean - reference_mean)
            report["dropout_prediction_shift"] = round(shift, 4)
            if shift > 0.15:
                report["triggers"].append({"module": "dropout-predictor", "reason": "prediction_mean_shift_above_0.15"})
    if report["triggers"]:
        report["status"] = "review_required"
    print(json.dumps(report, indent=2))
    return 2 if report["triggers"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
