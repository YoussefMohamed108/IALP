from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import func, select

from ..dependencies import CurrentUser, DB
from ..model_gateway import TOOLS
from ..models import AIJob, AdvisorAssignment, Course, Enrollment, Role, StudentProfile, User, AssistantConversation, ContentDocument, StudyResourceVisit


router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/study")
def study_dashboard(user: CurrentUser, db: DB):
    courses = select(Course.id).where(Course.is_active.is_(True))
    if user.role == Role.STUDENT:
        courses = courses.where(Course.id.in_(select(Enrollment.course_id).where(Enrollment.student_id == user.id)))
    elif user.role == Role.TEACHER:
        courses = courses.where(Course.teacher_id == user.id)
    elif user.role != Role.ADMIN:
        return {"recent_lectures": [], "conversations": []}
    rows = db.execute(select(ContentDocument, StudyResourceVisit.visited_at).join(StudyResourceVisit,
        StudyResourceVisit.document_id == ContentDocument.id).where(StudyResourceVisit.user_id == user.id,
        ContentDocument.course_id.in_(courses), ContentDocument.is_visible.is_(True)).order_by(StudyResourceVisit.visited_at.desc()).limit(4)).all()
    chats = db.scalars(select(AssistantConversation).where(AssistantConversation.user_id == user.id,
        AssistantConversation.course_id.in_(courses)).order_by(AssistantConversation.updated_at.desc()).limit(3))
    return {"recent_lectures": [{"id": item.id, "course_id": item.course_id, "name": item.original_name,
                                "visited_at": visited.isoformat()} for item, visited in rows],
            "conversations": [{"id": item.id, "course_id": item.course_id, "title": item.title} for item in chats]}


@router.get("")
def dashboard(user: CurrentUser, db: DB):
    tool_count = sum(user.role in tool.roles for tool in TOOLS)
    recent = list(db.scalars(select(AIJob).where(AIJob.requested_by_id == user.id).order_by(AIJob.created_at.desc()).limit(5)))
    base = {"role": user.role.value, "tool_count": tool_count, "recent_jobs": [{"id": j.id, "module": j.module, "status": j.status, "latency_ms": j.latency_ms, "created_at": j.created_at} for j in recent]}
    if user.role == Role.ADMIN:
        users, teachers, students, courses = db.execute(
            select(
                func.count(User.id),
                func.count(User.id).filter(User.role == Role.TEACHER),
                func.count(User.id).filter(User.role == Role.STUDENT),
                select(func.count(Course.id)).scalar_subquery(),
            )
        ).one()
        base["metrics"] = {"users": users, "teachers": teachers, "students": students, "courses": courses}
    elif user.role == Role.TEACHER:
        course_ids = select(Course.id).where(Course.teacher_id == user.id)
        courses, students, ai_jobs = db.execute(
            select(
                select(func.count(Course.id)).where(Course.teacher_id == user.id).scalar_subquery(),
                select(func.count(func.distinct(Enrollment.student_id))).where(Enrollment.course_id.in_(course_ids)).scalar_subquery(),
                select(func.count(AIJob.id)).where(AIJob.requested_by_id == user.id).scalar_subquery(),
            )
        ).one()
        base["metrics"] = {"courses": courses, "students": students, "ai_jobs": ai_jobs, "tools": tool_count}
    elif user.role == Role.ADVISOR:
        base["metrics"] = {"assigned_students": db.scalar(select(func.count(AdvisorAssignment.id)).where(AdvisorAssignment.advisor_id == user.id)) or 0, "tools": tool_count}
    else:
        profile = db.get(StudentProfile, user.id)
        base["metrics"] = {"courses": db.scalar(select(func.count(Enrollment.id)).where(Enrollment.student_id == user.id)) or 0, "knowledge": round(sum((profile.knowledge_state or {}).values()) / max(len(profile.knowledge_state or {}), 1) * 100) if profile else 0, "engagement": round((profile.engagement_index if profile else 0) * 100), "tools": tool_count}
    return base


@router.put("/engagement-consent")
def update_consent(enabled: bool, user: CurrentUser, db: DB):
    if user.role != Role.STUDENT:
        return {"enabled": False, "message": "Consent applies to student accounts only"}
    profile = db.get(StudentProfile, user.id) or StudentProfile(student_id=user.id)
    profile.webcam_consent = enabled
    db.add(profile)
    db.commit()
    return {"enabled": enabled}


@router.get("/student-profile")
def student_profile(user: CurrentUser, db: DB):
    if user.role != Role.STUDENT:
        return {"available": False}
    profile = db.get(StudentProfile, user.id)
    if not profile:
        profile = StudentProfile(student_id=user.id)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return {"available": True, "knowledge_state": profile.knowledge_state or {}, "engagement_index": profile.engagement_index, "learning_style": profile.learning_style, "webcam_consent": profile.webcam_consent, "updated_at": profile.updated_at}
