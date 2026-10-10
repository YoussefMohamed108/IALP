from fastapi.testclient import TestClient

from ai_services.adaptive_difficulty import app as difficulty_app
from ai_services.path_recommender import app as path_app
from ai_services.tutoring_chatbot import app as tutor_app


def test_path_recommender_prioritizes_the_largest_ready_gap():
    response = TestClient(path_app).post("/predict", json={
        "concepts": [
            {"concept": "Python", "mastery": 0.8, "attempts": 4},
            {"concept": "Neural networks", "mastery": 0.2, "attempts": 1},
        ],
        "peer_knowledge_states": [{"Python": 0.9, "Neural networks": 0.8}],
        "prerequisites": {"Neural networks": ["Python"]},
    })
    assert response.status_code == 200
    result = response.json()
    assert result["recommendations"][0]["concept"] == "Neural networks"
    assert result["recommendations"][0]["prerequisites_ready"] is True
    assert result["model_version"] == "collaborative-path-1.0.0"


def test_rasch_engine_updates_ability_and_never_repeats_answered_item():
    response = TestClient(difficulty_app).post("/predict", json={
        "concept": "Backpropagation",
        "responses": [{"item_id": "easy", "difficulty": -1, "correct": True}],
        "candidates": [
            {"item_id": "easy", "difficulty": -1, "prompt": "answered"},
            {"item_id": "medium", "difficulty": 0, "prompt": "next"},
        ],
    })
    assert response.status_code == 200
    result = response.json()
    assert result["ability_estimate"] > 0
    assert result["next_item"]["item_id"] == "medium"
    assert result["response_count"] == 1


def test_socratic_tutor_is_strictly_grounded_in_course_material():
    response = TestClient(tutor_app).post("/predict", json={
        "question": "How does backpropagation calculate gradients?",
        "documents": [{
            "name": "week-4.pdf",
            "mime_type": "application/pdf",
            "text": "Backpropagation applies the chain rule from the output layer toward earlier layers. The resulting gradients guide weight updates.",
        }],
    })
    assert response.status_code == 200
    result = response.json()
    assert result["grounded"] is True
    assert "week-4.pdf" in result["citations"]
    assert result["retrieved_passages"]


def test_tutor_refuses_to_invent_an_answer_without_retrieval():
    response = TestClient(tutor_app).post("/predict", json={"question": "What is the exam answer?", "documents": []})
    assert response.status_code == 200
    result = response.json()
    assert result["grounded"] is False
    assert result["confidence"] == 0


def test_engagement_requires_consent_and_never_retains_image():
    from ai_services.engagement_detector import app as engagement_app

    client = TestClient(engagement_app)
    denied = client.post("/predict", json={"consent": False, "signals": {"active_seconds": 10}})
    assert denied.status_code == 403
    allowed = client.post("/predict", json={"consent": True, "signals": {"active_seconds": 90, "idle_seconds": 10, "focus_changes": 1}})
    assert allowed.status_code == 200
    assert allowed.json()["image_retained"] is False
    assert 0 <= allowed.json()["engagement_index"] <= 1
