"""Each role gets only its own features, enforced by the API (not just hidden in the UI)."""
import pytest
from fastapi.testclient import TestClient

from app.main import app

ROLES = ("admin", "teacher", "student", "advisor")


@pytest.fixture
def portal():
    with TestClient(app) as client:
        headers = {}
        for role in ROLES:
            result = client.post("/api/auth/login", json={"email": f"{role}@ialp.local", "password": f"{role.title()}123!"})
            assert result.status_code == 200, result.text
            headers[role] = {"Authorization": f"Bearer {result.json()['token']}"}
        course = client.get("/api/courses", headers=headers["teacher"]).json()[0]["id"]
        yield client, headers, course


def test_tool_lists_are_role_specific(portal):
    client, headers, _ = portal
    tools = {role: {tool["slug"] for tool in client.get("/api/tools", headers=headers[role]).json()} for role in ROLES}
    assert tools["admin"] == set()
    assert tools["advisor"] == {"dropout-predictor"}
    assert {"engagement-detector", "path-recommender", "adaptive-difficulty", "tutoring-chatbot"} <= tools["student"]
    assert not tools["student"] & {"automated-grader", "plagiarism-detector", "dropout-predictor"}
    assert {"automated-grader", "plagiarism-detector", "quiz-generator"} <= tools["teacher"]
    assert not tools["teacher"] & {"engagement-detector", "path-recommender", "adaptive-difficulty", "dropout-predictor"}


def test_admin_and_advisor_have_no_course_assistant(portal):
    client, headers, course = portal
    for role in ("admin", "advisor"):
        assert client.post("/api/assistant/conversations", headers=headers[role], json={"course_id": course}).status_code == 403
        assert client.get("/api/assistant/preferences", headers=headers[role]).status_code == 403
        assert client.post("/api/tools/quiz-generator/run", headers=headers[role], json={"course_id": course, "input": {"topic": "x"}}).status_code == 403
    assert client.get("/api/assistant/preferences", headers=headers["student"]).status_code == 200
    assert client.get("/api/assistant/preferences", headers=headers["teacher"]).status_code == 200


def test_student_tools_are_not_available_to_lecturers(portal):
    client, headers, course = portal
    for slug in ("adaptive-difficulty", "path-recommender", "engagement-detector"):
        assert client.post(f"/api/tools/{slug}/run", headers=headers["teacher"], json={"course_id": course, "input": {}}).status_code == 403
    for slug in ("automated-grader", "plagiarism-detector"):
        assert client.post(f"/api/tools/{slug}/run", headers=headers["student"], json={"course_id": course, "input": {}}).status_code == 403


def test_only_lecturers_publish_coursework_and_materials(portal):
    client, headers, course = portal
    activity = {"course_id": course, "kind": "quiz", "title": "Week 1 quiz", "due_at": "2030-01-01T10:00:00Z"}
    for role in ("admin", "student", "advisor"):
        assert client.post("/api/activities", headers=headers[role], json=activity).status_code == 403
        upload = client.post(f"/api/courses/{course}/materials", headers=headers[role], files={"file": ("notes.txt", b"lecture notes", "text/plain")})
        assert upload.status_code == 403
    created = client.post("/api/activities", headers=headers["teacher"], json=activity)
    assert created.status_code == 201, created.text
    # Administrators keep moderation: they can archive what a lecturer published.
    assert client.delete(f"/api/activities/{created.json()['id']}", headers=headers["admin"]).status_code == 204


def test_administration_and_advising_stay_with_their_roles(portal):
    client, headers, _ = portal
    for role in ("teacher", "student", "advisor"):
        assert client.get("/api/audit-logs", headers=headers[role]).status_code == 403
        assert client.post("/api/users", headers=headers[role], json={"full_name": "X Y", "email": "x@example.com", "password": "Password123!", "role": "student"}).status_code == 403
    assert client.get("/api/audit-logs", headers=headers["admin"]).status_code == 200
    assert client.get("/api/analytics/students", headers=headers["student"]).status_code == 403
    assert client.get("/api/analytics/institutional", headers=headers["advisor"]).status_code == 403
    student_id = client.get("/api/auth/me", headers=headers["student"]).json()["id"]
    assessment = {"features": {"units_enrolled": 6, "units_evaluated": 6, "units_approved": 5, "average_grade": 13}}
    for role in ("admin", "teacher", "student"):
        assert client.post(f"/api/advisors/students/{student_id}/risk-assessments", headers=headers[role], json=assessment).status_code == 403


def test_study_dashboard_is_student_only(portal):
    client, headers, _ = portal
    for role in ("admin", "teacher", "advisor"):
        assert client.get("/api/dashboard/study", headers=headers[role]).json() == {"recent_lectures": [], "conversations": []}
    assert client.put("/api/dashboard/engagement-consent?enabled=true", headers=headers["teacher"]).json()["enabled"] is False
