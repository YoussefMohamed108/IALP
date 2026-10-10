"""Regressions for plausible-looking outputs with no supporting evidence."""
from __future__ import annotations

import asyncio
from pathlib import Path
import re
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from ai_services.contracts import (
    EngagementRequest, GradingRequest, PathRequest, QuizRequest,
    RetrievedPassage, SummaryRequest, TutorRequest,
)


def test_dropout_fallback_never_invents_a_risk_score(monkeypatch):
    from app import model_gateway

    monkeypatch.setattr(model_gateway, "settings", SimpleNamespace(model_mode="mock"))
    with pytest.raises(HTTPException) as error:
        asyncio.run(model_gateway.run_tool("dropout-predictor", {"features": {"average_grade": 12}}))
    assert error.value.status_code == 503


def test_dropout_requires_first_semester_observations():
    from ai_services.contracts import DropoutRequest

    with pytest.raises(ValidationError, match="first-semester"):
        DropoutRequest.model_validate({"features": {"average_grade": 12}})


def test_advisor_risk_form_has_no_example_student_values():
    html = (Path(__file__).resolve().parents[1] / "app" / "static" / "index.html").read_text(encoding="utf-8")
    form = html.split('id="riskForm"', 1)[1].split("</form>", 1)[0]
    assert not re.search(r'<input id="risk[^\"]+"[^>]*\bvalue=', form)
    for field in ("riskTuition", "riskDebtor", "riskScholarship", "riskDaytime"):
        assert f'<select id="{field}"><option value="">Unknown</option>' in form


def test_path_recommender_does_not_invent_a_concept_without_learning_data():
    from ai_services.path_recommender import recommend

    result = recommend(PathRequest(goal="learn backpropagation"))
    assert result.recommendations == []
    assert "no" in result.notice.casefold()


def test_path_payload_does_not_assign_default_mastery_to_indexed_course_concepts():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.database import Base
    from app.learning_runtime import prepare_learning_payload
    from app.models import Course, CourseConcept, Role, User

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        teacher = User(email="teacher@example.com", full_name="Teacher", password_hash="x", role=Role.TEACHER)
        student = User(email="student@example.com", full_name="Student", password_hash="x", role=Role.STUDENT)
        db.add_all([teacher, student])
        db.flush()
        course = Course(code="AUDIT102", title="Audit", teacher_id=teacher.id)
        db.add(course)
        db.flush()
        db.add(CourseConcept(course_id=course.id, name="Backpropagation", prerequisites=[]))
        db.flush()
        payload, _student_id = prepare_learning_payload("path-recommender", {}, course.id, student, db)
    assert payload["concepts"] == []


def test_grader_requires_actual_reference_or_rubric():
    with pytest.raises(ValidationError):
        GradingRequest.model_validate({"submission": "Backpropagation updates weights."})


def test_baseline_grader_does_not_reward_an_explicit_contradiction():
    from ai_services.baseline import grade

    result = grade(GradingRequest(
        submission="Backpropagation does not calculate gradients and gradient descent does not update weights.",
        reference_answer="Backpropagation calculates gradients and gradient descent updates weights.",
        rubric=[{"name": "Accuracy", "description": "Backpropagation calculates gradients and gradient descent updates weights.", "points": 10}],
        max_score=10,
    ))
    assert result.score < 5
    assert result.confidence <= 0.4


def test_engagement_rejects_an_empty_signal_set():
    from ai_services.engagement_detector import runtime

    with pytest.raises(ValueError, match="signal|frame"):
        runtime.predict(EngagementRequest(consent=True))


def test_engagement_local_fallback_rejects_an_empty_signal_set():
    from app.model_gateway import _local_engagement

    with pytest.raises(ValueError, match="signal|frame"):
        _local_engagement({"consent": True})


def test_summary_rejects_novel_claims_despite_shared_topic_words(monkeypatch):
    from ai_services import model_tasks

    class UnsupportedBackend:
        enabled = True
        model_version = "test-model"

        @staticmethod
        def generate_json(**_kwargs):
            claim = "Camera matrix is a banana-powered device."
            return {"summary": claim, "key_points": [claim],
                    "study_cards": [{"front": "What is the camera matrix?", "back": claim, "source_ref": "camera.pdf"}],
                    "sources": ["camera.pdf"], "grounded": True}

    monkeypatch.setattr(model_tasks, "get_backend", lambda: UnsupportedBackend())
    result = model_tasks.summarize(SummaryRequest(
        topic="camera matrix", max_key_points=1, max_study_cards=1,
        documents=[{"name": "camera.pdf", "text": "The camera matrix maps world coordinates into image coordinates."}],
    ))
    assert result.model_version == "baseline-0.1.0"
    assert "banana" not in result.summary


def test_quiz_rejects_answer_absent_from_attached_lecture(monkeypatch):
    from ai_services import model_tasks

    class UnsupportedBackend:
        enabled = True
        model_version = "test-model"

        @staticmethod
        def generate_json(**_kwargs):
            return {"title": "Camera quiz", "questions": [{
                "id": "q1", "type": "mcq", "bloom": "remember",
                "prompt": "What maps world coordinates into image coordinates?",
                "options": ["Bananas", "Camera matrix", "A lens", "The aperture"],
                "answer": "Bananas", "rationale": "Bananas map coordinates.",
                "source_refs": ["camera.pdf"],
            }], "sources": ["camera.pdf"], "grounded": True}

    monkeypatch.setattr(model_tasks, "get_backend", lambda: UnsupportedBackend())
    result = model_tasks.generate_quiz(QuizRequest(
        topic="camera matrix", question_count=1, question_types=["mcq"], bloom_levels=["remember"],
        documents=[{"name": "camera.pdf", "text": "The camera matrix maps world coordinates into image coordinates."}],
    ))
    assert result.model_version == "baseline-0.1.0"
    assert all(question.answer != "Bananas" for question in result.questions)


def test_tutor_rejects_answer_with_unsupported_claim(monkeypatch):
    from ai_services import model_tasks

    class UnsupportedBackend:
        enabled = True
        model_version = "test-model"

        @staticmethod
        def generate_json(**_kwargs):
            return {"answer": "Backpropagation computes gradients using bananas from the moon.",
                    "hints": ["Think about gradients."], "follow_up_question": "Which rule is used?",
                    "citations": ["lecture.pdf"], "retrieved_passages": [], "grounded": True,
                    "confidence": 0.9, "notice": "Grounded."}

    monkeypatch.setattr(model_tasks, "get_backend", lambda: UnsupportedBackend())
    passages = [RetrievedPassage(source_name="lecture.pdf", excerpt="Backpropagation computes gradients with the chain rule.", relevance=0.8)]
    result = model_tasks.tutor(TutorRequest(question="How does backpropagation compute gradients?"), passages)
    assert result.model_version == "socratic-rag-baseline-1.0.0"
    assert "bananas" not in result.answer


def test_adaptive_tool_does_not_generate_placeholder_questions():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.database import Base
    from app.learning_runtime import prepare_learning_payload
    from app.models import Role, User

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        student = User(id=1, email="student@example.com", full_name="Student", password_hash="x", role=Role.STUDENT)
        payload, _student_id = prepare_learning_payload("adaptive-difficulty", {"concept": "Backpropagation"}, None, student, db)
    assert payload["candidates"] == []


def test_adaptive_prior_without_answers_is_not_saved_as_mastery():
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from app.database import Base
    from app.learning_runtime import persist_learning_result
    from app.models import Course, Role, StudentConceptState, User

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        teacher = User(email="teacher@example.com", full_name="Teacher", password_hash="x", role=Role.TEACHER)
        student = User(email="student@example.com", full_name="Student", password_hash="x", role=Role.STUDENT)
        db.add_all([teacher, student])
        db.flush()
        course = Course(code="AUDIT101", title="Audit", teacher_id=teacher.id)
        db.add(course)
        db.flush()
        persist_learning_result("adaptive-difficulty", {"responses": []}, {
            "concept": "Backpropagation", "response_count": 0, "ability_estimate": 0,
            "mastery_probability": 0.5, "standard_error": 1,
        }, course.id, student.id, db)
        assert db.scalar(select(StudentConceptState).where(StudentConceptState.student_id == student.id)) is None
