from pathlib import Path

from ai_services.baseline import summarize
from ai_services.contracts import SummaryRequest
from app.document_ingestion import _extract_pptx


LECTURES = Path(r"C:\Users\yousu\Downloads\MSA\CV\Lectures-20260926")


def test_combined_prompt_routes_to_both_summary_and_quiz():
    from app.models import Role
    from app.routers.assistant import route_tools

    assert route_tools("Summarize this attached lecture and make 5 MCQs based on it", Role.TEACHER) == [
        "slide-summarizer", "quiz-generator",
    ]


def test_student_mcq_request_routes_to_private_practice_quiz():
    from app.models import Role
    from app.routers.assistant import route_tools

    assert route_tools("Generate 10 MCQs based on the lectures attached", Role.STUDENT) == ["quiz-generator"]


def test_slash_command_overrides_auto_routing_and_strips_prefix():
    from app.models import Role
    from app.routers.assistant import parse_tool_command, route_tools

    assert route_tools("/summary Make 10 MCQs from this lecture", Role.STUDENT) == ["slide-summarizer"]
    assert route_tools("/quiz Summarize this lecture", Role.TEACHER) == ["quiz-generator"]
    assert route_tools("/tutoring-chatbot Explain camera intrinsics", Role.STUDENT) == ["tutoring-chatbot"]
    assert parse_tool_command("/quiz-generator Make 10 MCQs") == ("quiz-generator", "Make 10 MCQs")
    assert route_tools("I saw a / in the slide", Role.STUDENT) == ["tutoring-chatbot"]


def test_unknown_slash_command_is_not_sent_to_tutor():
    import pytest
    from fastapi import HTTPException

    from app.models import Role
    from app.routers.assistant import route_tools

    with pytest.raises(HTTPException) as error:
        route_tools("/grader Score this answer", Role.TEACHER)
    assert error.value.status_code == 422
    assert "dedicated" in error.value.detail.lower()


def test_strict_quiz_rejects_text_only_baseline(monkeypatch):
    import asyncio

    import pytest
    from fastapi import HTTPException

    import app.model_gateway as gateway

    monkeypatch.setattr(gateway, "_mock_result", lambda _slug, _payload: {
        "model_version": "baseline-0.1.0", "questions": [], "grounded": True,
    })

    with pytest.raises(HTTPException) as error:
        asyncio.run(gateway.run_tool("quiz-generator", {
            "topic": "camera models", "question_count": 10, "question_types": ["mcq"],
            "documents": [{"name": "lecture.txt", "text": "Intrinsic parameters describe the camera internals. Extrinsic parameters describe the camera pose."}],
        }, require_model_output=True))
    assert error.value.status_code == 503
    assert "model" in error.value.detail.lower()
    assert "running ollama does not select" in error.value.detail.lower()


def test_strict_quiz_rejects_image_heavy_slides_without_vision():
    import asyncio

    import pytest
    from fastapi import HTTPException

    from app.model_gateway import run_tool

    with pytest.raises(HTTPException) as error:
        asyncio.run(run_tool("quiz-generator", {
            "topic": "camera models", "question_count": 10, "question_types": ["mcq"],
            "documents": [{"name": "camera.pptx", "text": "Intrinsic parameters describe the camera internals.",
                           "image_count": 20, "visual_status": "unavailable"}],
        }, require_model_output=True))
    assert error.value.status_code == 422
    assert "ai model settings" in error.value.detail.lower()
    assert "no quiz was generated from incomplete slide evidence" in error.value.detail.lower()


def test_strict_quiz_accepts_explicitly_marked_partial_grounded_result():
    from app.model_gateway import _require_reliable_quiz

    _require_reliable_quiz(
        {"question_count": 10, "documents": [{"name": "lecture.txt", "text": "Grounded lecture notes."}]},
        {"model_version": "ollama:qwen3.5:9b", "questions": [{"id": "q1"}], "grounded": True, "partial": True},
    )


def test_strict_quiz_reports_specific_visual_failure():
    from fastapi import HTTPException
    import pytest

    from app.model_gateway import _require_reliable_quiz

    with pytest.raises(HTTPException) as error:
        _require_reliable_quiz({"documents": [{"name": "camera.pptx", "text": "Camera lecture",
                                            "image_count": 20, "visual_status": "unavailable",
                                            "visual_detail": "Local vision model is not installed in Ollama."}]})
    assert "Local vision model is not installed in Ollama." in error.value.detail
    assert "Start Ollama" not in error.value.detail


def test_plural_mcqs_request_preserves_count_and_type():
    from app.routers.assistant import _tool_input

    payload = _tool_input("Summarize this lecture and make 5 MCQs based on it", "quiz-generator", "balanced", "", [])
    assert payload["question_count"] == 5
    assert payload["question_types"] == ["mcq"]
    assert "summarize" not in payload["topic"].lower()


def test_camera_lecture_summary_avoids_unresolved_slide_references():
    path = LECTURES / "CV Lecture 09_cameras2_slides-2.pptx"
    if not path.exists():
        import pytest
        pytest.skip("User-provided camera lecture unavailable")
    text, _, _ = _extract_pptx(path)
    result = summarize(SummaryRequest(topic="camera matrix", documents=[{"name": path.name, "text": text}]))
    statement = " ".join([result.summary, *result.key_points]).lower()
    assert "intrinsic" in statement and "extrinsic" in statement
    assert "previous camera matrix" not in statement
    assert "following is the standard" not in statement
    assert all("previous camera matrix" not in card.front.lower() for card in result.study_cards)


def test_camera_lecture_baseline_mcqs_are_clear_cloze_questions():
    from ai_services.baseline import generate_quiz
    from ai_services.contracts import QuizRequest

    path = LECTURES / "CV Lecture 09_cameras2_slides-2.pptx"
    if not path.exists():
        import pytest
        pytest.skip("User-provided camera lecture unavailable")
    text, _, _ = _extract_pptx(path)
    result = generate_quiz(QuizRequest(topic="camera matrix", documents=[{"name": path.name, "text": text}], question_count=5, question_types=["mcq"]))
    assert len(result.questions) == 5
    assert all(item.type == "mcq" and item.answer in item.options for item in result.questions)
    assert all("_____" in item.prompt and "which statement addresses" not in item.prompt.lower() for item in result.questions)


def test_baseline_summary_uses_substantive_lecture_content():
    path = LECTURES / "CV Lecture 01.pptx"
    if not path.exists():
        import pytest
        pytest.skip("User-provided lecture fixture unavailable")
    text, _, _ = _extract_pptx(path)
    result = summarize(SummaryRequest(topic="computer vision", documents=[{"name": path.name, "text": text}]))
    assert "human-level perception" in result.summary.lower()
    assert "Manal Mustafa" not in result.summary
    assert "Computer Organization and Architecture" not in result.summary
    assert "typical perception pipeline" not in result.summary
    assert all("�" not in point for point in result.key_points)
    assert all("summarize" not in card.front.lower() for card in result.study_cards)


def test_baseline_rejects_slides_without_explainable_text():
    from ai_services.baseline import InsufficientCourseText

    import pytest

    with pytest.raises(InsufficientCourseText):
        summarize(SummaryRequest(topic="computer vision", documents=[{"name": "image-only.pptx", "text": "[Slide 1]\nComputer vision\nPhoto by Sample Author"}]))


def test_quiz_does_not_repeat_questions_when_lecture_is_sparse():
    from ai_services.baseline import generate_quiz
    from ai_services.contracts import QuizRequest

    path = LECTURES / "CV Lecture 01.pptx"
    if not path.exists():
        import pytest
        pytest.skip("User-provided lecture fixture unavailable")
    text, _, _ = _extract_pptx(path)
    quiz = generate_quiz(QuizRequest(topic="computer vision", question_count=10, question_types=["mcq"], documents=[{"name": path.name, "text": text}]))
    assert 0 < len(quiz.questions) < 10
    assert len({item.prompt for item in quiz.questions}) == len(quiz.questions)
    assert all("unrelated to the lecture" not in " ".join(item.options) for item in quiz.questions)


def test_summary_model_rejects_fluid_but_ungrounded_output(monkeypatch):
    from ai_services import model_tasks

    class FakeBackend:
        enabled = True
        model_version = "fake-llm"

        @staticmethod
        def generate_json(**_kwargs):
            return {
                "summary": "Bananas are secretly operating the entire classroom.",
                "key_points": ["Bananas are secretly operating the entire classroom."],
                "study_cards": [{"front": "What?", "back": "Bananas run the classroom.", "source_ref": "lecture.pdf"}],
                "sources": ["lecture.pdf"], "grounded": True,
            }

    monkeypatch.setattr(model_tasks, "get_backend", lambda: FakeBackend())
    request = SummaryRequest(topic="neural networks", documents=[{
        "name": "lecture.pdf", "text": "Neural networks learn from data. Backpropagation computes gradients through layers. Gradient descent updates weights."
    }], max_study_cards=1)
    result = model_tasks.summarize(request)
    assert result.model_version == "baseline-0.1.0"
    assert "Bananas" not in result.summary
