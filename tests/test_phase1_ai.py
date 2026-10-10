from pathlib import Path
import importlib
import json
import re

from fastapi.testclient import TestClient


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_tutor_rejects_placeholder_gpu_output(monkeypatch):
    from ai_services.contracts import RetrievedPassage, TutorRequest
    from ai_services import model_tasks

    class PlaceholderBackend:
        enabled = True
        model_version = "test-gpu"

        @staticmethod
        def generate_json(**_kwargs):
            return {
                "answer": "text", "hints": ["text"], "follow_up_question": "text",
                "citations": ["lecture.pdf"], "retrieved_passages": [], "grounded": True,
                "confidence": 0, "notice": "test",
            }

    monkeypatch.setattr(model_tasks, "get_backend", lambda: PlaceholderBackend())
    passage = RetrievedPassage(source_name="lecture.pdf", excerpt="Backpropagation computes loss gradients for neural-network weights.", relevance=0.7)
    result = model_tasks.tutor(TutorRequest(question="How does backpropagation work?", documents=[]), [passage])
    assert result.answer != "text"
    assert result.grounded is True
    assert result.confidence == 0.7


def test_phase1_modules_have_independent_service_entrypoints():
    expected = {
        "quiz_generator": PROJECT_ROOT / "ai_services" / "quiz_generator.py",
        "automated_grader": PROJECT_ROOT / "ai_services" / "automated_grader.py",
        "slide_summarizer": PROJECT_ROOT / "ai_services" / "slide_summarizer.py",
    }

    missing = [name for name, path in expected.items() if not path.is_file()]
    assert missing == []


def test_each_phase1_module_exports_a_fastapi_application():
    for module_name in ("quiz_generator", "automated_grader", "slide_summarizer"):
        module = importlib.import_module(f"ai_services.{module_name}")
        assert hasattr(module, "app"), f"{module_name} must export app"
        assert module.app.title.startswith("IALP")


def test_phase1_services_expose_versioned_health_contracts():
    expectations = {
        "quiz_generator": "quiz-generator",
        "automated_grader": "automated-grader",
        "slide_summarizer": "slide-summarizer",
    }
    for module_name, slug in expectations.items():
        module = importlib.import_module(f"ai_services.{module_name}")
        response = TestClient(module.app).get("/health")
        assert response.status_code == 200
        assert response.json() == {
            "status": "healthy",
            "module": slug,
            "api_version": "v1",
            "model_version": "baseline-0.1.0",
        }


def test_slide_summarizer_returns_grounded_summary_points_and_cards():
    app = importlib.import_module("ai_services.slide_summarizer").app
    response = TestClient(app).post(
        "/predict",
        json={
            "topic": "Neural networks",
            "documents": [
                {
                    "name": "lecture.pdf",
                    "text": "Neural networks learn weighted representations from data. Backpropagation computes gradients. Gradient descent updates model weights.",
                    "mime_type": "application/pdf",
                }
            ],
            "max_key_points": 3,
            "max_study_cards": 2,
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert "Neural networks" in result["summary"]
    assert 1 <= len(result["key_points"]) <= 3
    assert len(result["study_cards"]) == 2
    assert result["sources"] == ["lecture.pdf"]
    assert result["grounded"] is True
    assert result["model_version"] == "baseline-0.1.0"


def test_quiz_generator_produces_valid_mixed_bloom_question_contract():
    app = importlib.import_module("ai_services.quiz_generator").app
    response = TestClient(app).post(
        "/predict",
        json={
            "topic": "Neural networks",
            "documents": [{"name": "lecture.pdf", "text": "Backpropagation computes gradients used to update neural network weights."}],
            "question_count": 3,
            "question_types": ["mcq", "short_answer", "essay"],
            "bloom_levels": ["remember", "understand", "apply"],
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    # One teaching fact must not be repackaged as three "different" questions.
    assert len(result["questions"]) == 1
    assert result["questions"][0]["type"] == "short_answer"
    assert all(item["answer"] and item["rationale"] and item["source_refs"] == ["lecture.pdf"] for item in result["questions"])
    assert result["questions"][0]["options"] == []


def test_quiz_generator_rejects_topic_only_baseline_instead_of_inventing_questions():
    app = importlib.import_module("ai_services.quiz_generator").app
    response = TestClient(app).post(
        "/predict",
        json={
            "topic": "Types of computers",
            "question_count": 2,
            "question_types": ["mcq"],
            "bloom_levels": ["remember", "understand"],
        },
    )
    assert response.status_code == 422, response.text
    assert "Attach a lecture" in response.json()["detail"]


def test_quiz_instruction_is_normalized_to_the_requested_topic():
    from app.model_gateway import normalize_quiz_topic

    assert normalize_quiz_topic("make 10 mcq questions on ai models") == "ai models"
    assert normalize_quiz_topic("Create 5 multiple-choice questions about neural networks") == "neural networks"
    assert normalize_quiz_topic("Computer architecture") == "Computer architecture"


def test_quiz_generator_normalizes_letter_answers_without_discarding_valid_gpu_output(monkeypatch):
    from ai_services import model_tasks
    from ai_services.contracts import QuizRequest

    class FakeBackend:
        enabled = True
        model_version = "test-gpu-0.1.0"

        def generate_json(self, **_kwargs):
            return {
                "title": "Computer types",
                "questions": [{
                    "id": "q1",
                    "type": "mcq",
                    "bloom": "remember",
                    "prompt": "Which computer is designed for highly intensive calculations?",
                    "options": ["Microcomputer", "Mainframe", "Supercomputer", "Embedded computer"],
                    "answer": "C",
                    "rationale": "Supercomputers are designed for highly intensive calculations.",
                    "source_refs": [],
                }],
                "sources": [],
                "grounded": False,
            }

    monkeypatch.setattr(model_tasks, "get_backend", lambda: FakeBackend())
    result = model_tasks.generate_quiz(
        QuizRequest(topic="Types of computers", question_count=1, question_types=["mcq"], bloom_levels=["remember"])
    )
    assert result.model_version == "test-gpu-0.1.0"
    assert result.questions[0].answer == "Supercomputer"


def test_grounded_quiz_normalizes_letter_before_checking_lecture_support(monkeypatch):
    from ai_services import model_tasks
    from ai_services.contracts import QuizRequest

    class LetterBackend:
        enabled = True
        model_version = "test-model"

        @staticmethod
        def generate_json(**_kwargs):
            return {"title": "Camera quiz", "questions": [{
                "id": "q1", "type": "mcq", "bloom": "remember",
                "prompt": "Where does the optical axis intersect the image plane?",
                "options": ["Focal length", "Extrinsic rotation", "Principal point", "World origin"],
                "answer": "C", "rationale": "The principal point is where the optical axis intersects the image plane.",
                "source_refs": ["camera.pdf"],
                "evidence_excerpt": "The principal point is where the optical axis intersects the image plane.",
            }], "sources": ["camera.pdf"], "grounded": True}

    monkeypatch.setattr(model_tasks, "get_backend", lambda: LetterBackend())
    result = model_tasks.generate_quiz(QuizRequest(
        topic="Camera geometry", question_count=1, question_types=["mcq"], bloom_levels=["remember"],
        documents=[{"name": "camera.pdf", "text": "The principal point is where the optical axis intersects the image plane."}],
    ))
    assert result.model_version == "test-model"
    assert result.questions[0].answer == "Principal point"


def test_ollama_quiz_schema_requires_four_mcq_options(monkeypatch):
    from ai_services import model_tasks
    from ai_services.contracts import QuizRequest

    schemas = []

    class SchemaBackend:
        enabled = True
        supports_schema = True
        model_version = "test-model"

        @staticmethod
        def generate_json(*, response_schema, **_kwargs):
            schemas.append(response_schema)
            return {"title": "Camera quiz", "questions": [{
                "id": "q1", "type": "mcq", "bloom": "remember",
                "prompt": "Where does the optical axis intersect the image plane?",
                "options": ["Focal length", "Extrinsic rotation", "Principal point", "World origin"],
                "answer": "C", "rationale": "The principal point is where the optical axis intersects the image plane.",
                "source_refs": ["camera.pdf"],
                "evidence_excerpt": "The principal point is where the optical axis intersects the image plane.",
            }], "sources": ["camera.pdf"], "grounded": True}

    monkeypatch.setattr(model_tasks, "get_backend", lambda: SchemaBackend())
    result = model_tasks.generate_quiz(QuizRequest(
        topic="Camera geometry", question_count=1, question_types=["mcq"], bloom_levels=["remember"],
        documents=[{"name": "camera.pdf", "text": "The principal point is where the optical axis intersects the image plane."}],
    ))
    assert result.model_version == "test-model"
    question_schema = schemas[0]["$defs"]["QuizQuestion"]
    assert "options" in question_schema["required"]
    assert question_schema["properties"]["options"]["minItems"] == 4
    assert question_schema["properties"]["options"]["maxItems"] == 4


def test_quiz_retries_unsupported_item_without_losing_valid_question(monkeypatch):
    from ai_services import model_tasks
    from ai_services.contracts import QuizRequest

    class RetryBackend:
        enabled = True
        model_version = "test-model"

        def __init__(self):
            self.calls = 0

        def generate_json(self, *, user_prompt, **_kwargs):
            self.calls += 1
            plan = json.loads(re.search(r"exact question plan: (\[.*?\])\.\n", user_prompt, re.S).group(1))
            questions = []
            for item in plan:
                valid = item["id"] == "q1" or self.calls > 1
                answer = "Principal point" if item["id"] == "q1" else "Focal length" if valid else "Bananas"
                rationale = "The principal point is where the optical axis intersects the image plane." if item["id"] == "q1" else "Focal length controls the scale of projection." if valid else "Bananas control the image."
                questions.append({"id": item["id"], "type": "mcq", "bloom": item["bloom"],
                                  "prompt": f"Camera question {item['id']}?",
                                  "options": [answer, "Wrong A", "Wrong B", "Wrong C"], "answer": answer,
                                  "rationale": rationale, "source_refs": ["camera.pdf"]})
            return {"title": "Camera quiz", "questions": questions, "sources": ["camera.pdf"], "grounded": True}

    backend = RetryBackend()
    monkeypatch.setattr(model_tasks, "get_backend", lambda: backend)
    result = model_tasks.generate_quiz(QuizRequest(
        topic="Camera geometry", question_count=2, question_types=["mcq"],
        documents=[{"name": "camera.pdf", "text": "The principal point is where the optical axis intersects the image plane. Focal length controls the scale of projection."}],
    ))
    assert result.model_version == "test-model"
    assert len(result.questions) == 2
    assert backend.calls == 2


def test_quiz_returns_only_supported_questions_after_retries(monkeypatch):
    from ai_services import model_tasks
    from ai_services.contracts import QuizRequest

    class OneValidBackend:
        enabled = True
        model_version = "test-model"

        @staticmethod
        def generate_json(*, user_prompt, **_kwargs):
            plan = json.loads(re.search(r"exact question plan: (\[.*?\])\.\n", user_prompt, re.S).group(1))
            return {"title": "Camera quiz", "questions": [{
                "id": item["id"], "type": "mcq", "bloom": item["bloom"],
                "prompt": f"Camera question {item['id']}?",
                "options": ["Principal point" if item["id"] == "q1" else "Bananas", "Wrong A", "Wrong B", "Wrong C"],
                "answer": "Principal point" if item["id"] == "q1" else "Bananas",
                "rationale": "The principal point is where the optical axis intersects the image plane." if item["id"] == "q1" else "Bananas control the image.",
                "source_refs": ["camera.pdf"],
            } for item in plan], "sources": ["camera.pdf"], "grounded": True}

    monkeypatch.setattr(model_tasks, "get_backend", lambda: OneValidBackend())
    result = model_tasks.generate_quiz(QuizRequest(
        topic="Camera geometry", question_count=2, question_types=["mcq"],
        documents=[{"name": "camera.pdf", "text": "The principal point is where the optical axis intersects the image plane."}],
    ))
    assert result.model_version == "test-model"
    assert len(result.questions) == 1
    assert result.questions[0].answer == "Principal point"


def test_quiz_rejects_near_duplicate_prompts_with_different_answer_format(monkeypatch):
    from ai_services import model_tasks
    from ai_services.contracts import QuizRequest

    class DuplicateBackend:
        enabled = True
        model_version = "test-model"

        @staticmethod
        def generate_json(*, user_prompt, **_kwargs):
            plan = json.loads(re.search(r"exact question plan: (\[.*?\])\.\n", user_prompt, re.S).group(1))
            return {"title": "Camera quiz", "questions": [{
                "id": item["id"], "type": "mcq", "bloom": item["bloom"],
                "prompt": "Under which condition can homographies stitch images from different viewpoints?" if item["id"] == "q1" else
                          "Under which condition can homographies stitch images from different viewpoints?!",
                "options": ["Camera rotation only", "Wrong A", "Wrong B", "Wrong C"],
                "answer": "Camera rotation only" if item["id"] == "q1" else "A",
                "rationale": "Homographies stitch images under camera rotation only.",
                "source_refs": ["camera.pdf"],
            } for item in plan], "sources": ["camera.pdf"], "grounded": True}

    monkeypatch.setattr(model_tasks, "get_backend", lambda: DuplicateBackend())
    result = model_tasks.generate_quiz(QuizRequest(
        topic="Homographies", question_count=2, question_types=["mcq"],
        documents=[{"name": "camera.pdf", "text": "Homographies stitch images under camera rotation only."}],
    ))
    assert len(result.questions) == 1


def test_quiz_generator_batches_large_requests_to_avoid_truncated_gpu_json(monkeypatch):
    from ai_services import model_tasks
    from ai_services.contracts import QuizRequest
    from ai_services.gpu_backend import ModelBackendError

    class BatchLimitedBackend:
        enabled = True
        model_version = "test-gpu-0.1.0"

        def __init__(self):
            self.calls = 0

        def generate_json(self, *, user_prompt, **_kwargs):
            self.calls += 1
            match = re.search(r"exact question plan: (\[.*?\])\.\n", user_prompt, flags=re.DOTALL)
            plan = json.loads(match.group(1))
            if len(plan) > 2:
                raise ModelBackendError("The model returned incomplete JSON")
            return {
                "title": "AI models quiz",
                "questions": [
                    {
                        **item,
                        "prompt": f"Question about {item['focus']}",
                        "options": [f"Answer {item['id']}", "Distractor B", "Distractor C", "Distractor D"],
                        "answer": f"Answer {item['id']}",
                        "rationale": f"Rationale for {item['id']}",
                        "source_refs": [],
                    }
                    for item in plan
                ],
                "sources": [],
                "grounded": False,
            }

    backend = BatchLimitedBackend()
    monkeypatch.setattr(model_tasks, "get_backend", lambda: backend)
    result = model_tasks.generate_quiz(
        QuizRequest(topic="AI models", question_count=10, question_types=["mcq"], bloom_levels=["remember", "understand", "apply"])
    )

    assert result.model_version == "test-gpu-0.1.0"
    assert len(result.questions) == 10
    assert len({item.prompt for item in result.questions}) == 10
    assert backend.calls == 5


def test_quiz_preserves_valid_questions_when_a_later_batch_returns_invalid_json(monkeypatch):
    from ai_services import model_tasks
    from ai_services.contracts import QuizRequest
    from ai_services.gpu_backend import ModelBackendError

    class FailingLaterBackend:
        enabled = True
        strict_errors = True
        model_version = "test-model"
        calls = 0

        def generate_json(self, *, user_prompt, **_kwargs):
            self.calls += 1
            if self.calls > 1:
                raise ModelBackendError("The model returned incomplete JSON")
            plan = json.loads(re.search(r"exact question plan: (\[.*?\])\.\n", user_prompt, re.S).group(1))
            return {"title": "Camera quiz", "questions": [{
                "id": item["id"], "type": "mcq", "bloom": item["bloom"],
                "prompt": "Where does the optical axis intersect the image plane?" if item["id"] == "q1" else
                          "Which property controls the scale of projection?",
                "options": ["Principal point" if item["id"] == "q1" else "Focal length", "Wrong A", "Wrong B", "Wrong C"],
                "answer": "A", "rationale": "The principal point is where the optical axis intersects the image plane." if item["id"] == "q1" else
                          "Focal length controls the scale of projection.",
                "source_refs": ["camera.pdf"],
            } for item in plan], "sources": ["camera.pdf"], "grounded": True}

    backend = FailingLaterBackend()
    monkeypatch.setattr(model_tasks, "get_backend", lambda: backend)
    result = model_tasks.generate_quiz(QuizRequest(
        topic="Camera geometry", question_count=4, question_types=["mcq"],
        documents=[{"name": "camera.pdf", "text": "The principal point is where the optical axis intersects the image plane. Focal length controls the scale of projection."}],
    ))
    assert len(result.questions) == 2
    assert result.model_version == "test-model"
    assert backend.calls == 3


def test_quiz_rejects_same_answer_fact_in_differently_worded_questions(monkeypatch):
    from ai_services import model_tasks
    from ai_services.contracts import QuizRequest

    class RepeatedFactBackend:
        enabled = True
        model_version = "test-model"

        @staticmethod
        def generate_json(*, user_prompt, **_kwargs):
            plan = json.loads(re.search(r"exact question plan: (\[.*?\])\.\n", user_prompt, re.S).group(1))
            return {"title": "Camera quiz", "questions": [{
                "id": item["id"], "type": "mcq", "bloom": item["bloom"],
                "prompt": "Which transform aligns two images of a flat wall?" if item["id"] == "q1" else
                          "What maps one projective plane into another?",
                "options": ["3x3 projective transformation (homography)", "Wrong A", "Wrong B", "Wrong C"],
                "answer": "A", "rationale": "A projective transformation (homography) maps one projective plane into another.",
                "source_refs": ["camera.pdf"],
            } for item in plan], "sources": ["camera.pdf"], "grounded": True}

    monkeypatch.setattr(model_tasks, "get_backend", lambda: RepeatedFactBackend())
    result = model_tasks.generate_quiz(QuizRequest(
        topic="Homographies", question_count=2, question_types=["mcq"],
        documents=[{"name": "camera.pdf", "text": "A projective transformation (homography) maps one projective plane into another."}],
    ))
    assert len(result.questions) == 1


def test_automated_grader_scores_each_rubric_criterion_but_requires_review():
    app = importlib.import_module("ai_services.automated_grader").app
    response = TestClient(app).post(
        "/predict",
        json={
            "submission": "Backpropagation computes gradients and gradient descent uses them to update weights.",
            "reference_answer": "Backpropagation computes gradients. Gradient descent updates model weights.",
            "max_score": 20,
            "rubric": [
                {"name": "Gradient computation", "description": "Explain backpropagation gradients", "points": 10},
                {"name": "Weight update", "description": "Explain gradient descent weight updates", "points": 10},
            ],
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert 0 <= result["score"] <= 20
    assert 0 <= result["confidence"] <= 1
    assert len(result["rubric_results"]) == 2
    assert sum(item["awarded_points"] for item in result["rubric_results"]) == result["score"]
    assert result["requires_teacher_review"] is True
    assert result["final_authority"] == "teacher"


def test_automated_grader_rejects_empty_submission():
    app = importlib.import_module("ai_services.automated_grader").app
    response = TestClient(app).post(
        "/predict",
        json={
            "submission": "",
            "reference_answer": "A valid answer",
            "max_score": 10,
            "rubric": [{"name": "Accuracy", "description": "Correct answer", "points": 10}],
        },
    )
    assert response.status_code == 422


def test_phase1_services_publish_prometheus_request_metrics():
    modules = ("quiz_generator", "automated_grader", "slide_summarizer")
    for module_name in modules:
        app = importlib.import_module(f"ai_services.{module_name}").app
        response = TestClient(app).get("/metrics")
        assert response.status_code == 200
        assert "ialp_model_requests_total" in response.text
        assert "ialp_model_request_duration_seconds" in response.text


def test_gateway_has_strict_phase1_service_response_validation():
    from app import model_gateway

    assert hasattr(model_gateway, "validate_service_result")
    valid = {
        "summary": "Grounded summary",
        "key_points": ["Grounded point"],
        "study_cards": [{"front": "Question", "back": "Answer", "source_ref": "lecture.pdf"}],
        "sources": ["lecture.pdf"],
        "grounded": True,
        "model_version": "baseline-0.1.0",
    }
    assert model_gateway.validate_service_result("slide-summarizer", valid)["grounded"] is True

    try:
        model_gateway.validate_service_result("slide-summarizer", {"summary": "missing fields"})
    except ValueError:
        pass
    else:
        raise AssertionError("Malformed service output must be rejected")


def test_gpu_json_extractor_accepts_fenced_and_prefixed_objects():
    from ai_services.gpu_backend import _extract_json

    assert _extract_json('```json\n{"ok": true}\n```') == {"ok": True}
    assert _extract_json('result follows: {"score": 4} trailing') == {"score": 4}


def test_gpu_json_extractor_repairs_mismatched_llm_closing_delimiters():
    from ai_services.gpu_backend import _extract_json

    malformed = '{"questions":[{"id":"q1","source_refs":[]]},"sources":[],"grounded":false}'
    result = _extract_json(malformed)

    assert result["questions"] == [{"id": "q1", "source_refs": []}]
    assert result["sources"] == []


def test_gpu_json_extractor_repairs_missing_structural_closers_only():
    from ai_services.gpu_backend import _extract_json

    incomplete = '{"questions":[{"id":"q1","source_refs":[]}'
    result = _extract_json(incomplete)

    assert result == {"questions": [{"id": "q1", "source_refs": []}]}


def test_unified_phase1_server_mounts_all_three_services():
    app = importlib.import_module("ai_services.phase1_server").app
    client = TestClient(app)
    assert client.get("/quiz/health").json()["module"] == "quiz-generator"
    assert client.get("/grader/health").json()["module"] == "automated-grader"
    assert client.get("/summary/health").json()["module"] == "slide-summarizer"
    runtime = client.get("/health").json()
    assert runtime["backend"] == "baseline"
    assert runtime["loaded"] is False


def test_phase1_evaluator_calculates_pearson_without_extra_dependencies():
    from scripts.evaluate_phase1_gpu import pearson

    assert pearson([1, 2, 3], [2, 4, 6]) == 1.0
    assert pearson([1], [1]) is None
