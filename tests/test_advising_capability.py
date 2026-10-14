from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.database import SessionLocal
from app.models import User, Role, Course, Enrollment, AdvisorAssignment, StudentProfile


def test_lecturer_advising_is_a_permission_not_an_account_role():
    with TestClient(app) as client:
        login = client.post("/api/auth/login", json={"email": "admin@ialp.local", "password": "Admin123!"}).json()
        auth = {"Authorization": "Bearer " + login["token"]}
        lecturer = client.post("/api/users", headers=auth, json={"email": "advising-lecturer@example.com",
            "full_name": "Advising Lecturer", "password": "Lecturer-test-123!", "role": "teacher", "is_advisor": True})
        assert lecturer.status_code == 201
        assert lecturer.json().get("can_advise") is True
        assert lecturer.json()["role"] == "teacher"
        with SessionLocal() as db:
            student = db.scalar(select(User).where(User.role == Role.STUDENT))
            student_id = student.id
        assignment = client.post("/api/advisors/assignments", headers=auth,
            json={"advisor_id": lecturer.json()["id"], "student_id": student_id})
        assert assignment.status_code == 201
        signed = client.post("/api/auth/login", json={"email": "advising-lecturer@example.com", "password": "Lecturer-test-123!"}).json()
        tools = client.get("/api/tools", headers={"Authorization": "Bearer " + signed["token"]}).json()
        assert any(tool["slug"] == "dropout-predictor" for tool in tools)


def test_student_cannot_be_given_advising_privilege():
    with TestClient(app) as client:
        login = client.post("/api/auth/login", json={"email": "admin@ialp.local", "password": "Admin123!"}).json()
        result = client.post("/api/users", headers={"Authorization": "Bearer " + login["token"]},
            json={"email": "bad-advisor@example.com", "full_name": "Student", "password": "Student-test-123!",
                  "role": "student", "is_advisor": True})
        assert result.status_code == 422


def test_advising_lecturer_keeps_course_students_but_sees_risk_only_for_advisees():
    with TestClient(app) as client:
        with SessionLocal() as db:
            lecturer = db.scalar(select(User).where(User.email == "teacher@ialp.local"))
            old_permission = lecturer.is_advisor
            lecturer.is_advisor = True
            course = db.scalar(select(Course).where(Course.teacher_id == lecturer.id))
            advised = User(email="scope-advised@example.com", full_name="Assigned advisee", password_hash="not-for-login", role=Role.STUDENT)
            taught = User(email="scope-taught@example.com", full_name="Course student", password_hash="not-for-login", role=Role.STUDENT)
            db.add_all([advised, taught]); db.flush()
            db.add_all([StudentProfile(student_id=advised.id, dropout_risk=.7), StudentProfile(student_id=taught.id, dropout_risk=.8),
                        AdvisorAssignment(advisor_id=lecturer.id, student_id=advised.id, assigned_by_id=lecturer.id),
                        Enrollment(course_id=course.id, student_id=taught.id)])
            db.commit()
            advised_id, taught_id, lecturer_id = advised.id, taught.id, lecturer.id
        try:
            login = client.post("/api/auth/login", json={"email":"teacher@ialp.local", "password":"Teacher123!"}).json()
            result = client.get("/api/analytics/students", headers={"Authorization":"Bearer " + login["token"]}).json()
            rows = {row["student_id"]:row for row in result["students"]}
            assert advised_id in rows and taught_id in rows
            assert rows[advised_id]["can_assess"] is True
            assert rows[taught_id]["can_assess"] is False and rows[taught_id]["risk"] is None
        finally:
            with SessionLocal() as db:
                db.get(User, lecturer_id).is_advisor = old_permission
                db.commit()
