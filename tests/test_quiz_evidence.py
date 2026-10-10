import json
import re

import pytest

from ai_services import model_tasks
from ai_services.contracts import QuizRequest, SourceDocument
from ai_services.quiz_evidence import build_evidence_bank
from ai_services.quiz_evidence import QuizEvidence


def test_evidence_bank_includes_late_teaching_slides_and_ignores_metadata():
    text = ("[Slide 1]\nUniversity overview\n" + "Course metadata. " * 1000
            + "\n\n[Slide 2]\nPinhole imaging\nEach scene point contributes to only one sensor pixel."
            + "\n\n[Slide 90]\nRANSAC algorithm\nGet four point correspondences randomly. Compute the homography using DLT. Count inliers and keep the model with the highest number of inliers.")
    document = SourceDocument(name="lecture.pptx", text=text)
    bank = build_evidence_bank([document], "course lecture")[document.name]
    assert {item.section_ref for item in bank} == {"Slide 2", "Slide 90"}
    assert all("University" not in item.text for item in bank)


def test_quiz_uses_selected_late_passage_and_stores_verified_quote(monkeypatch):
    class PassageBackend:
        enabled = True
        supports_schema = True
        model_version = "evidence-test"

        @staticmethod
        def generate_json(*, user_prompt, **_kwargs):
            plan = json.loads(re.search(r"exact question plan: (\[.*?\])\.\n", user_prompt, re.S).group(1))
            assert 'section_ref": "Slide 90"' in user_prompt
            assert "Course metadata" not in user_prompt
            return {"title": "RANSAC quiz", "questions": [{
                "id": plan[0]["id"], "type": "mcq", "bloom": "remember",
                "prompt": "How many correspondences are sampled for a homography?",
                "options": ["A. Four point correspondences", "B. One correspondence", "C. Two correspondences", "D. Three correspondences"],
                "answer": "A", "rationale": "Get four point correspondences randomly.",
                "source_refs": ["lecture.pptx"], "evidence_excerpt": "Get four point correspondences randomly.",
            }], "sources": ["lecture.pptx"], "grounded": True}

    monkeypatch.setattr(model_tasks, "get_backend", lambda: PassageBackend())
    result = model_tasks.generate_quiz(QuizRequest(
        topic="course lecture", question_count=1, question_types=["mcq"], bloom_levels=["remember"],
        documents=[{"name": "lecture.pptx", "text": "[Slide 1]\nUniversity overview\n" + "Course metadata. " * 1000
                   + "\n\n[Slide 90]\nRANSAC algorithm\nGet four point correspondences randomly. Compute the homography using DLT. Count inliers and keep the model with the highest number of inliers."}],
    ))
    question = result.questions[0]
    assert result.model_version == "evidence-test"
    assert question.answer == "Four point correspondences"
    assert question.answer in question.options
    assert question.source_sections == ["Slide 90"]
    assert question.evidence_excerpt == "Get four point correspondences randomly."


def test_citation_does_not_validate_a_fabricated_evidence_quote(monkeypatch):
    class FabricatedQuoteBackend:
        enabled = True
        supports_schema = True
        model_version = "fabricated-quote"

        @staticmethod
        def generate_json(**_kwargs):
            return {"title": "Camera quiz", "questions": [{
                "id": "q1", "type": "mcq", "bloom": "remember",
                "prompt": "Where is the optical axis intersection?",
                "options": ["Principal point", "Focal length", "Rotation", "Translation"],
                "answer": "Principal point", "rationale": "The principal point is where the optical axis intersects the image plane.",
                "source_refs": ["camera.pdf"], "evidence_excerpt": "This quotation was invented and is absent from the lecture.",
            }], "sources": ["camera.pdf"], "grounded": True}

    monkeypatch.setattr(model_tasks, "get_backend", lambda: FabricatedQuoteBackend())
    result = model_tasks.generate_quiz(QuizRequest(
        topic="Camera geometry", question_count=1, question_types=["mcq"], bloom_levels=["remember"],
        documents=[{"name": "camera.pdf", "text": "The principal point is where the optical axis intersects the image plane."}],
    ))
    assert result.model_version != "fabricated-quote"


@pytest.mark.parametrize("answer,evidence", [
    ("3x4", "The camera matrix has dimensions 3 x 4."),
    ("SVD", "Solve the homogeneous system with SVD."),
    ("DLT", "Compute the homography using DLT."),
])
def test_literal_mathematical_answers_and_acronyms_are_supported(answer, evidence):
    assert model_tasks._supported_quiz_claim(answer, evidence)
    assert not model_tasks._supported_quiz_claim("4x4", "The camera matrix has dimensions 3 x 4.")


def test_short_supported_rationale_is_not_rejected_for_citation_wrapper_words():
    evidence = "Get four point correspondences randomly.\nCompute H using DLT\nCount inliers"
    rationale = "The lecture explicitly lists Count inliers as the step immediately following Compute H using DLT in the sequence."
    assert model_tasks._supported_quiz_claim(rationale, evidence)
    assert not model_tasks._supported_quiz_claim("Bananas control the image.", evidence)


def test_question_rephrasing_across_two_lectures_is_still_a_duplicate():
    first = "When generalizing the camera matrix, what is the primary reason for distinguishing between world points and image points?"
    second = "According to the generalization of the camera matrix, what is the primary reason for distinguishing between world points and image points?"
    assert model_tasks._repeated_quiz_prompt(model_tasks._quiz_prompt_terms(second), [model_tasks._quiz_prompt_terms(first)])
    assert not model_tasks._repeated_quiz_prompt(model_tasks._quiz_prompt_terms("What assumption is made about the focus distance of a lens camera?"), [model_tasks._quiz_prompt_terms(first)])


def test_failed_slot_can_be_filled_from_unused_evidence_without_repeating_valid_questions(monkeypatch):
    texts = [
        "The principal point is where the optical axis intersects the image plane.",
        "Camera rotation changes the camera orientation.",
        "The aperture controls the amount of light entering the camera.",
        "Focal length controls the scale of projection.",
    ]
    bank = {"camera.pdf": [QuizEvidence(f"slot-{index}", "camera.pdf", f"Slide {index + 1}", text, text)
                           for index, text in enumerate(texts)]}
    monkeypatch.setattr(model_tasks, "build_evidence_bank", lambda *_args: bank)

    class TopUpBackend:
        enabled = True
        model_version = "topup-test"
        calls = 0

        def generate_json(self, *, user_prompt, **_kwargs):
            self.calls += 1
            plan = json.loads(re.search(r"exact question plan: (\[.*?\])\.\n", user_prompt, re.S).group(1))
            rows = []
            for item in plan:
                valid = item["id"] == "q1" or item["section_ref"] == "Slide 4"
                answer = "Principal point" if item["id"] == "q1" else "Focal length" if valid else "Bananas"
                rationale = texts[0] if item["id"] == "q1" else texts[3] if valid else "Bananas control the image."
                rows.append({"id": item["id"], "type": "mcq", "bloom": item["bloom"],
                             "prompt": "Where is the optical axis intersection?" if item["id"] == "q1" else
                                       "What controls the scale of projection?",
                             "options": [answer, "Wrong A", "Wrong B", "Wrong C"], "answer": answer,
                             "rationale": rationale, "source_refs": ["camera.pdf"]})
            return {"title": "Camera quiz", "questions": rows, "sources": ["camera.pdf"], "grounded": True}

    backend = TopUpBackend()
    monkeypatch.setattr(model_tasks, "get_backend", lambda: backend)
    result = model_tasks.generate_quiz(QuizRequest(topic="Camera geometry", question_count=2, question_types=["mcq"],
        documents=[{"name": "camera.pdf", "text": "\n\n".join(texts)}]))
    assert result.model_version == "topup-test"
    assert [item.id for item in result.questions] == ["q1", "q2"]
    assert [item.answer for item in result.questions] == ["Principal point", "Focal length"]
    assert result.questions[1].source_sections == ["Slide 4"]
    assert backend.calls == 4
