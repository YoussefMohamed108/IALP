from __future__ import annotations

import os
import shutil
import asyncio
from io import BytesIO
from pathlib import Path

DB_FILE = Path(__file__).parent / "test.db"
STORAGE_DIR = Path(__file__).parent / "test_uploads"
os.environ["IALP_DATABASE_URL"] = f"sqlite:///{DB_FILE.as_posix()}"
os.environ["IALP_STORAGE_DIR"] = str(STORAGE_DIR)

from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app


def setup_module():
    Base.metadata.drop_all(engine)


def teardown_module():
    Base.metadata.drop_all(engine)
    engine.dispose()
    DB_FILE.unlink(missing_ok=True)
    shutil.rmtree(STORAGE_DIR, ignore_errors=True)


def login(client: TestClient, role: str) -> str:
    credentials = {
        "admin": ("admin@ialp.local", "Admin123!"),
        "teacher": ("teacher@ialp.local", "Teacher123!"),
        "student": ("student@ialp.local", "Student123!"),
        "advisor": ("advisor@example.com", "Password123!"),
    }
    email, password = credentials[role]
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["token"]


def test_health_and_role_permissions():
    with TestClient(app) as client:
        assert client.get("/api/health").json()["status"] == "healthy"
        student_token = login(client, "student")
        headers = {"Authorization": f"Bearer {student_token}"}
        assert client.get("/api/users", headers=headers).status_code == 200
        forbidden = client.post("/api/users", headers=headers, json={"email": "x@example.com", "full_name": "Test User", "password": "Password123!", "role": "student"})
        assert forbidden.status_code == 403


def test_teacher_creates_student_and_runs_grader():
    with TestClient(app) as client:
        teacher_token = login(client, "teacher")
        headers = {"Authorization": f"Bearer {teacher_token}"}
        created = client.post("/api/users", headers=headers, json={"email": "new.student@example.com", "full_name": "New Student", "password": "Password123!", "role": "student"})
        assert created.status_code == 201
        result = client.post("/api/tools/automated-grader/run", headers=headers, json={"input": {"text": "A sample answer"}})
        assert result.status_code == 200
        assert result.json()["result"]["requires_teacher_review"] is True


def test_student_cannot_run_teacher_tool():
    with TestClient(app) as client:
        token = login(client, "student")
        response = client.post("/api/tools/quiz-generator/run", headers={"Authorization": f"Bearer {token}"}, json={"input": {"topic": "RAG"}})
        assert response.status_code == 403


def test_course_materials_are_role_scoped_and_do_not_overwrite():
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        first = client.post(f"/api/courses/{course_id}/materials", headers=teacher, files={"file": ("lecture.txt", b"version one", "text/plain")})
        second = client.post(f"/api/courses/{course_id}/materials", headers=teacher, files={"file": ("lecture.txt", b"version two", "text/plain")})
        assert first.status_code == 201
        assert second.status_code == 201
        assert first.json()["storage_key"] != second.json()["storage_key"]
        assert client.post(f"/api/courses/{course_id}/materials", headers=student, files={"file": ("x.txt", b"denied", "text/plain")}).status_code == 403
        listing = client.get(f"/api/courses/{course_id}/materials", headers=student)
        assert listing.status_code == 200
        assert len(listing.json()) == 2


def test_teacher_manages_enrollment_and_scoped_analytics():
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        created = client.post("/api/users", headers=teacher, json={"email": "enrollment.student@example.com", "full_name": "Enrollment Student", "password": "Password123!", "role": "student"})
        assert created.status_code == 201
        student_id = created.json()["id"]
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        assert client.post(f"/api/courses/{course_id}/students", headers=teacher, json={"student_id": student_id}).status_code == 201
        students = client.get(f"/api/courses/{course_id}/students", headers=teacher)
        assert students.status_code == 200
        assert any(item["id"] == student_id for item in students.json())
        analytics = client.get("/api/analytics/students", headers=teacher)
        assert analytics.status_code == 200
        assert any(item["student_id"] == student_id for item in analytics.json()["students"])
        assert client.delete(f"/api/courses/{course_id}/students/{student_id}", headers=teacher).status_code == 204


def test_admin_can_read_audit_log():
    with TestClient(app) as client:
        admin = {"Authorization": f"Bearer {login(client, 'admin')}"}
        response = client.get("/api/audit-logs", headers=admin)
        assert response.status_code == 200
        assert response.json()["total"] >= 1


def test_unknown_api_route_stays_json_and_security_headers_are_present():
    with TestClient(app) as client:
        response = client.get("/api/does-not-exist")
        assert response.status_code == 404
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["content-type"].startswith("application/json")


def test_main_stylesheet_contains_core_layout_rules():
    with TestClient(app) as client:
        response = client.get("/static/app.css")
        assert response.status_code == 200
        assert len(response.content) > 5000
        assert b".hidden" in response.content
        assert b".login-shell" in response.content
        assert b".app-shell" in response.content


def test_dialog_close_buttons_do_not_submit_forms():
    with TestClient(app) as client:
        page = client.get("/").text
        script = client.get("/static/app.js").text

        assert page.count('class="modal-close" type="button" data-close-dialog') == 6
        assert '$$("[data-close-dialog]")' in script
        assert 'button.closest("dialog").close()' in script


def document_fixtures() -> list[tuple[str, tuple[str, bytes, str]]]:
    import fitz
    from docx import Document
    from pptx import Presentation

    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "PDF attachment knowledge about neural networks")
    pdf_bytes = pdf.tobytes()
    pdf.close()

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "PPTX attachment knowledge"
    slide.placeholders[1].text = "Gradient descent optimizes model weights"
    pptx_stream = BytesIO()
    presentation.save(pptx_stream)

    document = Document()
    document.add_heading("DOCX attachment knowledge", level=1)
    document.add_paragraph("Backpropagation computes gradients through a network.")
    docx_stream = BytesIO()
    document.save(docx_stream)

    return [
        ("files", ("lecture.pdf", pdf_bytes, "application/pdf")),
        ("files", ("slides.pptx", pptx_stream.getvalue(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")),
        ("files", ("notes.docx", docx_stream.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
    ]


def test_ai_tool_accepts_and_extracts_pdf_pptx_and_docx_attachments():
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        response = client.post(
            "/api/tools/quiz-generator/run-with-attachments",
            headers=teacher,
            data={"course_id": str(course_id), "input": '{"topic":"Neural networks"}'},
            files=document_fixtures(),
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["result"]["attachment_count"] == 3
        assert body["result"]["context_characters"] > 100
        assert [item["name"] for item in body["attachments"]] == ["lecture.pdf", "slides.pptx", "notes.docx"]
        assert all(item["status"] == "extracted" for item in body["attachments"])


def test_ai_tool_rejects_an_attachment_with_a_disguised_file_type():
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        response = client.post(
            "/api/tools/quiz-generator/run-with-attachments",
            headers=teacher,
            data={"course_id": str(course_id), "input": "{}"},
            files=[("files", ("fake.pdf", b"not a pdf", "application/pdf"))],
        )

        assert response.status_code == 422
        assert "could not be read" in response.json()["detail"].lower()


def test_ai_tool_dialog_exposes_document_attachments():
    with TestClient(app) as client:
        page = client.get("/").text
        script = client.get("/static/app.js").text

        assert 'id="toolFiles" type="file" multiple accept=".pdf,.pptx,.docx"' in page
        assert 'id="toolCourse"' in page
        assert 'new FormData()' in script
        assert '/run-with-attachments' in script


def test_teacher_publishes_coursework_deadline_visible_to_enrolled_student():
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        created = client.post(
            "/api/activities",
            headers=teacher,
            json={
                "course_id": course_id,
                "kind": "assignment",
                "title": "Neural network worksheet",
                "description": "Complete questions 1 through 5.",
                "due_at": "2099-10-10T18:00:00Z",
                "max_points": 20,
                "is_published": True,
            },
        )

        assert created.status_code == 201, created.text
        activity = created.json()
        assert activity["course_code"] == "CSE-IALP"
        assert activity["kind"] == "assignment"
        assert activity["status"] == "upcoming"
        student_items = client.get("/api/activities", headers=student)
        assert student_items.status_code == 200
        assert any(item["id"] == activity["id"] for item in student_items.json())
        assert client.post("/api/activities", headers=student, json={"course_id": course_id, "kind": "quiz", "title": "Denied", "due_at": "2099-10-11T18:00:00Z"}).status_code == 403


def test_unpublished_and_archived_coursework_is_hidden_from_students():
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        draft = client.post("/api/activities", headers=teacher, json={"course_id": course_id, "kind": "quiz", "title": "Draft quiz", "due_at": "2099-11-01T12:00:00Z", "is_published": False})
        assert draft.status_code == 201
        assert all(item["id"] != draft.json()["id"] for item in client.get("/api/activities", headers=student).json())

        published = client.post("/api/activities", headers=teacher, json={"course_id": course_id, "kind": "quiz", "title": "Published quiz", "due_at": "2099-11-02T12:00:00Z", "is_published": True})
        assert published.status_code == 201
        assert client.delete(f"/api/activities/{published.json()['id']}", headers=teacher).status_code == 204
        assert all(item["id"] != published.json()["id"] for item in client.get("/api/activities", headers=student).json())


def test_enrolled_student_can_download_teacher_lecture_material():
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        uploaded = client.post(f"/api/courses/{course_id}/materials", headers=teacher, files={"file": ("week-01-lecture.pdf", b"lecture content", "application/pdf")})
        assert uploaded.status_code == 201
        downloaded = client.get(f"/api/courses/{course_id}/materials/{uploaded.json()['id']}/download", headers=student)
        assert downloaded.status_code == 200
        assert downloaded.content == b"lecture content"
        assert "week-01-lecture.pdf" in downloaded.headers["content-disposition"]


def test_portal_ui_contains_coursework_deadlines_and_lecture_library():
    with TestClient(app) as client:
        page = client.get("/").text
        script = client.get("/static/app.js").text

        assert 'data-page="coursework"' in page
        assert 'id="courseworkPage"' in page
        assert 'id="activityDialog"' in page
        assert 'id="upcomingActivities"' in page
        assert "loadActivities" in script
        assert 'materials: "Lecture materials"' in script
        assert "Lecture materials" in page


def test_uploaded_lecture_is_ingested_into_searchable_course_chunks():
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        pdf_file = document_fixtures()[0][1]
        uploaded = client.post(f"/api/courses/{course_id}/materials", headers=teacher, files={"file": pdf_file})

        assert uploaded.status_code == 201, uploaded.text
        assert uploaded.json()["status"] == "ready"
        assert uploaded.json()["chunk_count"] >= 1
        search = client.get(f"/api/knowledge/search?course_id={course_id}&q=neural+networks", headers=student)
        assert search.status_code == 200, search.text
        assert search.json()["items"]
        assert search.json()["items"][0]["document_name"] == "lecture.pdf"
        assert "neural" in search.json()["items"][0]["text"].lower()


def test_advisor_sees_only_assigned_risk_and_admin_risk_is_redacted():
    with TestClient(app) as client:
        admin = {"Authorization": f"Bearer {login(client, 'admin')}"}
        advisor = client.post("/api/users", headers=admin, json={"email": "advisor@example.com", "full_name": "Academic Advisor", "password": "Password123!", "role": "advisor"})
        assert advisor.status_code == 201, advisor.text
        students = client.get("/api/users?role=student", headers=admin).json()
        assigned = client.post("/api/advisors/assignments", headers=admin, json={"advisor_id": advisor.json()["id"], "student_id": students[0]["id"]})
        assert assigned.status_code == 201, assigned.text

        advisor_headers = {"Authorization": f"Bearer {login(client, 'advisor')}"}
        advisor_analytics = client.get("/api/analytics/students", headers=advisor_headers)
        assert advisor_analytics.status_code == 200
        assert [item["student_id"] for item in advisor_analytics.json()["students"]] == [students[0]["id"]]
        assert advisor_analytics.json()["students"][0]["risk"] is not None

        admin_analytics = client.get("/api/analytics/students", headers=admin)
        assert admin_analytics.status_code == 200
        assert all(item["risk"] is None and item["risk_level"] == "restricted" for item in admin_analytics.json()["students"])


def test_student_profile_does_not_expose_dropout_risk_score():
    with TestClient(app) as client:
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        profile = client.get("/api/dashboard/student-profile", headers=student)
        assert profile.status_code == 200
        assert "dropout_risk" not in profile.json()


def test_health_metrics_and_request_correlation_are_operational():
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["database"] == "healthy"
        assert len(health.json()["services"]) == 9
        assert health.headers["x-request-id"]
        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "ialp_http_requests_total" in metrics.text
        assert "ialp_http_request_duration_seconds" in metrics.text


def test_service_failure_degrades_to_safe_local_result(monkeypatch):
    from types import SimpleNamespace

    from app import model_gateway

    monkeypatch.setattr(model_gateway, "settings", SimpleNamespace(model_mode="service"))
    monkeypatch.setenv("QUIZ_SERVICE_URL", "http://127.0.0.1:1")
    result, _latency, source = asyncio.run(model_gateway.run_tool("quiz-generator", {"topic": "resilience"}))
    assert source == "degraded-mock"
    assert result["degraded"] is True


def test_repeated_failed_login_is_rate_limited():
    with TestClient(app) as client:
        responses = [client.post("/api/auth/login", json={"email": "brute-force@example.com", "password": "WrongPassword123!"}) for _ in range(6)]
        assert responses[-1].status_code == 429
        assert responses[-1].headers["retry-after"]
