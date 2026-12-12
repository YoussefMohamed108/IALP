from __future__ import annotations

import re
import asyncio
import time
from dataclasses import dataclass
import os
from typing import Callable

import httpx
from fastapi import HTTPException

from ai_services.adaptive_difficulty import adapt
from ai_services.baseline import generate_quiz, grade, summarize
from ai_services.contracts import (
    DifficultyRequest,
    DifficultyResponse,
    EngagementRequest,
    EngagementResponse,
    GradingRequest,
    GradingResponse,
    DropoutResponse,
    OriginalityResponse,
    PathRequest,
    PathResponse,
    QuizRequest,
    QuizResponse,
    SummaryRequest,
    SummaryResponse,
    TutorRequest,
    TutorResponse,
)
from ai_services.path_recommender import recommend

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


# Each tool belongs to the roles that use it in practice: administrators manage
# the site and do not get learning tools; advising is a separate capability.
TOOLS = (
    ToolDefinition("quiz-generator", "Quiz generator", "Create private practice MCQs and teacher-reviewed assessments from course material.", "QZ", (Role.TEACHER, Role.STUDENT), "QUIZ_SERVICE_URL"),
    ToolDefinition("automated-grader", "Automated grader", "Pre-score English submissions with rubric-level explanations.", "AG", (Role.TEACHER,), "GRADING_SERVICE_URL"),
    ToolDefinition("dropout-predictor", "Dropout predictor", "Identify at-risk students with explainable risk factors.", "DP", (Role.ADVISOR,), "DROPOUT_SERVICE_URL"),
    ToolDefinition("path-recommender", "Learning path", "Recommend the next topic using the live student model.", "LP", (Role.STUDENT,), "PATH_SERVICE_URL"),
    ToolDefinition("plagiarism-detector", "Originality check", "Detect copied, paraphrased, and AI-like content for review.", "OC", (Role.TEACHER,), "PLAGIARISM_SERVICE_URL"),
    ToolDefinition("tutoring-chatbot", "Socratic tutor", "Answer questions using retrieved course material and calibrated hints.", "ST", (Role.TEACHER, Role.STUDENT), "CHATBOT_SERVICE_URL"),
    ToolDefinition("adaptive-difficulty", "Adaptive difficulty", "Estimate ability and choose an appropriate next question.", "AD", (Role.STUDENT,), "DIFFICULTY_SERVICE_URL"),
    ToolDefinition("engagement-detector", "Engagement check", "Analyze your opt-in engagement signals with explicit consent.", "ED", (Role.STUDENT,), "ENGAGEMENT_SERVICE_URL"),
    ToolDefinition("slide-summarizer", "Slide summarizer", "Turn course slides into summaries, key points, and study cards.", "SS", (Role.TEACHER, Role.STUDENT), "SUMMARY_SERVICE_URL"),
)

TOOL_MAP = {tool.slug: tool for tool in TOOLS}
PHASE1_RESPONSE_MODELS = {
    "quiz-generator": QuizResponse,
    "automated-grader": GradingResponse,
    "slide-summarizer": SummaryResponse,
}
SERVICE_RESPONSE_MODELS = {
    **PHASE1_RESPONSE_MODELS,
    "dropout-predictor": DropoutResponse,
    "plagiarism-detector": OriginalityResponse,
    "path-recommender": PathResponse,
    "tutoring-chatbot": TutorResponse,
    "adaptive-difficulty": DifficultyResponse,
    "engagement-detector": EngagementResponse,
}
PHASE1_SLUGS = frozenset(PHASE1_RESPONSE_MODELS)
_service_client: httpx.AsyncClient | None = None


def get_service_client() -> httpx.AsyncClient:
    """Reuse model-service connections instead of opening a TCP pool per run."""
    global _service_client
    if _service_client is None or _service_client.is_closed:
        total_timeout = getattr(settings, "model_timeout_seconds", 120)
        _service_client = httpx.AsyncClient(
            timeout=httpx.Timeout(total_timeout, connect=min(10.0, total_timeout)),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=30),
        )
    return _service_client


async def close_service_client() -> None:
    global _service_client
    if _service_client is not None and not _service_client.is_closed:
        await _service_client.aclose()
    _service_client = None


def normalize_quiz_topic(value: str) -> str:
    text = " ".join(str(value or "").split())
    instruction = re.match(
        r"^(?:please\s+)?(?:make|create|generate)\s+(?:me\s+)?(?:\d+\s+)?(?:(?:mcq|multiple[- ]choice|short[- ]answer|essay)\s+)?questions?\s+(?:on|about|for)\s+(.+?)[.?!]?$",
        text,
        flags=re.IGNORECASE,
    )
    return instruction.group(1).strip() if instruction else text


def validate_service_result(slug: str, result: dict) -> dict:
    model = SERVICE_RESPONSE_MODELS.get(slug)
    if model is None:
        return result
    return model.model_validate(result).model_dump(mode="json")


def _local_tutor(payload: dict) -> dict:
    request = TutorRequest.model_validate(payload)
    terms = {term.casefold() for term in re.findall(r"[A-Za-z0-9]+", request.question) if len(term) > 1}
    ranked = []
    for document in request.documents:
        for passage in re.split(r"\n\s*\n|(?<=[.!?])\s+(?=[A-Z])", document.text):
            passage_terms = {term.casefold() for term in re.findall(r"[A-Za-z0-9]+", passage) if len(term) > 1}
            score = len(terms & passage_terms) / max(len(terms | passage_terms), 1)
            if score >= 0.03:
                ranked.append((score, document.name, passage[:1500]))
    ranked.sort(key=lambda item: -item[0])
    passages = ranked[: request.max_passages]
    if not passages:
        return TutorResponse(
            answer="I cannot ground an answer in the available lecture material yet. Ask your lecturer to upload the relevant material, or attach it here.",
            hints=[], follow_up_question="Which lecture or concept should we retrieve?", citations=[], retrieved_passages=[], grounded=False,
            confidence=0, notice="No unsupported answer was generated.", model_version="lexical-socratic-fallback-1.0.0",
        ).model_dump(mode="json")
    best_score, best_source, best_text = passages[0]
    return TutorResponse(
        answer=f"Start from this course evidence: {best_text}",
        hints=["Identify the key definition in the cited passage.", "Explain how it connects to your question in your own words."],
        follow_up_question="What conclusion can you derive from that evidence?",
        citations=list(dict.fromkeys(source for _score, source, _text in passages)),
        retrieved_passages=[{"source_name": source, "excerpt": text, "relevance": min(1, score)} for score, source, text in passages],
        grounded=True, confidence=min(0.75, max(0.15, best_score)),
        notice="Local lexical course support; verify important conclusions with the lecturer.", model_version="lexical-socratic-fallback-1.0.0",
    ).model_dump(mode="json")


def _local_engagement(payload: dict) -> dict:
    request = EngagementRequest.model_validate(payload)
    if not request.consent:
        raise ValueError("Explicit engagement consent is required")
    signals = request.signals
    total = signals.active_seconds + signals.idle_seconds
    activity = signals.active_seconds / total if total else 0.5
    focus = max(0.0, 1.0 - signals.focus_changes / 12)
    latency = 0.5 if signals.response_latency_seconds is None else max(0.0, 1.0 - signals.response_latency_seconds / 120)
    accuracy = signals.recent_accuracy if signals.recent_accuracy is not None else 0.5
    index = max(0.0, min(1.0, 0.45 * activity + 0.20 * focus + 0.15 * latency + 0.20 * accuracy))
    confusion = max(0.0, min(1.0, 0.7 * (1 - accuracy) + 0.3 * (1 - latency)))
    return EngagementResponse(
        engagement_index=index, status="engaged" if index >= 0.67 else "uncertain" if index >= 0.4 else "disengaged",
        engagement_level=round(index * 3), boredom_probability=1 - index, confusion_probability=confusion,
        frustration_probability=confusion * (1 - activity), confidence=0.45,
        signals_used=["active_idle_ratio", "focus_changes"], image_retained=False,
        notice="Behavioral-only opt-in fallback; no image was processed or retained.", model_version="behavioral-engagement-1.0.0",
    ).model_dump(mode="json")


def _mock_result(slug: str, payload: dict) -> dict:
    topic = payload.get("topic") or payload.get("question") or payload.get("text", "Course material")[:80]
    if slug == "quiz-generator" and not payload.get("documents"):
        result = QuizResponse(
            title=f"Quiz: {topic}",
            questions=[],
            sources=[],
            grounded=False,
        ).model_dump(mode="json")
        result["notice"] = "The Qwen GPU model is not active and no course document was attached. Start IALP in GPU mode or attach lecture material to generate a meaningful quiz."
    elif slug == "quiz-generator":
        result = generate_quiz(QuizRequest.model_validate(payload)).model_dump(mode="json")
        result["notice"] = "These are extractive recall questions from readable lecture text. Review options and answers before using them in an assessment."
        requested = int(payload.get("question_count", 6))
        if len(result["questions"]) < requested:
            result["notice"] += f" Only {len(result['questions'])} distinct grounded questions could be made; fewer than {requested} were returned to avoid repetition. Some MCQs may become short-answer questions when distinct options are unavailable."
    elif slug == "automated-grader":
        result = grade(GradingRequest.model_validate(payload)).model_dump(mode="json")
    elif slug == "slide-summarizer" and payload.get("documents"):
        result = summarize(SummaryRequest.model_validate(payload)).model_dump(mode="json")
        result["notice"] = "These are extractive notes from readable slide text, not a full interpretation of diagrams or equations. Review the original lecture; use an active Qwen or Ollama model for a more fluent synthesis."
        if len(result["key_points"]) < int(payload.get("max_key_points", 5)):
            result["notice"] += " Only a few distinct teaching statements were found."
    elif slug == "slide-summarizer":
        from ai_services.baseline import InsufficientCourseText
        raise InsufficientCourseText("No readable course material is available. Attach a lecture or choose a course with uploaded material.")
    else:
        result = None
    results: dict[str, Callable[[], dict]] = {
        "path-recommender": lambda: recommend(PathRequest.model_validate(payload)).model_dump(mode="json"),
        "plagiarism-detector": lambda: {"available": False, "notice": "The originality service is not active. No similarity or AI-authorship conclusion was produced.", "requires_teacher_review": True},
        "tutoring-chatbot": lambda: _local_tutor(payload),
        "adaptive-difficulty": lambda: adapt(DifficultyRequest.model_validate(payload)).model_dump(mode="json"),
        "engagement-detector": lambda: _local_engagement(payload),
    }
    if result is None:
        result = results[slug]()
    documents = payload.get("documents") or []
    if documents:
        result["attachment_count"] = len(documents)
        result["context_characters"] = sum(len(document.get("text", "")) for document in documents)
        result["sources"] = [document.get("name", "attachment") for document in documents]
    return result


def _ollama_result(slug: str, payload: dict, model: str, *, backend=None) -> dict:
    from ai_services import model_tasks
    from ai_services.gpu_backend import ModelBackendError, use_backend
    from ai_services.ollama_backend import OllamaBackend
    from ai_services.contracts import RetrievedPassage

    if backend is None:
        from ai_services.llamacpp_backend import LlamaCppBackend, llamacpp_enabled
        # On the PC backend a single llama.cpp model replaces Ollama.
        backend = LlamaCppBackend(model) if llamacpp_enabled() else OllamaBackend(model)
    arabic = 'Respond in Arabic' in payload.get('learning_preference', '')
    if arabic:
        payload = dict(payload)
        payload['learning_preference'] = payload['learning_preference'].replace('Respond in Arabic', 'Respond in English')
    with use_backend(backend):
        if slug == "quiz-generator":
            result = model_tasks.generate_quiz(QuizRequest.model_validate(payload))
        elif slug == "automated-grader":
            result = model_tasks.grade(GradingRequest.model_validate(payload))
        elif slug == "slide-summarizer":
            if not payload.get("documents"):
                raise ValueError("Attach lecture material or select a course with uploaded lectures to summarize.")
            result = model_tasks.summarize(SummaryRequest.model_validate(payload))
        else:
            # Course context has already been retrieved with course authorization.
            # Reuse lightweight passage ranking; no scientific runtime is required.
            retrieved = _local_tutor(payload).get("retrieved_passages", [])
            result = model_tasks.tutor(TutorRequest.model_validate(payload), [RetrievedPassage.model_validate(item) for item in retrieved])
        if result.model_version != backend.model_version and not (slug == "tutoring-chatbot" and not result.grounded):
            raise ModelBackendError("The selected model's output did not meet the tool's requirements. Try another model or regenerate.")
        output = result.model_dump(mode="json")
        if slug == "quiz-generator" and 0 < len(result.questions) < int(payload.get("question_count", 6)):
            output["partial"] = True
            output["notice"] = f"Only {len(result.questions)} of {payload.get('question_count', 6)} requested questions passed lecture validation. Unsupported questions were omitted."
        if arabic:
            from ai_services.presentation import translate_arabic
            output = translate_arabic(output, backend)
        return output


def _require_reliable_quiz(payload: dict, result: dict | None = None) -> None:
    documents = payload.get("documents") or []
    if not documents:
        raise HTTPException(422, "Attach readable lecture material or select a course with uploaded lectures before requesting a grounded quiz.")
    missing_visuals = [document for document in documents
                       if document.get("image_count", 0) >= 10 and document.get("visual_status") in {"unavailable", "disabled", "failed"}]
    if missing_visuals:
        details = "; ".join(f"{document.get('name', 'lecture')}: {document.get('visual_detail') or 'Visual analysis did not complete.'}"
                            for document in missing_visuals)
        from .deployment_role import is_ai
        raise HTTPException(422, "Image understanding was unavailable when these image-heavy slides were read: " + details + (" Reattach the slides once the AI model on the project PC is ready." if is_ai() else " Check AI model settings and reattach the slides.") + " No quiz was generated from incomplete slide evidence.")
    if result is not None:
        if result.get("model_version") == "baseline-0.1.0" or result.get("degraded"):
            from .deployment_role import is_ai
            if is_ai():
                raise HTTPException(503, "The AI model on the project PC is not ready yet. Wait a minute for it to finish loading, then retry.")
            raise HTTPException(503, "A reliable lecture-based quiz needs an active text model. Running Ollama does not select it for your account. Open AI model settings, choose Ollama and an installed chat model, save, then retry; or start the built-in Qwen GPU service.")
        count = len(result.get("questions") or [])
        requested = int(payload.get("question_count", 6))
        if not result.get("grounded") or count == 0 or count > requested or (count != requested and not result.get("partial")):
            raise HTTPException(502, "The model could not produce the requested number of grounded questions. No incomplete quiz was saved; try again with clearer lecture material.")


async def run_tool(slug: str, payload: dict, *, llm_settings: dict | None = None, require_model_output: bool = False) -> tuple[dict, int, str]:
    from .ai_progress import publish_progress
    publish_progress("generating", tool=slug, detail="Generating and checking lecture support")
    try:
        result, latency, source = await _run_tool(slug, payload, llm_settings=llm_settings, require_model_output=require_model_output)
    except Exception:
        publish_progress("failed", tool=slug, detail="This tool could not complete; any other requested tools continue")
        raise
    publish_progress("checking", tool=slug, detail="Final checks complete; retaining only accepted tool output")
    publish_progress("completed", tool=slug, result=result, source=source, detail="Validated tool result ready; final response is being saved")
    return result, latency, source


async def _run_tool(slug: str, payload: dict, *, llm_settings: dict | None = None, require_model_output: bool = False) -> tuple[dict, int, str]:
    tool = TOOL_MAP[slug]
    payload = dict(payload)
    if slug == "quiz-generator" and payload.get("topic"):
        payload["topic"] = normalize_quiz_topic(payload["topic"])
    if slug == "quiz-generator" and require_model_output:
        _require_reliable_quiz(payload)
    service_url = os.getenv(tool.endpoint_env)
    cloud_trained = os.getenv("IALP_CLOUD_MODE") == "1" and slug in {"dropout-predictor", "plagiarism-detector", "engagement-detector"}
    if cloud_trained and (settings.model_mode != "service" or not service_url):
        raise HTTPException(503, "This trained model has not been connected to the cloud backend. No substitute prediction was produced.")
    if slug == "dropout-predictor" and (settings.model_mode != "service" or not service_url):
        raise HTTPException(503, "The dropout model is unavailable; no risk estimate was produced.")
    started = time.perf_counter()
    from .cloud_ai import gemini_configuration
    configuration = gemini_configuration()
    if slug in {"quiz-generator", "automated-grader", "slide-summarizer", "tutoring-chatbot"} and (configuration.enabled or (llm_settings or {}).get("provider") == "gemini"):
        from ai_services.gemini_backend import GeminiBackend
        from ai_services.gpu_backend import ModelBackendError
        try:
            backend = GeminiBackend(configuration.text_model, configuration.api_key())
            result = await asyncio.to_thread(_ollama_result, slug, payload, configuration.text_model, backend=backend)
        except ModelBackendError as error:
            raise HTTPException(502, str(error)) from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        result.update(llm_provider="gemini", llm_model=configuration.text_model)
        if slug == "quiz-generator" and require_model_output:
            _require_reliable_quiz(payload, result)
        return result, int((time.perf_counter() - started) * 1000), "gemini"
    if llm_settings and llm_settings.get("provider") == "ollama" and slug in {"quiz-generator", "automated-grader", "slide-summarizer", "tutoring-chatbot"}:
        from ai_services.gpu_backend import ModelBackendError

        try:
            result = await asyncio.to_thread(_ollama_result, slug, payload, llm_settings["model"])
        except ModelBackendError as error:
            raise HTTPException(502, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        result["llm_provider"] = "ollama"
        result["llm_model"] = llm_settings["model"]
        if slug == "quiz-generator" and require_model_output:
            _require_reliable_quiz(payload, result)
        return result, int((time.perf_counter() - started) * 1000), "ollama"
    if settings.model_mode == "service" and service_url:
        try:
            response = await get_service_client().post(f"{service_url.rstrip('/')}/predict", json=payload)
            response.raise_for_status()
            result = validate_service_result(slug, response.json())
            source = "service"
        except (httpx.HTTPError, ValueError):
            if cloud_trained:
                raise HTTPException(503, "The trained model service is unavailable. No substitute prediction was produced.") from None
            if slug == "dropout-predictor":
                raise HTTPException(503, "The dropout model is unavailable; no risk estimate was produced.")
            result = _mock_result(slug, payload)
            result.update({"degraded": True, "degraded_reason": "service_unavailable"})
            source = "degraded-baseline" if slug in PHASE1_SLUGS else "degraded-local"
    else:
        result = _mock_result(slug, payload)
        source = "baseline" if slug in PHASE1_SLUGS else "local"
    if slug == "quiz-generator" and require_model_output:
        _require_reliable_quiz(payload, result)
    latency = int((time.perf_counter() - started) * 1000)
    return result, latency, source


def service_health() -> list[dict[str, str]]:
    from .cloud_ai import gemini_configuration
    gemini = gemini_configuration().enabled
    return [
        {
            "module": tool.slug,
            "status": "gemini-configured" if gemini and tool.slug in {"quiz-generator", "automated-grader", "slide-summarizer", "tutoring-chatbot"} else "configured" if settings.model_mode == "service" and os.getenv(tool.endpoint_env) else "local-fallback",
        }
        for tool in TOOLS
    ]
