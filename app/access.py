from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select

from .models import AdvisorAssignment, Course, Enrollment, Role, User


def require_course_access(course_id: int, user: User, db, *, manage: bool = False) -> Course:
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
    if not manage and user.role == Role.ADVISOR:
        assigned_enrollment = db.scalar(
            select(Enrollment.id)
            .join(AdvisorAssignment, AdvisorAssignment.student_id == Enrollment.student_id)
            .where(Enrollment.course_id == course_id, AdvisorAssignment.advisor_id == user.id)
        )
        if assigned_enrollment:
            return course
    raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this course")
