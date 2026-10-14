from __future__ import annotations

import os
from sqlalchemy import select

from .config import settings
from .database import Base, SessionLocal, engine
from .models import AdvisorAssignment, Course, Enrollment, Role, StudentProfile, User
from .security import hash_password, verify_password
from .migrations import upgrade_schema


WEB_DEMO_ROLES = {f"{role.value}@ialp.local": role for role in Role}


def _seed_web_demo(db):
    users = {}
    for email, role in WEB_DEMO_ROLES.items():
        user = db.scalar(select(User).where(User.email == email))
        if user and user.role != role:
            raise RuntimeError(f"Demo account {email} conflicts with a different role; refusing to change it.")
        if not user:
            user = User(email=email, full_name=f"Demo {role.value.title()}", role=role,
                        password_hash=hash_password(f"{role.value.title()}123!"))
            db.add(user)
        user.is_active = True
        users[role] = user
    db.flush()
    course = db.scalar(select(Course).where(Course.code == "WEB-DEMO"))
    if not course:
        course = Course(code="WEB-DEMO", title="IALP Demo Course", teacher_id=users[Role.TEACHER].id,
                        description="Testing-only course for demo roles and AI study tools. Upload test material here.")
        db.add(course)
        db.flush()
    student_id = users[Role.STUDENT].id
    if not db.scalar(select(Enrollment).where(Enrollment.course_id == course.id, Enrollment.student_id == student_id)):
        db.add(Enrollment(course_id=course.id, student_id=student_id))
    if not db.get(StudentProfile, student_id):
        db.add(StudentProfile(student_id=student_id))
    if not db.scalar(select(AdvisorAssignment).where(AdvisorAssignment.advisor_id == users[Role.ADVISOR].id,
                                                    AdvisorAssignment.student_id == student_id)):
        db.add(AdvisorAssignment(advisor_id=users[Role.ADVISOR].id, student_id=student_id,
                                 assigned_by_id=users[Role.ADMIN].id))
    db.commit()


def initialize_database() -> None:
    _initialize_database()
    from .cloud_ai import personal_mode
    if personal_mode():
        with SessionLocal() as db:
            for user in db.scalars(select(User).where(User.role == Role.ADVISOR)):
                user.role, user.is_advisor = Role.TEACHER, True
            db.commit()


def _initialize_database() -> None:
    Base.metadata.create_all(engine)
    upgrade_schema()
    with SessionLocal() as db:
        existing_users = list(db.scalars(select(User)))
        if settings.public_mode:
            demo_enabled = os.getenv("IALP_DEMO_ACCESS", "0") == "1"
            if not demo_enabled:
                for user in existing_users:
                    if user.email in WEB_DEMO_ROLES and user.role == WEB_DEMO_ROLES[user.email]:
                        user.is_active = False
                db.commit()
            # Published test presets are allowed only with explicit demo opt-in.
            defaults = ("Admin123!", "Teacher123!", "Student123!", "Advisor123!")
            if any(user.is_active and any(verify_password(value, user.password_hash) for value in defaults)
                   and not (demo_enabled and WEB_DEMO_ROLES.get(user.email) == user.role)
                   for user in existing_users):
                raise RuntimeError("Public mode refuses active accounts with demo passwords. Use a separate web database.")
            if not existing_users:
                password = os.getenv("IALP_BOOTSTRAP_PASSWORD", "")
                if len(password) < 20 or password in defaults:
                    raise RuntimeError("Public mode requires a strong IALP_BOOTSTRAP_PASSWORD of at least 20 characters.")
                db.add(User(email=os.getenv("IALP_BOOTSTRAP_EMAIL", "owner@ialp.local"),
                            full_name="IALP Website Administrator", password_hash=hash_password(password), role=Role.ADMIN))
                db.commit()
            if demo_enabled:
                _seed_web_demo(db)
            return
        if existing_users:
            # Upgrade databases created by earlier demo builds, which seeded no
            # advisor and therefore left the assignment dropdown empty. Never
            # add a demo account to an unrelated/institutional user database.
            demo_emails = {"admin@ialp.local", "teacher@ialp.local", "student@ialp.local"}
            existing_emails = {user.email for user in existing_users}
            has_advisor = any(user.can_advise for user in existing_users)
            if demo_emails.issubset(existing_emails) and not has_advisor:
                admin_id = next(user.id for user in existing_users if user.email == "admin@ialp.local")
                db.add(User(email="advisor@ialp.local", full_name="Demo Academic Advisor", password_hash=hash_password("Advisor123!"), role=Role.ADVISOR, created_by_id=admin_id))
                db.commit()
            return
        admin = User(email="admin@ialp.local", full_name="System Administrator", password_hash=hash_password("Admin123!"), role=Role.ADMIN)
        teacher = User(email="teacher@ialp.local", full_name="Dr. Mona Farouk", password_hash=hash_password("Teacher123!"), role=Role.TEACHER)
        student = User(email="student@ialp.local", full_name="Demo Student", password_hash=hash_password("Student123!"), role=Role.STUDENT, created_by=teacher)
        advisor = User(email="advisor@ialp.local", full_name="Demo Academic Advisor", password_hash=hash_password("Advisor123!"), role=Role.ADVISOR, created_by=admin)
        db.add_all([admin, teacher, student, advisor])
        db.flush()
        course = Course(code="CSE-IALP", title="Intelligent Adaptive Learning", description="Demo course workspace", teacher_id=teacher.id)
        db.add(course)
        db.flush()
        db.add_all([Enrollment(course_id=course.id, student_id=student.id), StudentProfile(student_id=student.id, knowledge_state={"Foundations": 0.62}, dropout_risk=0.18, engagement_index=0.81)])
        db.commit()
