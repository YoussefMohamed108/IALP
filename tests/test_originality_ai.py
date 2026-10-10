from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_services.contracts import OriginalityRequest, SourceDocument
from ai_services.originality_engine import find_matches


def test_first_attachment_becomes_submission_when_text_is_blank():
    request = OriginalityRequest(text="", documents=[
        SourceDocument(name="submission.docx", text="This is a sufficiently clear student submission passage for contract testing."),
        SourceDocument(name="reference.pdf", text="This is a separate reference passage used for comparison."),
    ])
    assert request.submission_name == "submission.docx"
    assert request.text.startswith("This is a sufficiently clear")
    assert [document.name for document in request.documents] == ["reference.pdf"]


def test_lexical_matcher_returns_source_evidence_and_offsets():
    copied = "Backpropagation computes gradients from the output error and propagates them through earlier network layers."
    submission = f"The student begins with an introduction. {copied} A short conclusion follows."
    coverage, highest, matches = find_matches(submission, [SourceDocument(name="lecture.pdf", text=copied)])
    assert coverage > 20
    assert highest > 0.9
    assert matches[0].source_name == "lecture.pdf"
    assert submission[matches[0].submission_start:matches[0].submission_end].strip() == copied


@pytest.mark.skipif(not Path("data/models/originality/ai_text_detector.joblib").is_file(), reason="local originality artifact is not installed")
def test_originality_service_returns_semantic_evidence_and_safe_notice():
    from ai_services.originality_checker import app

    submission = "Neural networks learn representations by repeatedly adjusting weighted connections. Backpropagation computes gradients from output errors and sends them through earlier layers. The optimizer updates parameters to reduce the loss across examples."
    reference = "A neural network learns useful representations through repeated changes to weighted connections. Backpropagation calculates gradients from the output error and propagates them through previous layers. An optimizer uses those gradients to lower the loss function."
    with TestClient(app) as client:
        response = client.post("/predict", json={"text": submission, "submission_name": "answer.docx", "documents": [{"name": "source.pdf", "text": reference}]})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["verdict"] == "review_matches"
    assert result["matches"]
    assert result["requires_teacher_review"] is True
    assert result["final_authority"] == "teacher"
    assert "not proof" not in result["notice"].lower() or "screening" in result["notice"].lower()
