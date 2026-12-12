"""Private, durable conversation and learning-memory regressions."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers import assistant


@pytest.fixture
def session():
    with TestClient(app) as client:
        headers = {}
        for role in ("admin", "student", "teacher"):
            result = client.post("/api/auth/login", json={"email": f"{role}@ialp.local", "password": f"{role.title()}123!"})
            assert result.status_code == 200
            headers[role] = {"Authorization": f"Bearer {result.json()['token']}"}
        course = client.get("/api/courses", headers=headers["student"]).json()[0]["id"]
        yield client, headers, course


def new_chat(client, headers, course, title="New chat"):
    response = client.post("/api/assistant/conversations", headers=headers, json={"course_id": course, "title": title})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def test_history_is_private_even_from_admin_and_course_checks_remain(session):
    client, headers, course = session
    ident = new_chat(client, headers["student"], course, "Camera revision")
    mine = client.get(f"/api/assistant/conversations?course_id={course}", headers=headers["student"]).json()
    assert any(row["id"] == ident and row["title"] == "Camera revision" for row in mine)
    # Administrators have no course assistant at all; lecturers cannot see students' chats.
    assert client.get(f"/api/assistant/messages?course_id={course}&conversation_id={ident}", headers=headers["admin"]).status_code == 403
    assert client.get(f"/api/assistant/conversations?course_id={course}", headers=headers["admin"]).status_code == 403
    assert client.post("/api/web/tasks/assistant", headers=headers["admin"], json={"course_id": course, "prompt": "Explain cameras"}).status_code == 403
    for role in ("teacher",):
        assert client.get(f"/api/assistant/messages?course_id={course}&conversation_id={ident}", headers=headers[role]).status_code == 404
        assert client.patch(f"/api/assistant/conversations/{ident}", headers=headers[role], json={"title": "Hijacked"}).status_code == 404
        assert client.post("/api/web/tasks/assistant", headers=headers[role], json={"course_id": course, "conversation_id": ident, "prompt": "Explain cameras"}).status_code == 404


def test_chats_do_not_mix_and_saved_preferences_are_used(session, monkeypatch):
    client, headers, course = session
    one = new_chat(client, headers["student"], course)
    two = new_chat(client, headers["student"], course)
    captured = []
    async def infer(slug, payload, user, db):
        captured.append(payload.input)
        return {"result": {"answer": "Camera coordinates map to pixels."}, "source": "test"}
    monkeypatch.setattr(assistant, "execute_tool", infer)
    def send(ident, prompt):
        response = client.post("/api/assistant/messages", headers=headers["student"], json={"course_id": course, "conversation_id": ident, "prompt": prompt})
        assert response.status_code == 200, response.text
        assert response.json()["conversation_id"] == ident
    send(one, "I prefer short explanations")
    send(one, "Explain the previous point")
    assert any("short explanations" in item["content"] for item in captured[-1]["history"])
    send(two, "Explain camera coordinates")
    assert captured[-1]["history"] == []
    assert "short explanations" in captured[-1]["learning_preference"]
    messages = client.get(f"/api/assistant/messages?course_id={course}&conversation_id={one}", headers=headers["student"]).json()
    assert len(messages) == 4
    assert client.get("/api/assistant/preferences", headers=headers["teacher"]).json().get("memory_notes", "") == ""


def test_memory_can_be_edited_disabled_and_cleared(session, monkeypatch):
    client, headers, course = session
    assert client.put("/api/assistant/preferences", headers=headers["student"], json={"response_style": "concise", "memory_enabled": False, "memory_notes": "Use diagrams"}).status_code == 200
    captured = []
    async def infer(slug, payload, user, db):
        captured.append(payload.input)
        return {"result": {"answer": "A grounded answer"}, "source": "test"}
    monkeypatch.setattr(assistant, "execute_tool", infer)
    ident = new_chat(client, headers["student"], course)
    client.post("/api/assistant/messages", headers=headers["student"], json={"course_id": course, "conversation_id": ident, "prompt": "I prefer detailed explanations"})
    assert "Use diagrams" not in captured[-1]["learning_preference"]
    preference = client.get("/api/assistant/preferences", headers=headers["student"]).json()
    assert preference["memory_notes"] == "Use diagrams"
    cleared = client.put("/api/assistant/preferences", headers=headers["student"], json={"response_style": "balanced", "memory_notes": "", "memory_enabled": True}).json()
    assert cleared["memory_notes"] == ""


def test_attachment_followup_reuses_only_conversation_files(session, monkeypatch):
    # Legacy opt-in retention remains supported; the new default is transient.
    monkeypatch.setenv("IALP_RETAIN_AI_ATTACHMENTS", "1")
    client, headers, course = session
    captured = []
    async def infer(slug, payload, **kwargs):
        captured.append(payload)
        return {"answer": "A camera maps coordinates."}, 1, "test"
    monkeypatch.setattr("app.routers.tools.run_tool", infer)
    ident = new_chat(client, headers["student"], course)
    sent = client.post("/api/assistant/messages-with-attachments", headers=headers["student"], data={"course_id": course, "conversation_id": ident, "prompt": "Explain this lecture"}, files=[("files", ("camera.txt", b"A camera maps world coordinates into image coordinates.", "text/plain"))])
    assert sent.status_code == 200, sent.text
    context = client.get(f"/api/assistant/context?course_id={course}&conversation_id={ident}", headers=headers["student"]).json()
    assert context["conversation_documents"][0]["name"] == "camera.txt"
    followup = client.post("/api/assistant/messages", headers=headers["student"], json={"course_id": course, "conversation_id": ident, "prompt": "Explain it again"})
    assert followup.status_code == 200, followup.text
    assert captured[-1]["documents"][0]["name"] == "camera.txt"
    assert "world coordinates" in captured[-1]["documents"][0]["text"]
    other = new_chat(client, headers["student"], course)
    context = client.get(f"/api/assistant/context?course_id={course}&conversation_id={other}", headers=headers["student"]).json()
    assert context["conversation_documents"] == []
    client.post("/api/assistant/messages", headers=headers["student"], json={"course_id": course, "conversation_id": other, "prompt": "Explain matrices"})
    assert captured[-1]["history"] == []
    assert client.get(f"/api/assistant/context?course_id={course}&conversation_id={ident}", headers=headers["admin"]).status_code == 403


def test_legacy_migration_preserves_history_and_is_idempotent(monkeypatch):
    from sqlalchemy import create_engine, text
    from app.database import Base
    from app import migrations
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with engine.begin() as db:
        db.execute(text("DROP TABLE assistant_messages"))
        db.execute(text("CREATE TABLE assistant_messages (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, course_id INTEGER NOT NULL, role VARCHAR(12), content TEXT, created_at DATETIME)"))
        for column in ("memory_notes", "memory_enabled"):
            db.execute(text(f"ALTER TABLE assistant_preferences DROP COLUMN {column}"))
        db.execute(text("INSERT INTO assistant_messages (user_id, course_id, role, content, created_at) VALUES (1, 2, 'user', 'Preserve this lecture question', '2026-10-01 10:00:00'), (1, 2, 'assistant', 'Preserve this answer', '2026-10-01 10:00:01'), (3, 2, 'user', 'Separate account', '2026-10-01 11:00:00')"))
    monkeypatch.setattr(migrations, "engine", engine)
    migrations.upgrade_schema()
    migrations.upgrade_schema()
    with engine.begin() as db:
        assert db.scalar(text("SELECT COUNT(*) FROM assistant_conversations")) == 2
        assert db.scalar(text("SELECT COUNT(*) FROM assistant_messages WHERE conversation_id IS NULL")) == 0
        assert db.scalar(text("SELECT content FROM assistant_messages WHERE id=1")) == "Preserve this lecture question"
        assert db.scalar(text("SELECT COUNT(DISTINCT conversation_id) FROM assistant_messages WHERE user_id=1")) == 1


def test_followup_history_contains_the_generated_questions_not_just_a_count():
    from app.models import AssistantMessage
    turn = AssistantMessage(role="assistant", content="Created 2 practice questions", result={"questions": [
        {"prompt": "Which matrix projects coordinates?", "options": ["Camera", "Identity"], "answer": "Camera", "rationale": "Projection uses the camera matrix."}]})
    data = assistant._tool_input("Explain question 1", "tutoring-chatbot", "balanced", "", [turn])
    assert "Which matrix projects coordinates?" in data["history"][0]["content"]
    assert "Answer: Camera" in data["history"][0]["content"]
