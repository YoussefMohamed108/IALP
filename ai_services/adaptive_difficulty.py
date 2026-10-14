from __future__ import annotations

import math
import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from .contracts import DifficultyRequest, DifficultyResponse, HealthResponse
from .metrics import ServiceMetrics


MODEL_VERSION = "rasch-map-1.0.0"


def _sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exponential = math.exp(value)
    return exponential / (1.0 + exponential)


def estimate_ability(request: DifficultyRequest) -> tuple[float, float]:
    theta = request.prior_ability
    prior_precision = 1.0 / request.prior_variance
    information = prior_precision
    for _ in range(30):
        gradient = -(theta - request.prior_ability) * prior_precision
        information = prior_precision
        for response in request.responses:
            probability = _sigmoid(theta - response.difficulty)
            gradient += float(response.correct) - probability
            information += probability * (1.0 - probability)
        step = gradient / max(information, 1e-8)
        theta = max(-4.0, min(4.0, theta + step))
        if abs(step) < 1e-5:
            break
    # Evaluate uncertainty at the final bounded estimate, not the preceding
    # Newton iteration (especially important if the ability hits its boundary).
    information = prior_precision + sum(
        (probability := _sigmoid(theta - response.difficulty)) * (1 - probability)
        for response in request.responses
    )
    return theta, math.sqrt(1.0 / max(information, 1e-8))


def adapt(request: DifficultyRequest) -> DifficultyResponse:
    ability, standard_error = estimate_ability(request)
    target_logit = math.log(request.target_success_probability / (1.0 - request.target_success_probability))
    target_difficulty = ability - target_logit
    answered = {response.item_id for response in request.responses}
    remaining = [item for item in request.candidates if item.item_id not in answered]
    next_item = min(remaining, key=lambda item: (abs(item.difficulty - target_difficulty), item.item_id)) if remaining else None
    expected = _sigmoid(ability - next_item.difficulty) if next_item else None
    minimum_questions = max(0, math.floor((1 / .3 ** 2 - 1 / request.prior_variance) / .25) + 1)
    notice = "Difficulty is selected with a one-parameter Rasch model. Learners may still access any published material or assessment."
    if minimum_questions > 10:
        notice += (f" With this prior, even perfectly targeted Rasch items require at least {minimum_questions} questions "
                   "to reach standard error below 0.3; ten questions cannot establish that precision. Actual convergence may take longer.")
    return DifficultyResponse(
        concept=request.concept,
        ability_estimate=round(ability, 6),
        standard_error=round(standard_error, 6),
        mastery_probability=round(_sigmoid(ability), 6),
        next_item=next_item,
        expected_success_probability=round(expected, 6) if expected is not None else None,
        converged=standard_error < 0.3 and len(request.responses) >= 10,
        response_count=len(request.responses),
        notice=notice,
        model_version=MODEL_VERSION,
    )


app = FastAPI(title="IALP Adaptive Difficulty Engine", version="1.0.0")
metrics = ServiceMetrics("adaptive-difficulty")


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(module="adaptive-difficulty", model_version=MODEL_VERSION)


@app.post("/predict", response_model=DifficultyResponse)
def predict(request: DifficultyRequest) -> DifficultyResponse:
    started = time.perf_counter()
    try:
        return adapt(request)
    except (ValueError, ArithmeticError) as error:
        raise HTTPException(status_code=422, detail="The ability estimate could not be calculated") from error
    finally:
        metrics.record(time.perf_counter() - started)


@app.get("/metrics", response_class=PlainTextResponse)
def service_metrics() -> str:
    return metrics.render()
