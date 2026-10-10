"""One-process local server so all Phase 1 routes share one GPU model."""

from fastapi import FastAPI

from .automated_grader import app as grader_app
from .gpu_backend import get_backend
from .quiz_generator import app as quiz_app
from .slide_summarizer import app as summary_app
from .tutoring_chatbot import app as tutor_app


app = FastAPI(title="IALP Shared GPU Server", version="1.0.0-rc1")
app.mount("/quiz", quiz_app)
app.mount("/grader", grader_app)
app.mount("/summary", summary_app)
app.mount("/tutor", tutor_app)


@app.get("/health")
def health():
    return {"status": "healthy", **get_backend().runtime_status()}


@app.post("/load")
def load_model():
    """Explicit warm-up endpoint; loading is otherwise lazy on first prediction."""
    return get_backend().runtime_status(load=True)
