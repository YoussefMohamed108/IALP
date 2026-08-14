from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from ..access import require_course_access
from ..dependencies import CurrentUser, DB, require_roles
from ..models import AcademicActivity, AdvisorAssignment, AuditLog, Course, Enrollment, Role, User
from ..schemas import ActivityCreate


router = APIRouter(prefix="/api/activities", tags=["coursework"])


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def activity_out(activity: AcademicActivity) -> dict:
    due_at = _aware(activity.due_at)
    now = datetime.now(timezone.utc)
    if not activity.is_published:
        deadline_status = "draft"
    elif due_at < now:
        deadline_status = "overdue"
    elif due_at <= now + timedelta(hours=48):
        deadline_status = "due_soon"
    else:
        deadline_status = "upcoming"
    return {
        "id": activity.id,
        "course_id": activity.course_id,
        "course_code": activity.course.code,
        "course_title": activity.course.title,
        "kind": activity.kind.value,
        "title": activity.title,
        "description": activity.description,
        "due_at": due_at,
        "max_points": activity.max_points,
        "is_published": activity.is_published,
        "status": deadline_status,
        "created_by": activity.created_by.full_name,
    }


@router.get("")
def list_activities(user: CurrentUser, db: DB, course_id: int | None = None):
    query = select(AcademicActivity).options(joinedload(AcademicActivity.course), joinedload(AcademicActivity.created_by)).where(AcademicActivity.is_archived.is_(False))
    if course_id is not None:
        require_course_access(course_id, user, db)
        query = query.where(AcademicActivity.course_id == course_id)
    if user.role == Role.TEACHER:
        query = query.join(Course, AcademicActivity.course_id == Course.id).where(Course.teacher_id == user.id)
    elif user.role == Role.STUDENT:
        query = query.join(Enrollment, AcademicActivity.course_id == Enrollment.course_id).where(Enrollment.student_id == user.id, AcademicActivity.is_published.is_(True))
    elif user.role == Role.ADVISOR:
        query = query.join(Enrollment, AcademicActivity.course_id == Enrollment.course_id).join(AdvisorAssignment, AdvisorAssignment.student_id == Enrollment.student_id).where(AdvisorAssignment.advisor_id == user.id, AcademicActivity.is_published.is_(True))
    query = query.order_by(AcademicActivity.due_at.asc())
    return [activity_out(activity) for activity in db.scalars(query).unique()]


@router.post("", status_code=201)
def create_activity(payload: ActivityCreate, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    require_course_access(payload.course_id, actor, db, manage=True)
    activity = AcademicActivity(
        course_id=payload.course_id,
        created_by_id=actor.id,
        kind=payload.kind,
        title=payload.title.strip(),
        description=payload.description.strip(),
        due_at=payload.due_at.astimezone(timezone.utc),
        max_points=payload.max_points,
        is_published=payload.is_published,
    )
    db.add(activity)
    db.flush()
    db.add(AuditLog(actor_id=actor.id, action="activity.create", target_type="academic_activity", target_id=str(activity.id), details={"course_id": activity.course_id, "kind": activity.kind.value, "due_at": activity.due_at.isoformat(), "is_published": activity.is_published}))
    db.commit()
    db.refresh(activity)
    return activity_out(activity)


@router.delete("/{activity_id}", status_code=204)
def archive_activity(activity_id: int, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    activity = db.get(AcademicActivity, activity_id)
    if not activity or activity.is_archived:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Coursework item not found")
    require_course_access(activity.course_id, actor, db, manage=True)
    activity.is_archived = True
    db.add(AuditLog(actor_id=actor.id, action="activity.archive", target_type="academic_activity", target_id=str(activity.id), details={"course_id": activity.course_id}))
    db.commit()
