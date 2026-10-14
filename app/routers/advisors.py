from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from ..dependencies import DB, require_roles, require_advising
from ..model_gateway import run_tool
from ..models import AdvisorAssignment, AuditLog, RiskAssessment, Role, StudentProfile, User
from ..schemas import AdvisorAssignmentCreate, AdvisorRiskAssessmentCreate


router = APIRouter(prefix="/api/advisors", tags=["advisors"])


@router.post("/assignments", status_code=201)
def assign_student(payload: AdvisorAssignmentCreate, db: DB, actor: User = Depends(require_roles(Role.ADMIN))):
    advisor = db.get(User, payload.advisor_id)
    student = db.get(User, payload.student_id)
    if not advisor or not advisor.can_advise or not advisor.is_active or not student or student.role != Role.STUDENT or not student.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A valid advisor and student are required")
    existing = db.scalar(select(AdvisorAssignment).where(AdvisorAssignment.advisor_id == advisor.id, AdvisorAssignment.student_id == student.id))
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "Advisor assignment already exists")
    assignment = AdvisorAssignment(advisor_id=advisor.id, student_id=student.id, assigned_by_id=actor.id)
    db.add(assignment)
    db.flush()
    db.add(AuditLog(actor_id=actor.id, action="advisor.assign", target_type="advisor_assignment", target_id=str(assignment.id), details={"advisor_id": advisor.id, "student_id": student.id}))
    db.commit()
    return {"id": assignment.id, "advisor_id": advisor.id, "student_id": student.id}


@router.post("/students/{student_id}/risk-assessments", status_code=201)
async def assess_dropout_risk(student_id: int, payload: AdvisorRiskAssessmentCreate, db: DB, actor: User = Depends(require_advising)):
    assigned = db.scalar(select(AdvisorAssignment).where(AdvisorAssignment.advisor_id == actor.id, AdvisorAssignment.student_id == student_id))
    student = db.get(User, student_id)
    if not assigned or not student or student.role != Role.STUDENT or not student.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Assigned student not found")
    feature_snapshot = payload.features.model_dump(exclude_none=True)
    result, latency, source = await run_tool("dropout-predictor", {"student_id": student_id, "features": feature_snapshot})
    if source != "service" or "risk_probability" not in result:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The dropout prediction model is not available; no risk score was saved")
    assessment = RiskAssessment(
        student_id=student_id,
        requested_by_id=actor.id,
        feature_snapshot=feature_snapshot,
        risk_probability=result["risk_probability"],
        risk_level=result["risk_level"],
        warning_triggered=result["warning_triggered"],
        explanations=result["top_factors"],
        model_version=result["model_version"],
    )
    profile = db.get(StudentProfile, student_id) or StudentProfile(student_id=student_id)
    profile.dropout_risk = result["risk_probability"]
    db.add_all([profile, assessment])
    db.flush()
    db.add(AuditLog(
        actor_id=actor.id,
        action="dropout_risk.assess",
        target_type="risk_assessment",
        target_id=str(assessment.id),
        details={"student_id": student_id, "risk_level": result["risk_level"], "warning_triggered": result["warning_triggered"], "model_version": result["model_version"], "latency_ms": latency},
    ))
    db.commit()
    return {"assessment_id": assessment.id, "source": source, "latency_ms": latency, "student": {"id": student.id, "name": student.full_name}, **result}
