from __future__ import annotations

from sqlalchemy import select

from .database import Base, SessionLocal, engine
from .models import Course, Enrollment, Role, StudentProfile, User
from .security import hash_password
from .migrations import upgrade_schema


def initialize_database() -> None:
    Base.metadata.create_all(engine)
    upgrade_schema()
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)):
            return
        admin = User(email="admin@ialp.local", full_name="System Administrator", password_hash=hash_password("Admin123!"), role=Role.ADMIN)
        teacher = User(email="teacher@ialp.local", full_name="Dr. Mona Farouk", password_hash=hash_password("Teacher123!"), role=Role.TEACHER)
        student = User(email="student@ialp.local", full_name="Demo Student", password_hash=hash_password("Student123!"), role=Role.STUDENT, created_by=teacher)
        db.add_all([admin, teacher, student])
        db.flush()
        course = Course(code="CSE-IALP", title="Intelligent Adaptive Learning", description="Demo course workspace", teacher_id=teacher.id)
        db.add(course)
        db.flush()
        db.add_all([Enrollment(course_id=course.id, student_id=student.id), StudentProfile(student_id=student.id, knowledge_state={"Foundations": 0.62}, dropout_risk=0.18, engagement_index=0.81)])
        db.commit()
