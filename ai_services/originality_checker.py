from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import os
from pathlib import Path
from threading import Lock
import time

import joblib
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from sentence_transformers import SentenceTransformer

from .contracts import OriginalityRequest, OriginalityResponse
from .originality_engine import find_matches
from .metrics import ServiceMetrics


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = Path(os.getenv("IALP_ORIGINALITY_MODEL_DIR", PROJECT_ROOT / "data" / "models" / "originality"))
ARTIFACT_PATH = MODEL_DIR / "ai_text_detector.joblib"
METADATA_PATH = MODEL_DIR / "ai_text_metadata.json"


class OriginalityRuntime:
    def __init__(self) -> None:
        if not ARTIFACT_PATH.is_file() or not METADATA_PATH.is_file():
            raise RuntimeError(f"Originality model artifact is missing from {MODEL_DIR}")
        artifact = joblib.load(ARTIFACT_PATH)
        self.features = artifact["features"]
        self.classifier = artifact["classifier"]
        self.metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
        semantic_path = MODEL_DIR / "all-MiniLM-L6-v2"
        self.semantic_device = os.getenv("IALP_ORIGINALITY_DEVICE", "cpu")
        self.semantic_model = SentenceTransformer(str(semantic_path), device=self.semantic_device) if semantic_path.is_dir() else None
        self._embedding_cache: OrderedDict[str, np.ndarray] = OrderedDict()
        self._embedding_cache_limit = max(1, int(os.getenv("IALP_ORIGINALITY_EMBEDDING_CACHE", "10000")))
        self._embedding_lock = Lock()

    def semantic_embeddings(self, texts: list[str]) -> np.ndarray:
        """Cache normalized segment embeddings; course references repeat across checks."""
        if self.semantic_model is None:
            raise RuntimeError("Semantic matching is unavailable")
        keys = [hashlib.sha256(text.encode("utf-8")).hexdigest() for text in texts]
        with self._embedding_lock:
            missing_by_key = {key: text for key, text in zip(keys, texts) if key not in self._embedding_cache}
            if missing_by_key:
                missing_keys = list(missing_by_key)
                encoded = self.semantic_model.encode(
                    [missing_by_key[key] for key in missing_keys],
                    batch_size=64,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
                for key, vector in zip(missing_keys, encoded):
                    self._embedding_cache[key] = np.asarray(vector, dtype=np.float32)
                while len(self._embedding_cache) > self._embedding_cache_limit:
                    self._embedding_cache.popitem(last=False)
            for key in keys:
                self._embedding_cache.move_to_end(key)
            return np.stack([self._embedding_cache[key] for key in keys])

    def ai_likelihood(self, text: str) -> tuple[float | None, str, bool]:
        if len(text.strip()) < int(self.metadata["minimum_characters"]):
            return None, "not_assessed", True
        probability = float(self.classifier.predict_proba(self.features.transform([text]))[0, 1])
        if probability >= float(self.metadata["review_threshold"]):
            assessment = "review_recommended"
        elif probability >= float(self.metadata["inconclusive_boundary"]):
            assessment = "inconclusive"
        else:
            assessment = "low"
        return round(probability, 6), assessment, False

    def predict(self, request: OriginalityRequest) -> OriginalityResponse:
        coverage, highest, matches = find_matches(
            request.text,
            request.documents,
            semantic_encoder=self.semantic_embeddings if self.semantic_model is not None else None,
        )
        if request.include_ai_likelihood:
            likelihood, assessment, too_short = self.ai_likelihood(request.text)
        else:
            likelihood, assessment, too_short = None, "not_assessed", False
        if not request.documents:
            verdict = "insufficient_references"
        elif coverage >= 8 or highest >= 0.82:
            verdict = "review_matches"
        else:
            verdict = "no_strong_match"
        return OriginalityResponse(
            submission_name=request.submission_name,
            matched_text_percent=coverage,
            highest_source_similarity=highest,
            matches=matches,
            reference_count=len(request.documents),
            ai_likelihood=likelihood,
            ai_assessment=assessment,
            ai_text_too_short=too_short,
            verdict=verdict,
            notice="Similarity and AI-likelihood are screening signals only. Review the cited passages, permitted collaboration, quotations, and drafts before any academic-integrity decision.",
            model_version=self.metadata["model_version"] + "+pan-match-1.0.0",
        )


runtime = OriginalityRuntime()
app = FastAPI(title="IALP Originality Checker", version="1.0.0")
metrics = ServiceMetrics("plagiarism-detector")


@app.get("/health")
def health() -> dict:
    return {"status": "healthy", "module": "plagiarism-detector", "model_version": runtime.metadata["model_version"], "held_out_precision": runtime.metadata["held_out_academic_metrics"]["precision"], "semantic_matching": runtime.semantic_model is not None, "embedding_cache_entries": len(runtime._embedding_cache), "device": runtime.semantic_device}


@app.get("/metadata")
def metadata() -> dict:
    return runtime.metadata


@app.post("/predict", response_model=OriginalityResponse)
def predict(request: OriginalityRequest) -> OriginalityResponse:
    started = time.perf_counter()
    try:
        return runtime.predict(request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="The submission could not be evaluated") from error
    finally:
        metrics.record(time.perf_counter() - started)


@app.get("/metrics", response_class=PlainTextResponse)
def service_metrics():
    return metrics.render()
