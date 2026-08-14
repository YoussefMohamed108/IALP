from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

import httpx

from .config import settings
from .models import Role


@dataclass(frozen=True)
class ToolDefinition:
    slug: str
    name: str
    description: str
    icon: str
    roles: tuple[Role, ...]
    endpoint_env: str


TOOLS = (
    ToolDefinition("quiz-generator", "Quiz generator", "Create Bloom-aligned MCQ, short-answer, and essay questions.", "QZ", (Role.ADMIN, Role.TEACHER), "QUIZ_SERVICE_URL"),
    ToolDefinition("automated-grader", "Automated grader", "Pre-score English submissions with rubric-level explanations.", "AG", (Role.ADMIN, Role.TEACHER), "GRADING_SERVICE_URL"),
    ToolDefinition("dropout-predictor", "Dropout predictor", "Identify at-risk students with explainable risk factors.", "DP", (Role.ADVISOR,), "DROPOUT_SERVICE_URL"),
    ToolDefinition("path-recommender", "Learning path", "Recommend the next topic using the live student model.", "LP", (Role.ADMIN, Role.TEACHER, Role.STUDENT), "PATH_SERVICE_URL"),
    ToolDefinition("plagiarism-detector", "Originality check", "Detect copied, paraphrased, and AI-like content for review.", "OC", (Role.ADMIN, Role.TEACHER), "PLAGIARISM_SERVICE_URL"),
    ToolDefinition("tutoring-chatbot", "Socratic tutor", "Answer questions using retrieved course material and calibrated hints.", "ST", (Role.ADMIN, Role.TEACHER, Role.STUDENT), "CHATBOT_SERVICE_URL"),
    ToolDefinition("adaptive-difficulty", "Adaptive difficulty", "Estimate ability and choose an appropriate next question.", "AD", (Role.ADMIN, Role.TEACHER, Role.STUDENT), "DIFFICULTY_SERVICE_URL"),
    ToolDefinition("engagement-detector", "Engagement check", "Analyze opt-in engagement signals with explicit consent.", "ED", (Role.ADMIN, Role.TEACHER, Role.STUDENT), "ENGAGEMENT_SERVICE_URL"),
    ToolDefinition("slide-summarizer", "Slide summarizer", "Turn course slides into summaries, key points, and study cards.", "SS", (Role.ADMIN, Role.TEACHER, Role.STUDENT), "SUMMARY_SERVICE_URL"),
)

TOOL_MAP = {tool.slug: tool for tool in TOOLS}


def _mock_result(slug: str, payload: dict) -> dict:
    topic = payload.get("topic") or payload.get("question") or payload.get("text", "Course material")[:80]
    results: dict[str, Callable[[], dict]] = {
        "quiz-generator": lambda: {"title": f"Quiz: {topic}", "questions": [{"type": "mcq", "bloom": "understand", "prompt": f"Which statement best explains {topic}?", "options": ["Core concept", "Unrelated detail", "Common misconception", "None"], "answer": 0}]},
        "automated-grader": lambda: {"score": 82, "confidence": 0.86, "feedback": "Clear core reasoning. Add one evidence-backed example.", "requires_teacher_review": True},
        "dropout-predictor": lambda: {"risk": 0.28, "level": "low", "factors": ["Recent activity is stable", "Assessment completion is above cohort median"]},
        "path-recommender": lambda: {"next_topic": topic or "Foundations", "reason": "This topic closes the largest current knowledge gap.", "estimated_minutes": 25},
        "plagiarism-detector": lambda: {"similarity": 0.11, "ai_likelihood": 0.18, "verdict": "No strong concern; teacher review remains final."},
        "tutoring-chatbot": lambda: {"answer": f"Let us reason about {topic}. What definition from the lecture would you start with?", "citations": ["Course material (demo retrieval)"], "mode": "socratic"},
        "adaptive-difficulty": lambda: {"ability_estimate": 0.42, "recommended_difficulty": "intermediate", "next_action": "Apply the concept in a new scenario."},
        "engagement-detector": lambda: {"engagement_index": 0.76, "status": "engaged", "privacy": "Opt-in signals only; no media is retained."},
        "slide-summarizer": lambda: {"summary": f"A concise overview of {topic}.", "key_points": ["Main definition", "Key relationship", "Practical application"], "study_cards": 3},
    }
    result = results[slug]()
    documents = payload.get("documents") or []
    if documents:
        result["attachment_count"] = len(documents)
        result["context_characters"] = sum(len(document.get("text", "")) for document in documents)
        result["sources"] = [document.get("name", "attachment") for document in documents]
    return result


async def run_tool(slug: str, payload: dict) -> tuple[dict, int, str]:
    import os

    tool = TOOL_MAP[slug]
    service_url = os.getenv(tool.endpoint_env)
    started = time.perf_counter()
    if settings.model_mode == "service" and service_url:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(f"{service_url.rstrip('/')}/predict", json=payload)
                response.raise_for_status()
                result = response.json()
            source = "service"
        except (httpx.HTTPError, ValueError):
            result = _mock_result(slug, payload)
            result.update({"degraded": True, "degraded_reason": "service_unavailable"})
            source = "degraded-mock"
    else:
        result = _mock_result(slug, payload)
        source = "mock"
    latency = int((time.perf_counter() - started) * 1000)
    return result, latency, source


def service_health() -> list[dict[str, str]]:
    import os

    return [
        {
            "module": tool.slug,
            "status": "configured" if settings.model_mode == "service" and os.getenv(tool.endpoint_env) else "mock",
        }
        for tool in TOOLS
    ]
