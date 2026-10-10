"""Automated grader service entrypoint."""

import time

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

from .contracts import GradingRequest, GradingResponse, HealthResponse
from .gpu_backend import get_backend
from .metrics import ServiceMetrics
from .model_tasks import grade


app = FastAPI(title="IALP Automated Grader", version="0.1.0")
metrics = ServiceMetrics("automated-grader")


@app.get("/health", response_model=HealthResponse)
def health():
    return HealthResponse(module="automated-grader", model_version=get_backend().model_version)


@app.get("/runtime")
def runtime():
    return get_backend().runtime_status()


@app.post("/predict", response_model=GradingResponse)
def predict(payload: GradingRequest):
    started = time.perf_counter()
    try:
        return grade(payload)
    finally:
        metrics.record(time.perf_counter() - started)


@app.get("/metrics", response_class=PlainTextResponse)
def service_metrics():
    return metrics.render()
