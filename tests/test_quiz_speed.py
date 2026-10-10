import pytest

from ai_services import model_tasks
from ai_services.contracts import QuizRequest


FACT = "The camera matrix maps world coordinates into image coordinates."


def test_compact_quiz_resolves_server_evidence_without_model_copying_it(monkeypatch):
    class Backend:
        enabled = supports_schema = strict_errors = True
        model_version = "compact-test"

        def generate_json(self, *, response_schema, user_prompt, **_):
            fields = response_schema["$defs"]["QuizQuestion"]["properties"]
            assert "evidence_id" in fields
            assert "source_refs" not in fields and "evidence_excerpt" not in fields
            evidence_id = fields["evidence_id"]["enum"][0]
            return {"title": "Camera", "questions": [{"id": "q1", "type": "mcq", "bloom": "remember",
                "prompt": "What does the camera matrix map?", "options": [FACT, "Colour", "Temperature", "Time"],
                "answer": FACT, "rationale": FACT, "evidence_id": evidence_id}]}

    monkeypatch.setattr(model_tasks, "get_backend", lambda: Backend())
    result = model_tasks.generate_quiz(QuizRequest(topic="camera", documents=[{"name": "camera.pdf", "text": FACT}],
        question_count=1, question_types=["mcq"], bloom_levels=["remember"]))
    assert result.questions[0].evidence_excerpt == FACT
    assert result.questions[0].source_refs == ["camera.pdf"]
    assert result.questions[0].source_sections == ["Passage 1"]


def test_quiz_rejects_evidence_id_assigned_to_other_slot(monkeypatch):
    class Backend:
        enabled = supports_schema = True
        model_version = "wrong-id"
        def generate_json(self, **_):
            return {"title": "Camera", "questions": [{"id": "q1", "type": "mcq", "bloom": "remember",
                "prompt": "What does the camera matrix map?", "options": [FACT, "Colour", "Temperature", "Time"],
                "answer": FACT, "rationale": FACT, "evidence_id": "e_q999_0"}]}
    monkeypatch.setattr(model_tasks, "get_backend", lambda: Backend())
    result = model_tasks.generate_quiz(QuizRequest(topic="camera", documents=[{"name": "camera.pdf", "text": FACT}],
        question_count=1, question_types=["mcq"], bloom_levels=["remember"]))
    assert result.model_version != "wrong-id"


def test_batch_size_can_be_measured_without_changing_default(monkeypatch):
    monkeypatch.setenv("IALP_QUIZ_BATCH_SIZE", "3")
    class Backend:
        enabled = supports_schema = True
        model_version = "batch-test"
        def generate_json(self, *, response_schema, **_):
            assert response_schema["properties"]["questions"]["maxItems"] == 3
            return {"title": "Test", "questions": [], "sources": [], "grounded": False}
    monkeypatch.setattr(model_tasks, "get_backend", lambda: Backend())
    from ai_services.baseline import InsufficientCourseText
    with pytest.raises(InsufficientCourseText):
        model_tasks.generate_quiz(QuizRequest(topic="camera", question_count=3, question_types=["mcq"]))


def test_schema_backend_defaults_to_measured_three_item_batches(monkeypatch):
    monkeypatch.delenv("IALP_QUIZ_BATCH_SIZE", raising=False)
    class Backend:
        enabled = supports_schema = True
        model_version = "default-test"
        def generate_json(self, *, response_schema, **_):
            assert response_schema["properties"]["questions"]["maxItems"] == 3
            return {"title": "Test", "questions": [], "sources": [], "grounded": False}
    monkeypatch.setattr(model_tasks, "get_backend", lambda: Backend())
    from ai_services.baseline import InsufficientCourseText
    with pytest.raises(InsufficientCourseText):
        model_tasks.generate_quiz(QuizRequest(topic="camera", question_count=3, question_types=["mcq"]))
