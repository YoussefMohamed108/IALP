from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from ..dependencies import DB, require_roles
from ..models import AdvisorAssignment, AuditLog, Role, User
from ..schemas import AdvisorAssignmentCreate


router = APIRouter(prefix="/api/advisors", tags=["advisors"])


@router.post("/assignments", status_code=201)
def assign_student(payload: AdvisorAssignmentCreate, db: DB, actor: User = Depends(require_roles(Role.ADMIN))):
    advisor = db.get(User, payload.advisor_id)
    student = db.get(User, payload.student_id)
    if not advisor or advisor.role != Role.ADVISOR or not student or student.role != Role.STUDENT:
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
