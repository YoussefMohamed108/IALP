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


def test_demo_advisor_is_available_for_assignment():
    with TestClient(app) as client:
        admin = {"Authorization": f"Bearer {login(client, 'admin')}"}
        advisors = client.get("/api/users?role=advisor", headers=admin)
        assert advisors.status_code == 200
        assert any(user["email"] == "advisor@ialp.local" and user["is_active"] for user in advisors.json())
        page = client.get("/").text
        assert 'data-demo="advisor"' in page


def test_teacher_cannot_provision_accounts_and_can_run_grader():
    with TestClient(app) as client:
        teacher_token = login(client, "teacher")
        headers = {"Authorization": f"Bearer {teacher_token}"}
        created = client.post("/api/users", headers=headers, json={"email": "new.student@example.com", "full_name": "New Student", "password": "Password123!", "role": "student"})
        assert created.status_code == 403
        result = client.post("/api/tools/automated-grader/run", headers=headers, json={"input": {"text": "Backpropagation calculates gradients.", "reference_answer": "Backpropagation calculates gradients."}})
        assert result.status_code == 200
        assert result.json()["result"]["requires_teacher_review"] is True


def test_student_cannot_run_teacher_tool():
    with TestClient(app) as client:
        token = login(client, "student")
        response = client.post("/api/tools/automated-grader/run", headers={"Authorization": f"Bearer {token}"}, json={"input": {"text": "A student answer"}})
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
        admin = {"Authorization": f"Bearer {login(client, 'admin')}"}
        created = client.post("/api/users", headers=admin, json={"email": "enrollment.student@example.com", "full_name": "Enrollment Student", "password": "Password123!", "role": "student"})
        assert created.status_code == 201
        student_id = created.json()["id"]
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        candidate = client.get(f"/api/courses/{course_id}/enrollment-candidate?email=enrollment.student@example.com", headers=teacher)
        assert candidate.status_code == 200
        assert candidate.json()["id"] == student_id
        assert client.post(f"/api/courses/{course_id}/students", headers=teacher, json={"student_id": student_id}).status_code == 201
        students = client.get(f"/api/courses/{course_id}/students", headers=teacher)
        assert students.status_code == 200
        assert any(item["id"] == student_id for item in students.json())
        analytics = client.get("/api/analytics/students", headers=teacher)
        assert analytics.status_code == 200
        assert any(item["student_id"] == student_id for item in analytics.json()["students"])
        assert client.delete(f"/api/courses/{course_id}/students/{student_id}", headers=teacher).status_code == 204


def test_only_admin_can_create_courses_and_assign_lecturers():
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        admin = {"Authorization": f"Bearer {login(client, 'admin')}"}
        teacher_id = next(user["id"] for user in client.get("/api/users?role=teacher", headers=admin).json() if user["email"] == "teacher@ialp.local")
        payload = {"code": "ROLE102", "title": "Role Scope", "teacher_id": teacher_id}
        assert client.post("/api/courses", headers=teacher, json=payload).status_code == 403
        created = client.post("/api/courses", headers=admin, json=payload)
        assert created.status_code == 201
        assert created.json()["teacher_id"] == teacher_id
        other_teacher = client.post("/api/users", headers=admin, json={"email": "other.teacher@example.com", "full_name": "Other Teacher", "password": "Password123!", "role": "teacher"})
        assert other_teacher.status_code == 201
        other_course = client.post("/api/courses", headers=admin, json={"code": "ROLE103", "title": "Another Unit", "teacher_id": other_teacher.json()["id"]})
        assert other_course.status_code == 201
        assert client.get(f"/api/courses/{other_course.json()['id']}/enrollment-candidate?email=student@ialp.local", headers=teacher).status_code == 403


def test_admin_created_local_username_can_sign_in_without_msa_sso():
    with TestClient(app) as client:
        admin = {"Authorization": f"Bearer {login(client, 'admin')}"}
        created = client.post("/api/users", headers=admin, json={
            "email": "campus.student@example.com", "username": "campus12345", "full_name": "Campus Student",
            "password": "Password123!", "role": "student",
        })
        assert created.status_code == 201
        assert created.json()["username"] == "campus12345"
        signed_in = client.post("/api/auth/login", json={"email": "campus12345", "password": "Password123!"})
        assert signed_in.status_code == 200
        assert signed_in.json()["user"]["username"] == "campus12345"
        duplicate = client.post("/api/users", headers=admin, json={
            "email": "another.student@example.com", "username": "campus12345", "full_name": "Another Student",
            "password": "Password123!", "role": "student",
        })
        assert duplicate.status_code == 409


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

        assert page.count('class="modal-close" type="button" data-close-dialog') == page.count("<dialog ")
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


def test_assistant_routes_requests_and_keeps_chat_private():
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        assert client.put("/api/assistant/preferences", headers=teacher, json={"response_style": "concise"}).status_code == 200
        assert client.get("/api/assistant/preferences", headers=student).json()["response_style"] == "balanced"
        response = client.post(
            "/api/assistant/messages-with-attachments", headers=teacher,
            data={"course_id": str(course_id), "prompt": "Summarize the attached lecture"},
            files=document_fixtures(),
        )
        assert response.status_code == 200, response.text
        assert response.json()["tool"] == "slide-summarizer"
        assert "Gradient descent" in response.json()["content"] or "Backpropagation" in response.json()["content"]
        teacher_messages = client.get(f"/api/assistant/messages?course_id={course_id}", headers=teacher).json()
        assert [item["role"] for item in teacher_messages[-2:]] == ["user", "assistant"]
        student_messages = client.get(f"/api/assistant/messages?course_id={course_id}", headers=student).json()
        assert all(item["id"] != response.json()["id"] for item in student_messages)
        assert client.post("/api/assistant/messages", headers=teacher, json={"course_id": course_id, "prompt": "  "}).status_code == 422


def test_slash_command_selects_tool_without_leaking_command_into_model_input(monkeypatch):
    from app.routers import assistant as assistant_router

    captured = {}

    async def selected_tool(slug, payload, _user, _db):
        captured.update(slug=slug, input=payload.input)
        return {"result": {"summary": "Camera intrinsics describe the image formation model.", "key_points": [],
                           "study_cards": [], "sources": [], "grounded": True, "model_version": "test-model"}, "source": "test"}

    monkeypatch.setattr(assistant_router, "execute_tool", selected_tool)
    with TestClient(app) as client:
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        course_id = client.get("/api/courses", headers=student).json()[0]["id"]
        response = client.post("/api/assistant/messages", headers=student, json={
            "course_id": course_id, "prompt": "/summary Make 10 MCQs from this lecture",
        })
        assert response.status_code == 200, response.text
        assert response.json()["tool"] == "slide-summarizer"
        assert captured["slug"] == "slide-summarizer"
        assert captured["input"]["topic"] == "Make 10 MCQs from this lecture"
        assert response.json()["content"].startswith("Camera intrinsics")


def test_assistant_runs_summary_and_quiz_from_one_lecture_attachment(monkeypatch):
    import app.document_ingestion as ingestion
    from app.vision_gateway import VisionResult

    monkeypatch.setattr(ingestion, "analyze_document_images", lambda _path, _ext: VisionResult(
        status="unavailable", detail="Ollama vision model was unavailable during upload."))
    lecture = Path(r"C:\Users\yousu\Downloads\MSA\CV\Lectures-20260926\CV Lecture 09_cameras2_slides-2.pptx")
    if not lecture.exists():
        import pytest
        pytest.skip("User-provided camera lecture unavailable")
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        response = client.post(
            "/api/assistant/messages-with-attachments", headers=teacher,
            data={"course_id": str(course_id), "prompt": "Summarize this lecture and make 5 MCQs based on it"},
            files={"files": (lecture.name, lecture.read_bytes(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["tool"] == "assistant-combined"
        assert [item["tool"] for item in body["result"]["outputs"]] == ["slide-summarizer"]
        assert [item["tool"] for item in body["result"]["errors"]] == ["quiz-generator"]
        summary = body["result"]["outputs"][0]["result"]
        assert "intrinsic" in summary["summary"].lower()
        assert "image" in body["result"]["errors"][0]["message"].lower()


def test_student_mcq_request_does_not_fall_back_to_tutoring_or_save_bad_quiz(monkeypatch):
    import app.document_ingestion as ingestion
    from app.vision_gateway import VisionResult

    monkeypatch.setattr(ingestion, "analyze_document_images", lambda _path, _ext: VisionResult(
        status="unavailable", detail="Ollama vision model was unavailable during upload."))
    lecture = Path(r"C:\Users\yousu\Downloads\MSA\CV\Lectures-20260926\CV Lecture 09_cameras2_slides-2.pptx")
    if not lecture.exists():
        import pytest
        pytest.skip("User-provided camera lecture unavailable")
    with TestClient(app) as client:
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        course_id = client.get("/api/courses", headers=student).json()[0]["id"]
        before = client.get(f"/api/assistant/messages?course_id={course_id}", headers=student).json()
        response = client.post(
            "/api/assistant/messages-with-attachments", headers=student,
            data={"course_id": str(course_id), "prompt": "Generate 10 MCQs based on the lectures attached"},
            files={"files": (lecture.name, lecture.read_bytes(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
        )
        assert response.status_code == 422, response.text
        assert "image understanding" in response.json()["detail"].lower()
        assert client.get(f"/api/assistant/messages?course_id={course_id}", headers=student).json() == before


def test_student_mcq_chat_returns_quiz_when_model_output_is_available(monkeypatch):
    from app.routers import tools as tool_router

    async def model_quiz(slug, payload, **options):
        assert slug == "quiz-generator"
        assert options["require_model_output"] is True
        assert payload["question_count"] == 10
        assert payload["question_types"] == ["mcq"]
        assert payload["documents"]
        return ({"title": "Camera quiz", "questions": [
            {"id": f"q{index + 1}", "type": "mcq", "bloom": "remember", "prompt": f"Camera question {index + 1}?",
             "options": ["A", "B", "C", "D"], "answer": "A", "rationale": "Supported by the lecture.",
             "source_refs": [payload["documents"][0]["name"]]} for index in range(10)
        ], "sources": [payload["documents"][0]["name"]], "grounded": True, "model_version": "test-model"}, 10, "service")

    monkeypatch.setattr(tool_router, "run_tool", model_quiz)
    with TestClient(app) as client:
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        course_id = client.get("/api/courses", headers=student).json()[0]["id"]
        response = client.post(
            "/api/assistant/messages-with-attachments", headers=student,
            data={"course_id": str(course_id), "prompt": "Generate 10 MCQs based on the lecture attached"},
            files={"files": document_fixtures()[0][1]},
        )
        assert response.status_code == 200, response.text
        assert response.json()["tool"] == "quiz-generator"
        assert len(response.json()["result"]["questions"]) == 10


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


def test_ai_tool_tabs_expose_document_attachments():
    with TestClient(app) as client:
        page = client.get("/").text
        script = client.get("/static/tool-actions.js").text

        assert 'id="assistantTabs"' in page
        assert 'id="toolPanels"' in page
        assert 'id="assistantCourse"' in page
        assert '/static/tool-actions.js' in page
        assert 'type="file" multiple accept=' in script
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
        assert "loadMaterials" in script
        assert 'id="materialsPage"' in page and "Learning materials" in page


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


def test_advisor_can_save_explainable_risk_only_for_assigned_student(monkeypatch):
    from app.routers import advisors as advisor_router

    async def fake_prediction(_slug, payload):
        assert payload["features"]["units_approved"] == 1
        return ({
            "risk_probability": 0.82,
            "risk_level": "high",
            "warning_triggered": True,
            "decision_threshold": 0.53,
            "base_probability": 0.51,
            "top_factors": [{"feature": "units_approved", "label": "First-semester approved units", "value": 1.0, "shap_value": 2.1, "direction": "increases_risk", "explanation": "Low completion raised the estimate; this is not a cause."}],
            "requires_advisor_review": True,
            "model_version": "test-dropout-1",
        }, 12, "service")

    monkeypatch.setattr(advisor_router, "run_tool", fake_prediction)
    with TestClient(app) as client:
        admin = {"Authorization": f"Bearer {login(client, 'admin')}"}
        advisor_headers = {"Authorization": f"Bearer {login(client, 'advisor')}"}
        student_headers = {"Authorization": f"Bearer {login(client, 'student')}"}
        student_id = client.get("/api/users?role=student", headers=admin).json()[0]["id"]
        response = client.post(f"/api/advisors/students/{student_id}/risk-assessments", headers=advisor_headers, json={"features": {"units_enrolled": 6, "units_evaluated": 4, "units_approved": 1, "average_grade": 8}})
        assert response.status_code == 201, response.text
        assert response.json()["risk_probability"] == 0.82
        analytics = client.get("/api/analytics/students", headers=advisor_headers).json()["students"][0]
        assert analytics["risk"] == 0.82
        assert analytics["top_factors"][0]["feature"] == "units_approved"
        denied = client.post(f"/api/advisors/students/{student_id}/risk-assessments", headers=student_headers, json={"features": {"units_approved": 1}})
        assert denied.status_code == 403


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


def test_hot_path_queries_remain_constant_as_records_grow():
    from sqlalchemy import event

    statements = []

    def record_query(*args):
        statements.append(args[2])

    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        advisor = {"Authorization": f"Bearer {login(client, 'advisor')}"}
        event.listen(engine, "before_cursor_execute", record_query)
        try:
            statements.clear()
            assert client.get("/api/courses", headers=teacher).status_code == 200
            assert len(statements) <= 3

            statements.clear()
            assert client.get("/api/analytics/students", headers=advisor).status_code == 200
            assert len(statements) <= 2
        finally:
            event.remove(engine, "before_cursor_execute", record_query)


def test_service_failure_degrades_to_safe_local_result(monkeypatch):
    from types import SimpleNamespace

    from app import model_gateway

    monkeypatch.setattr(model_gateway, "settings", SimpleNamespace(model_mode="service"))
    monkeypatch.setenv("QUIZ_SERVICE_URL", "http://127.0.0.1:1")
    result, _latency, source = asyncio.run(model_gateway.run_tool("quiz-generator", {"topic": "resilience"}))
    assert source == "degraded-baseline"
    assert result["degraded"] is True


def test_remaining_modules_are_integrated_with_student_consent_and_persistence():
    with TestClient(app) as client:
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        course_id = client.get("/api/courses", headers=student).json()[0]["id"]
        client.post(
            f"/api/courses/{course_id}/materials", headers=teacher,
            files={"file": ("rag.txt", b"Backpropagation uses the chain rule to calculate gradients through neural network layers.", "text/plain")},
        )

        path = client.post(f"/api/tools/path-recommender/run", headers=student, json={"course_id": course_id, "input": {"topic": "neural networks"}})
        assert path.status_code == 200, path.text
        assert path.json()["result"]["model_version"] == "collaborative-path-1.0.0"

        tutor = client.post(f"/api/tools/tutoring-chatbot/run", headers=student, json={"course_id": course_id, "input": {"question": "How are gradients calculated?"}})
        assert tutor.status_code == 200, tutor.text
        assert tutor.json()["result"]["grounded"] is True

        adaptive = client.post(f"/api/tools/adaptive-difficulty/run", headers=student, json={"course_id": course_id, "input": {"concept": "Backpropagation"}})
        assert adaptive.status_code == 200, adaptive.text
        assert adaptive.json()["result"]["next_item"] is None
        assert adaptive.json()["result"]["response_count"] == 0
        # Answering a generated quiz question records it (interactive practice in the UI).
        answered = client.post("/api/tools/adaptive-difficulty/run", headers=student, json={"course_id": course_id, "input": {
            "concept": "Backpropagation", "item_id": "q1", "item_difficulty": 0.5, "answer_correct": True}})
        assert answered.status_code == 200, answered.text
        assert answered.json()["result"]["response_count"] == 1
        again = client.post("/api/tools/adaptive-difficulty/run", headers=student, json={"course_id": course_id, "input": {
            "concept": "Backpropagation", "item_id": "q2", "item_difficulty": 1.0, "answer_correct": False}})
        assert again.json()["result"]["response_count"] == 2
        institutional = client.get("/api/analytics/institutional", headers=teacher)
        assert institutional.status_code == 200, institutional.text
        assert institutional.json()["course_count"] >= 1

        denied = client.post(f"/api/tools/engagement-detector/run", headers=student, json={"course_id": course_id, "input": {"signals": {"active_seconds": 30}}})
        assert denied.status_code == 403
        assert client.put("/api/dashboard/engagement-consent?enabled=true", headers=student).status_code == 200
        engagement = client.post(f"/api/tools/engagement-detector/run", headers=student, json={"course_id": course_id, "input": {"image_base64": "not-persisted", "signals": {"active_seconds": 30}}})
        assert engagement.status_code == 200, engagement.text
        assert engagement.json()["result"]["image_retained"] is False

        from app.database import SessionLocal
        from app.models import AIJob
        with SessionLocal() as db:
            job = db.get(AIJob, engagement.json()["job_id"])
            assert "image_base64" not in job.input_data
            assert job.input_data["snapshot_provided"] is True


def test_originality_submission_text_is_not_persisted(monkeypatch):
    from app.database import SessionLocal
    from app.models import AIJob
    from app.routers import tools as tools_router

    async def fake_originality(_slug, payload):
        assert "unique private student wording" in payload["text"]
        assert any(document["name"].startswith("Course material:") for document in payload["documents"])
        return ({
            "submission_name": "Pasted submission", "matched_text_percent": 0, "highest_source_similarity": 0,
            "matches": [], "reference_count": 0, "ai_likelihood": 0.2, "ai_assessment": "low",
            "ai_text_too_short": False, "verdict": "insufficient_references", "notice": "Screening only.",
            "requires_teacher_review": True, "final_authority": "teacher", "model_version": "test-originality-1",
        }, 9, "service")

    monkeypatch.setattr(tools_router, "run_tool", fake_originality)
    with TestClient(app) as client:
        teacher = {"Authorization": f"Bearer {login(client, 'teacher')}"}
        course_id = client.get("/api/courses", headers=teacher).json()[0]["id"]
        material = client.post(f"/api/courses/{course_id}/materials", headers=teacher, files={"file": ("integrity-reference.txt", b"A sufficiently long integrity reference passage about neural networks and gradient computation for automatic course comparison.", "text/plain")})
        assert material.status_code == 201, material.text
        response = client.post("/api/tools/plagiarism-detector/run", headers=teacher, json={"course_id": course_id, "input": {"text": "unique private student wording for the originality privacy test"}})
        assert response.status_code == 200, response.text
        job_id = response.json()["job_id"]
    with SessionLocal() as db:
        stored = db.get(AIJob, job_id).input_data
        assert "text" not in stored
        assert stored["text_characters"] > 0
        assert len(stored["text_sha256"]) == 64


def test_topic_only_quiz_baseline_does_not_return_repetitive_fake_questions():
    from app import model_gateway

    result, _latency, source = asyncio.run(
        model_gateway.run_tool(
            "quiz-generator",
            {"topic": "make 10 mcq questions on ai models", "question_count": 10, "question_types": ["mcq"]},
        )
    )

    assert source == "baseline"
    assert result["questions"] == []
    assert "GPU" in result["notice"]


def test_desktop_discovers_the_local_gpu_sidecar_runtime(tmp_path):
    from desktop import discover_gpu_runtime

    python = tmp_path / ".venv" / "Scripts" / "python.exe"
    model_config = tmp_path / "data" / "models" / "Qwen3-4B" / "config.json"
    server = tmp_path / "ai_services" / "phase1_server.py"
    for path in (python, model_config, server):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    runtime = discover_gpu_runtime(tmp_path)

    assert runtime is not None
    assert runtime.python == python
    assert runtime.model_dir == model_config.parent


def test_desktop_defaults_to_personal_ollama_settings_without_starting_qwen_sidecar(monkeypatch):
    from desktop import configure_local_models, start_packaged_gpu_sidecar

    names = ("IALP_LOCAL_TEXT_MODEL", "IALP_VISION_MODEL", "IALP_PERSONAL_MODE", "IALP_DEFAULT_TEXT_MODEL", "IALP_AUTO_GPU")
    previous = {name: os.environ.get(name) for name in names}
    try:
        for name in names:
            monkeypatch.delenv(name, raising=False)
        configure_local_models()
        assert "IALP_LOCAL_TEXT_MODEL" not in os.environ
        assert os.environ["IALP_DEFAULT_TEXT_MODEL"] == "qwen3.5:4b"
        assert os.environ["IALP_PERSONAL_MODE"] == "1"
        assert os.environ["IALP_VISION_MODEL"] == "qwen3.5:4b"
        assert start_packaged_gpu_sidecar() is None
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def test_llm_preferences_require_login_and_are_account_scoped():
    with TestClient(app) as client:
        assert client.get("/api/llm/settings").status_code == 401
        admin = {"Authorization": f"Bearer {login(client, 'admin')}"}
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        response = client.get("/api/llm/settings", headers=admin)
        assert response.status_code == 200
        assert response.json()["provider"] == "qwen"
        assert client.put("/api/llm/settings", headers=admin, json={"provider": "unknown", "model": "x"}).status_code == 422
        assert client.put("/api/llm/settings", headers=admin, json={"provider": "qwen", "model": ""}).status_code == 200
        assert client.get("/api/llm/settings", headers=student).json()["provider"] == "qwen"


def test_hardwired_local_model_cannot_be_changed_in_settings(monkeypatch):
    monkeypatch.setenv("IALP_LOCAL_TEXT_MODEL", "qwen3.5:9b")
    with TestClient(app) as client:
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        response = client.get("/api/llm/settings", headers=student)
        assert response.json() == {"provider": "ollama", "model": "qwen3.5:9b", "locked": True}
        changed = client.put("/api/llm/settings", headers=student, json={"provider": "qwen", "model": ""})
        assert changed.status_code == 409


def test_ollama_selection_is_persisted_and_does_not_change_another_user(monkeypatch):
    from app.routers import llm_settings

    async def models():
        return ["custom:latest"]

    monkeypatch.setattr(llm_settings, "installed_models", models)
    with TestClient(app) as client:
        admin = {"Authorization": f"Bearer {login(client, 'admin')}"}
        student = {"Authorization": f"Bearer {login(client, 'student')}"}
        try:
            assert client.get("/api/llm/models", headers=admin).json()["models"] == ["custom:latest"]
            assert client.put("/api/llm/settings", headers=admin, json={"provider": "ollama", "model": "missing"}).status_code == 400
            response = client.put("/api/llm/settings", headers=admin, json={"provider": "ollama", "model": "custom:latest"})
            assert response.status_code == 200
            again = {"Authorization": f"Bearer {login(client, 'admin')}"}
            assert client.get("/api/llm/settings", headers=again).json() == {"provider": "ollama", "model": "custom:latest", "locked": False}
            assert client.get("/api/llm/settings", headers=student).json()["provider"] == "qwen"
        finally:
            client.put("/api/llm/settings", headers=admin, json={"provider": "qwen"})


def test_gpu_activation_refreshes_preloaded_application_settings(tmp_path, monkeypatch):
    from app.config import settings
    from desktop import GPURuntime, configure_gpu_service

    previous_mode = settings.model_mode
    for name in (
        "IALP_AI_BACKEND", "IALP_AI_DEVICE", "IALP_AI_REQUIRE_CUDA", "IALP_AI_MODEL_ID",
        "IALP_MODEL_MODE", "QUIZ_SERVICE_URL", "GRADING_SERVICE_URL", "SUMMARY_SERVICE_URL",
    ):
        monkeypatch.setenv(name, os.environ.get(name, ""))
    object.__setattr__(settings, "model_mode", "mock")
    try:
        configure_gpu_service(GPURuntime(tmp_path, tmp_path / "python.exe", tmp_path / "Qwen3-4B"))
        assert settings.model_mode == "service"
    finally:
        object.__setattr__(settings, "model_mode", previous_mode)


def test_repeated_failed_login_is_rate_limited():
    with TestClient(app) as client:
        responses = [client.post("/api/auth/login", json={"email": "brute-force@example.com", "password": "WrongPassword123!"}) for _ in range(6)]
        assert responses[-1].status_code == 429
        assert responses[-1].headers["retry-after"]
