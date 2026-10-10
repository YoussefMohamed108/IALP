from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import Integer, cast, func, select

from ..dependencies import DB, require_roles
from ..models import (
    AdvisorAssignment, AIJob, Course, CourseConcept, Enrollment, EngagementObservation,
    LearningInteraction, ModelFeedback, RecommendationEvent, RiskAssessment, Role, StudentConceptState,
    StudentProfile, TutorMessage, User,
)


router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/students")
def student_analytics(db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER, Role.ADVISOR))):
    filters = (User.role == Role.STUDENT, User.is_active.is_(True))
    query = select(User, StudentProfile).outerjoin(StudentProfile, StudentProfile.student_id == User.id).where(*filters)
    if actor.role == Role.TEACHER:
        query = query.join(Enrollment, Enrollment.student_id == User.id).join(Course, Course.id == Enrollment.course_id).where(Course.teacher_id == actor.id).distinct()
    if actor.role == Role.ADVISOR:
        latest_assessment_id = (
            select(RiskAssessment.id)
            .where(RiskAssessment.student_id == User.id, RiskAssessment.requested_by_id == actor.id)
            .order_by(RiskAssessment.created_at.desc(), RiskAssessment.id.desc())
            .limit(1)
            .correlate(User)
            .scalar_subquery()
        )
        query = (
            select(User, StudentProfile, RiskAssessment)
            .outerjoin(StudentProfile, StudentProfile.student_id == User.id)
            .join(AdvisorAssignment, AdvisorAssignment.student_id == User.id)
            .outerjoin(RiskAssessment, RiskAssessment.id == latest_assessment_id)
            .where(*filters, AdvisorAssignment.advisor_id == actor.id)
        )
        rows = db.execute(query).all()
    else:
        rows = [(student, profile, None) for student, profile in db.execute(query)]
    result = []
    for student, profile, latest in rows:
        risk = float(profile.dropout_risk) if profile and actor.role == Role.ADVISOR else None
        engagement = float(profile.engagement_index) if profile else 1.0
        risk_level = "restricted" if risk is None else "high" if risk >= 0.65 else "medium" if risk >= 0.35 else "low"
        result.append({"student_id": student.id, "name": student.full_name, "email": student.email, "risk": round(risk, 3) if risk is not None else None, "risk_level": risk_level, "engagement": round(engagement, 3), "knowledge_state": (profile.knowledge_state or {}) if profile else {}, "top_factors": latest.explanations if latest else [], "assessed_at": latest.created_at if latest else None, "model_version": latest.model_version if latest else None})
    result.sort(key=lambda item: item["risk"] if item["risk"] is not None else -1, reverse=True)
    visible_risks = [item["risk"] for item in result if item["risk"] is not None]
    return {"students": result, "summary": {"total": len(result), "high_risk": sum(item["risk_level"] == "high" for item in result), "average_risk": round(sum(visible_risks) / len(visible_risks), 3) if visible_risks else None}}


@router.get("/student-model")
def live_student_model(db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER, Role.STUDENT, Role.ADVISOR)), student_id: int | None = None, course_id: int | None = None):
    target_id = actor.id if actor.role == Role.STUDENT else student_id
    if target_id is None:
        return {"student_id": None, "concepts": [], "recent_interactions": []}
    if course_id is not None:
        from ..access import require_course_access
        require_course_access(course_id, actor, db)
    states = db.execute(
        select(CourseConcept.name, StudentConceptState).join(StudentConceptState, StudentConceptState.concept_id == CourseConcept.id)
        .where(StudentConceptState.student_id == target_id, *( [StudentConceptState.course_id == course_id] if course_id else [] ))
    ).all()
    interactions = list(db.scalars(
        select(LearningInteraction).where(LearningInteraction.student_id == target_id, *( [LearningInteraction.course_id == course_id] if course_id else [] ))
        .order_by(LearningInteraction.created_at.desc()).limit(20)
    ))
    return {
        "student_id": target_id,
        "concepts": [{"concept": name, "mastery": row.mastery, "ability": row.ability, "standard_error": row.standard_error, "attempts": row.attempts} for name, row in states],
        "recent_interactions": [{"module": row.module, "event": row.event_type, "concept": row.concept, "score": row.score, "created_at": row.created_at} for row in interactions],
    }


@router.get("/institutional")
def institutional_analytics(db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    course_ids = list(db.scalars(select(Course.id).where(*( [Course.teacher_id == actor.id] if actor.role == Role.TEACHER else [] ))))
    mastery_rows = db.execute(
        select(CourseConcept.name, func.avg(StudentConceptState.mastery), func.count(StudentConceptState.id))
        .join(StudentConceptState, StudentConceptState.concept_id == CourseConcept.id)
        .where(CourseConcept.course_id.in_(course_ids)).group_by(CourseConcept.name)
    ).all() if course_ids else []
    module_rows = db.execute(
        select(ModelFeedback.module, func.count(ModelFeedback.id), func.sum(cast(ModelFeedback.approved, Integer)))
        .join(AIJob, AIJob.id == ModelFeedback.job_id)
        .where(AIJob.course_id.in_(course_ids)).group_by(ModelFeedback.module)
    ).all() if course_ids else []
    variants = db.execute(
        select(RecommendationEvent.variant, func.count(RecommendationEvent.id)).where(RecommendationEvent.course_id.in_(course_ids)).group_by(RecommendationEvent.variant)
    ).all() if course_ids else []
    engagement = db.execute(
        select(func.avg(EngagementObservation.engagement_index), func.count(EngagementObservation.id)).where(EngagementObservation.course_id.in_(course_ids))
    ).one() if course_ids else (None, 0)
    return {
        "course_count": len(course_ids),
        "topic_mastery": [{"concept": name, "average_mastery": round(float(average), 4), "learners": count} for name, average, count in mastery_rows],
        "model_feedback": [{"module": module, "reviews": count, "approval_rate": round(float(approved or 0) / count, 4)} for module, count, approved in module_rows],
        "path_experiment": {variant: count for variant, count in variants},
        "engagement": {"average": round(float(engagement[0]), 4) if engagement[0] is not None else None, "observations": engagement[1], "privacy": "aggregate-only"},
    }
