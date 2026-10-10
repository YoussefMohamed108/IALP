from pathlib import Path
import os
import sys
import tempfile
import time

_test_directory = tempfile.TemporaryDirectory(prefix="web-tests-", dir=Path(__file__).resolve().parents[1] / "tmp")
if "app.database" not in sys.modules:
    os.environ["IALP_DATABASE_URL"] = f"sqlite:///{(Path(_test_directory.name) / 'test.db').as_posix()}"
    os.environ["IALP_STORAGE_DIR"] = str(Path(_test_directory.name) / "uploads")

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import WebTask
from app.routers import assistant
from scripts.build_web_frontend import build


def teardown_module():
    engine.dispose()


def _clear_test_database():
    # Refuse to run destructive fixture cleanup against an application database.
    database = Path(engine.url.database).resolve()
    project = Path(__file__).resolve().parents[1]
    assert database.name == "test.db" and (database.parent == project / "tests" or
        (project / "tmp").resolve() in database.parents), database
    Base.metadata.drop_all(engine)


def _login(client, role):
    response = client.post("/api/auth/login", json={"email": f"{role}@ialp.local", "password": role.title() + "123!"})
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_web_bundle_contains_only_public_assets(tmp_path):
    build("https://backend.example.com", tmp_path)
    assert "Admin123!" not in (tmp_path / "static/app.js").read_text(encoding="utf-8")
    assert "data-demo" not in (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "web-runtime.js" in (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "backend.example.com/api/:path*" in (tmp_path / "vercel.json").read_text()
    assert not list(tmp_path.rglob("*.db"))


def test_explicit_demo_bundle_keeps_all_four_preset_buttons(tmp_path):
    build("https://backend.example.com", tmp_path, demo_access=True)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    script = (tmp_path / "static/app.js").read_text(encoding="utf-8")
    for role in ["admin", "teacher", "student", "advisor"]:
        assert f'data-demo="{role}"' in html
        assert f'{role}@ialp.local' in script
        assert f'{role.title()}123!' in script
    assert "Testing environment" in html


def test_public_demo_accounts_are_seeded_only_with_explicit_testing_switch():
    from app.config import settings
    from app.seed import initialize_database
    from app.models import User, Course, AdvisorAssignment
    from app.security import hash_password
    _clear_test_database()
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        db.add(User(email="owner@ialp.local", full_name="Owner", role="admin", password_hash=hash_password("Private-owner-secret-123")))
        db.commit()
    previous = settings.public_mode
    try:
        object.__setattr__(settings, "public_mode", True)
        os.environ["IALP_DEMO_ACCESS"] = "1"
        initialize_database()
        initialize_database()  # Restart must not create duplicate accounts/enrolments.
        with TestClient(app) as client:
            for role in ["admin", "teacher", "student", "advisor"]:
                result = client.post("/api/auth/login", json={"email": f"{role}@ialp.local", "password": role.title() + "123!"})
                assert result.status_code == 200
                assert result.json()["user"]["role"] == role
                headers = {"Authorization": "Bearer " + result.json()["token"]}
                assert client.get("/api/courses", headers=headers).json()
        with SessionLocal() as db:
            assert len(list(db.scalars(select(User)))) == 5
            assert len(list(db.scalars(select(AdvisorAssignment)))) == 1
        os.environ["IALP_DEMO_ACCESS"] = "0"
        initialize_database()
        with TestClient(app) as client:
            assert client.post("/api/auth/login", json={"email": "admin@ialp.local", "password": "Admin123!"}).status_code == 401
    finally:
        os.environ.pop("IALP_DEMO_ACCESS", None)
        object.__setattr__(settings, "public_mode", previous)
        _clear_test_database()


def test_public_password_policy_keeps_desktop_demo_mode_unchanged():
    import pytest
    from fastapi import HTTPException
    from app.config import settings
    from app.routers.users import _validate_public_password
    previous = settings.public_mode
    try:
        object.__setattr__(settings, "public_mode", True)
        with pytest.raises(HTTPException):
            _validate_public_password("Admin123!")
        _validate_public_password("A-long-unique-secret-123")
        object.__setattr__(settings, "public_mode", False)
        _validate_public_password("Admin123!")
    finally:
        object.__setattr__(settings, "public_mode", previous)


def test_queue_preserves_ownership_and_survives_request_upload_cleanup(monkeypatch):
    _clear_test_database()
    async def fake_response(course_id, prompt, files, user, db):
        assert await files[0].read() == b"Lecture evidence for queued work"
        return {"role": "assistant", "content": "Completed", "result": {"verified": True}}
    monkeypatch.setattr(assistant, "_respond", fake_response)
    with TestClient(app) as client:
        student = _login(client, "student")
        teacher = _login(client, "teacher")
        course = client.get("/api/courses", headers=student).json()[0]["id"]
        submitted = client.post("/api/web/tasks/assistant-with-attachments", headers=student,
            data={"course_id": course, "prompt": "/summary explain lecture"},
            files=[("files", ("lecture.txt", b"Lecture evidence for queued work", "text/plain"))])
        assert submitted.status_code == 202
        task_id = submitted.json()["task_id"]
        assert client.get(f"/api/web/tasks/{task_id}", headers=teacher).status_code == 404
        for _ in range(100):
            result = client.get(f"/api/web/tasks/{task_id}", headers=student).json()
            if result["status"] in {"completed", "failed"}:
                break
            time.sleep(0.01)
        assert result["status"] == "completed", result
        assert result["result"]["result"]["verified"] is True
        assert client.get(f"/api/web/tasks/{task_id}").status_code == 401
        assert client.post("/api/web/tasks/assistant", headers=student,
            json={"course_id": 999999, "prompt": "summarize lecture"}).status_code in {403, 404}
    _clear_test_database()


def test_restart_marks_interrupted_tasks_failed():
    from app.routers.web_tasks import recover_interrupted_tasks
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        db.add(WebTask(id="interrupted", user_id=1, status="running"))
        db.commit()
    recover_interrupted_tasks()
    with SessionLocal() as db:
        record = db.scalar(select(WebTask).where(WebTask.id == "interrupted"))
        assert record.status == "failed"
        assert "restarted" in record.error
    _clear_test_database()


def test_running_task_shows_validated_output_only_to_its_owner(monkeypatch):
    import asyncio
    from app.routers import web_tasks
    _clear_test_database()
    async def fake_response(course_id, prompt, files, user, db):
        web_tasks.publish_progress("completed", tool="slide-summarizer", result={"summary": "Validated summary."}, source="test")
        await asyncio.sleep(1)
        return {"content": "Done"}
    monkeypatch.setattr(assistant, "_respond", fake_response)
    with TestClient(app) as client:
        student = _login(client, "student")
        teacher = _login(client, "teacher")
        course = client.get("/api/courses", headers=student).json()[0]["id"]
        task = client.post("/api/web/tasks/assistant", headers=student,
            json={"course_id": course, "prompt": "summarize then make a quiz"}).json()["task_id"]
        for _ in range(50):
            response = client.get(f"/api/web/tasks/{task}", headers=student).json()
            if response["status"] != "queued":
                break
            time.sleep(.01)
        assert response["status"] == "running", response
        assert response["result"] is None
        assert response["progress"]["outputs"][0]["result"]["summary"] == "Validated summary."
        assert response["progress"]["tools"]["slide-summarizer"] == "completed"
        assert client.get(f"/api/web/tasks/{task}", headers=teacher).status_code == 404
        time.sleep(1.1)
    _clear_test_database()


def test_chat_context_lists_only_reusable_visible_course_lectures():
    from app.models import ContentDocument, ContentChunk
    _clear_test_database()
    with TestClient(app) as client:
        student = _login(client, "student")
        course = client.get("/api/courses", headers=student).json()[0]["id"]
        with SessionLocal() as db:
            for name, visible, status in [("saved.pdf", True, "ready"), ("hidden.pdf", False, "ready"), ("failed.pdf", True, "failed")]:
                document = ContentDocument(course_id=course, uploaded_by_id=1, original_name=name,
                                           is_visible=visible, status=status)
                db.add(document)
                db.flush()
                db.add(ContentChunk(document_id=document.id, course_id=course, ordinal=0, text="Course evidence", char_count=15))
            db.commit()
        response = client.get(f"/api/assistant/context?course_id={course}", headers=student)
        assert response.status_code == 200
        assert [item["name"] for item in response.json()["documents"]] == ["saved.pdf"]
        assert client.get("/api/assistant/context?course_id=999999", headers=student).status_code in {403, 404}
        assert client.get(f"/api/assistant/context?course_id={course}").status_code == 401
    _clear_test_database()
