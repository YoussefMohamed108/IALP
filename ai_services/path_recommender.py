from __future__ import annotations

import math
import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from .contracts import HealthResponse, PathRequest, PathResponse, PathStep
from .metrics import ServiceMetrics


MODEL_VERSION = "collaborative-path-1.0.0"


def _similarity(left: dict[str, float], right: dict[str, float]) -> float:
    shared = sorted(set(left) & set(right))
    if len(shared) < 2:
        return 0.0
    dot = sum(left[key] * right[key] for key in shared)
    left_norm = math.sqrt(sum(left[key] ** 2 for key in shared))
    right_norm = math.sqrt(sum(right[key] ** 2 for key in shared))
    return dot / (left_norm * right_norm) if left_norm and right_norm else 0.0


def recommend(request: PathRequest) -> PathResponse:
    if not request.concepts:
        return PathResponse(
            recommendations=[], strategy=request.strategy, rationale_source="gap_fallback",
            cohort_size=len(request.peer_knowledge_states),
            experiment_variant="control" if request.strategy == "gap_first" else "adaptive",
            notice="No learner concept evidence is available yet. Add course material and complete learning activities before recommending a path.",
            model_version=MODEL_VERSION,
        )
    student = {item.concept: item.mastery for item in request.concepts}

    attempts = {item.concept: item.attempts for item in request.concepts}
    similarities = [_similarity(student, peer) for peer in request.peer_knowledge_states]
    candidates: list[tuple[float, str, float, float, bool, int, str, str]] = []
    for concept, mastery in student.items():
        weighted = [
            (similarity, peer[concept])
            for similarity, peer in zip(similarities, request.peer_knowledge_states)
            if similarity > 0 and concept in peer
        ]
        if weighted:
            peer_success = sum(weight * score for weight, score in weighted) / sum(weight for weight, _score in weighted)
            rationale_source = "collaborative_filter"
            peer_reason = f"Similar learners' observed mastery averages {peer_success:.0%}. "
        else:
            available = [peer[concept] for peer in request.peer_knowledge_states if concept in peer]
            peer_success = sum(available) / len(available) if available else 0.5
            rationale_source = "gap_fallback"
            peer_reason = (f"Available peers' observed mastery averages {peer_success:.0%}; comparable-peer evidence is limited. "
                           if available else "No peer evidence is available; ranking uses your concept gap and a neutral prior. ")
        prerequisite_names = request.prerequisites.get(concept, [])
        prerequisites_ready = all(student.get(name, 0.0) >= 0.55 for name in prerequisite_names)
        gap = 1.0 - mastery
        practice_need = 1.0 / (1.0 + attempts.get(concept, 0))
        if request.strategy == "gap_first":
            priority = 0.85 * gap + 0.10 * peer_success + 0.05 * practice_need
        elif request.strategy == "peer_success":
            priority = 0.45 * gap + 0.45 * peer_success + 0.10 * practice_need
        else:
            priority = 0.60 * gap + 0.25 * peer_success + 0.15 * practice_need
        if not prerequisites_ready:
            priority *= 0.55
        priority = max(0.0, min(priority, 1.0))
        estimated_minutes = min(90, 15 + round(45 * gap) + 5 * len(prerequisite_names))
        reason = (
            f"Mastery is {mastery:.0%}. " + peer_reason
            + ("Prerequisites appear ready." if prerequisites_ready else "Review the listed prerequisites first.")
        )
        candidates.append((priority, concept, mastery, peer_success, prerequisites_ready, estimated_minutes, reason, rationale_source))

    candidates.sort(key=lambda item: (-item[0], item[2], item[1].casefold()))
    selected = candidates[: request.max_recommendations]
    rationale_source = "collaborative_filter" if any(item[7] == "collaborative_filter" for item in selected) else "gap_fallback"
    return PathResponse(
        recommendations=[
            PathStep(
                rank=index,
                concept=concept,
                current_mastery=round(mastery, 4),
                priority_score=round(priority, 4),
                peer_success=round(peer_success, 4),
                prerequisites_ready=ready,
                estimated_minutes=minutes,
                rationale=reason,
            )
            for index, (priority, concept, mastery, peer_success, ready, minutes, reason, _source) in enumerate(selected, start=1)
        ],
        strategy=request.strategy,
        rationale_source=rationale_source,
        cohort_size=len(request.peer_knowledge_states),
        experiment_variant="control" if request.strategy == "gap_first" else "adaptive",
        notice="Recommendations support learner choice and are recalculated from course-scoped mastery evidence; they do not restrict access to material.",
        model_version=MODEL_VERSION,
    )


app = FastAPI(title="IALP Learning Path Recommender", version="1.0.0")
metrics = ServiceMetrics("path-recommender")


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(module="path-recommender", model_version=MODEL_VERSION)


@app.post("/predict", response_model=PathResponse)
def predict(request: PathRequest) -> PathResponse:
    started = time.perf_counter()
    try:
        return recommend(request)
    except (ValueError, ArithmeticError) as error:
        raise HTTPException(status_code=422, detail="The learning path could not be calculated") from error
    finally:
        metrics.record(time.perf_counter() - started)


@app.get("/metrics", response_class=PlainTextResponse)
def service_metrics() -> str:
    return metrics.render()
