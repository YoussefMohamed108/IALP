from __future__ import annotations

import os
from pathlib import Path
import re
from threading import Lock
import time

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from .contracts import RetrievedPassage, TutorRequest, TutorResponse
from .gpu_backend import get_backend
from .metrics import ServiceMetrics
from .model_tasks import tutor


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = Path(os.getenv("IALP_TUTOR_EMBEDDING_MODEL", PROJECT_ROOT / "data" / "models" / "originality" / "all-MiniLM-L6-v2"))
WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)?")


def _terms(text: str) -> set[str]:
    return {match.group(0).casefold() for match in WORD_RE.finditer(text) if len(match.group(0)) > 1}


def _passages(request: TutorRequest) -> list[tuple[str, str]]:
    items = []
    for document in request.documents:
        blocks = [block.strip() for block in re.split(r"\n\s*\n|(?<=[.!?])\s+(?=[A-Z])", document.text) if len(_terms(block)) >= 5]
        items.extend((document.name, block[:1_500]) for block in blocks[:100])
    return items[:800]


class TutorRuntime:
    def __init__(self) -> None:
        self._model = None
        self._lock = Lock()

    @property
    def semantic_available(self) -> bool:
        return MODEL_PATH.is_dir()

    def _semantic_model(self):
        if not self.semantic_available:
            return None
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(str(MODEL_PATH), device=os.getenv("IALP_TUTOR_DEVICE", "cpu"))
            return self._model

    def retrieve(self, request: TutorRequest) -> list[RetrievedPassage]:
        passages = _passages(request)
        if not passages:
            return []
        query_terms = _terms(request.question)
        lexical = []
        for _source, text in passages:
            passage_terms = _terms(text)
            union = len(query_terms | passage_terms)
            lexical.append(len(query_terms & passage_terms) / union if union else 0.0)
        combined = np.asarray(lexical, dtype=np.float32)
        model = self._semantic_model()
        if model is not None:
            corpus = [request.question, *(text for _source, text in passages)]
            embeddings = np.asarray(model.encode(corpus, batch_size=64, normalize_embeddings=True, show_progress_bar=False))
            semantic = embeddings[1:] @ embeddings[0]
            combined = 0.75 * semantic + 0.25 * combined
        indexes = np.argsort(-combined)[: request.max_passages]
        return [
            RetrievedPassage(source_name=passages[int(index)][0], excerpt=passages[int(index)][1], relevance=round(float(max(0.0, min(combined[int(index)], 1.0))), 4))
            for index in indexes
            if combined[int(index)] >= 0.08
        ]


runtime = TutorRuntime()
app = FastAPI(title="IALP Socratic RAG Tutor", version="1.0.0")
metrics = ServiceMetrics("tutoring-chatbot")


@app.get("/health")
def health() -> dict:
    return {
        "status": "healthy", "module": "tutoring-chatbot", "api_version": "v1",
        "model_version": "socratic-rag-1.0.0", "semantic_retrieval": runtime.semantic_available,
        "generation_backend": get_backend().runtime_status()["backend"], "strict_grounding": True,
    }


@app.post("/predict", response_model=TutorResponse)
def predict(request: TutorRequest) -> TutorResponse:
    started = time.perf_counter()
    try:
        return tutor(request, runtime.retrieve(request))
    except (ValueError, RuntimeError) as error:
        raise HTTPException(status_code=422, detail="The course question could not be evaluated") from error
    finally:
        metrics.record(time.perf_counter() - started)


@app.get("/metrics", response_class=PlainTextResponse)
def service_metrics() -> str:
    return metrics.render()
