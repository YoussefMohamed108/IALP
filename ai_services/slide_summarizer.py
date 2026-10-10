"""Slide summarizer service entrypoint."""

import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from .contracts import HealthResponse, SummaryRequest, SummaryResponse
from .gpu_backend import get_backend
from .metrics import ServiceMetrics
from .model_tasks import summarize
from .baseline import InsufficientCourseText


app = FastAPI(title="IALP Slide Summarizer", version="0.1.0")
metrics = ServiceMetrics("slide-summarizer")


@app.get("/health", response_model=HealthResponse)
def health():
    return HealthResponse(module="slide-summarizer", model_version=get_backend().model_version)


@app.get("/runtime")
def runtime():
    return get_backend().runtime_status()


@app.post("/predict", response_model=SummaryResponse)
def predict(payload: SummaryRequest):
    started = time.perf_counter()
    try:
        try:
            return summarize(payload)
        except InsufficientCourseText as error:
            raise HTTPException(422, str(error)) from error
    finally:
        metrics.record(time.perf_counter() - started)


@app.get("/metrics", response_class=PlainTextResponse)
def service_metrics():
    return metrics.render()
