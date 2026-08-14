from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select

from ..dependencies import DB, require_roles
from ..models import AdvisorAssignment, Course, Enrollment, Role, StudentProfile, User


router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/students")
def student_analytics(db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER, Role.ADVISOR))):
    query = select(User, StudentProfile).outerjoin(StudentProfile, StudentProfile.student_id == User.id).where(User.role == Role.STUDENT, User.is_active.is_(True))
    if actor.role == Role.TEACHER:
        query = query.join(Enrollment, Enrollment.student_id == User.id).join(Course, Course.id == Enrollment.course_id).where(Course.teacher_id == actor.id)
    elif actor.role == Role.ADVISOR:
        query = query.join(AdvisorAssignment, AdvisorAssignment.student_id == User.id).where(AdvisorAssignment.advisor_id == actor.id)
    rows = db.execute(query).all()
    unique = {student.id: (student, profile) for student, profile in rows}
    result = []
    for student, profile in unique.values():
        risk = float(profile.dropout_risk) if profile and actor.role == Role.ADVISOR else None
        engagement = float(profile.engagement_index) if profile else 1.0
        risk_level = "restricted" if risk is None else "high" if risk >= 0.65 else "medium" if risk >= 0.35 else "low"
        result.append({"student_id": student.id, "name": student.full_name, "email": student.email, "risk": round(risk, 3) if risk is not None else None, "risk_level": risk_level, "engagement": round(engagement, 3), "knowledge_state": (profile.knowledge_state or {}) if profile else {}})
    result.sort(key=lambda item: item["risk"] if item["risk"] is not None else -1, reverse=True)
    visible_risks = [item["risk"] for item in result if item["risk"] is not None]
    return {"students": result, "summary": {"total": len(result), "high_risk": sum(item["risk_level"] == "high" for item in result), "average_risk": round(sum(visible_risks) / len(visible_risks), 3) if visible_risks else None}}
