from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select

from .models import AdvisorAssignment, Course, Enrollment, Role, User


def require_course_access(
    course_id: int, user: User, db, *, manage: bool = False,
    denied_detail: str = "You do not have access to this course",
) -> Course:
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course not found")
    if user.role == Role.ADMIN:
        return course
    if user.role == Role.TEACHER and course.teacher_id == user.id:
        return course
    if not manage and user.role == Role.STUDENT:
        enrolled = db.scalar(select(Enrollment.id).where(Enrollment.course_id == course_id, Enrollment.student_id == user.id))
        if enrolled:
            return course
    if not manage and user.can_advise:
        assigned_enrollment = db.scalar(
            select(Enrollment.id)
            .join(AdvisorAssignment, AdvisorAssignment.student_id == Enrollment.student_id)
            .where(Enrollment.course_id == course_id, AdvisorAssignment.advisor_id == user.id)
        )
        if assigned_enrollment:
            return course
    raise HTTPException(status.HTTP_403_FORBIDDEN, denied_detail)


def require_course_management(course_id: int, user: User, db) -> Course:
    """One guard for all lecturer/admin course-management endpoints."""
    return require_course_access(
        course_id, user, db, manage=True,
        denied_detail="You can manage your courses only",
    )


def visible_course_ids(user: User):
    """List scope only; does not grant management or expand advising permissions.

    Preserve the legacy local portal's role-specific listing behavior. Explicit
    course access may separately permit an assigned advising lecturer to read.
    """
    query = select(Course.id)
    if user.role == Role.ADMIN:
        return query
    if user.role == Role.TEACHER:
        return query.where(Course.teacher_id == user.id)
    if user.role == Role.STUDENT:
        accessible = select(Enrollment.course_id).where(Enrollment.student_id == user.id)
    elif user.role == Role.ADVISOR:
        accessible = (
            select(Enrollment.course_id)
            .join(AdvisorAssignment, AdvisorAssignment.student_id == Enrollment.student_id)
            .where(AdvisorAssignment.advisor_id == user.id)
        )
    else:
        return query.where(False)
    return query.where(Course.id.in_(accessible))
