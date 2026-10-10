"""Quiz generator service entrypoint."""

import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from .contracts import HealthResponse, QuizRequest, QuizResponse
from .gpu_backend import get_backend
from .metrics import ServiceMetrics
from .model_tasks import generate_quiz
from .baseline import InsufficientCourseText


app = FastAPI(title="IALP Quiz Generator", version="0.1.0")
metrics = ServiceMetrics("quiz-generator")


@app.get("/health", response_model=HealthResponse)
def health():
    return HealthResponse(module="quiz-generator", model_version=get_backend().model_version)


@app.get("/runtime")
def runtime():
    return get_backend().runtime_status()


@app.post("/predict", response_model=QuizResponse)
def predict(payload: QuizRequest):
    started = time.perf_counter()
    try:
        try:
            return generate_quiz(payload)
        except InsufficientCourseText as error:
            raise HTTPException(422, str(error)) from error
    finally:
        metrics.record(time.perf_counter() - started)


@app.get("/metrics", response_class=PlainTextResponse)
def service_metrics():
    return metrics.render()
