from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..dependencies import CurrentUser, DB, require_roles
from ..models import AdvisorAssignment, AuditLog, Course, Enrollment, Role, StudentProfile, User
from ..schemas import CourseCreate, CourseUpdate, EnrollmentCreate


router = APIRouter(prefix="/api/courses", tags=["courses"])


def course_out(course: Course, count: int = 0) -> dict:
    return {"id": course.id, "code": course.code, "title": course.title, "description": course.description, "teacher_id": course.teacher_id, "teacher_name": course.teacher.full_name if course.teacher else "", "student_count": count, "is_active": course.is_active}


@router.get("")
def list_courses(user: CurrentUser, db: DB):
    query = select(Course).options(selectinload(Course.teacher)).order_by(Course.code)
    if user.role == Role.TEACHER:
        query = query.where(Course.teacher_id == user.id)
    elif user.role == Role.STUDENT:
        query = query.join(Enrollment).where(Enrollment.student_id == user.id)
    elif user.role == Role.ADVISOR:
        query = query.join(Enrollment).join(AdvisorAssignment, AdvisorAssignment.student_id == Enrollment.student_id).where(AdvisorAssignment.advisor_id == user.id).distinct()
    courses = list(db.scalars(query))
    counts = {c.id: len(list(db.scalars(select(Enrollment).where(Enrollment.course_id == c.id)))) for c in courses}
    return [course_out(c, counts[c.id]) for c in courses]


@router.post("", status_code=201)
def create_course(payload: CourseCreate, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    teacher_id = payload.teacher_id if actor.role == Role.ADMIN and payload.teacher_id else actor.id
    teacher = db.get(User, teacher_id)
    if not teacher or teacher.role != Role.TEACHER:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A valid teacher is required")
    if db.scalar(select(Course).where(Course.code == payload.code.upper())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Course code already exists")
    course = Course(code=payload.code.upper(), title=payload.title.strip(), description=payload.description.strip(), teacher_id=teacher_id)
    db.add(course)
    db.flush()
    db.add(AuditLog(actor_id=actor.id, action="course.create", target_type="course", target_id=str(course.id)))
    db.commit()
    db.refresh(course)
    return course_out(course)


@router.post("/{course_id}/students", status_code=201)
def enroll_student(course_id: int, payload: EnrollmentCreate, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    course = db.get(Course, course_id)
    student = db.get(User, payload.student_id)
    if not course or not student or student.role != Role.STUDENT:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course or student not found")
    if actor.role == Role.TEACHER and course.teacher_id != actor.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can manage your courses only")
    if db.scalar(select(Enrollment).where(Enrollment.course_id == course_id, Enrollment.student_id == student.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Student is already enrolled")
    db.add(Enrollment(course_id=course_id, student_id=student.id))
    if not db.get(StudentProfile, student.id):
        db.add(StudentProfile(student_id=student.id))
    db.add(AuditLog(actor_id=actor.id, action="course.enroll", target_type="course", target_id=str(course.id), details={"student_id": student.id}))
    db.commit()
    return {"message": "Student enrolled"}


@router.get("/{course_id}/students")
def list_students(course_id: int, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course not found")
    if actor.role == Role.TEACHER and course.teacher_id != actor.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can manage your courses only")
    students = db.scalars(select(User).join(Enrollment, Enrollment.student_id == User.id).where(Enrollment.course_id == course_id).order_by(User.full_name))
    return [{"id": student.id, "full_name": student.full_name, "email": student.email, "is_active": student.is_active} for student in students]


@router.delete("/{course_id}/students/{student_id}", status_code=204)
def remove_student(course_id: int, student_id: int, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course not found")
    if actor.role == Role.TEACHER and course.teacher_id != actor.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can manage your courses only")
    enrollment = db.scalar(select(Enrollment).where(Enrollment.course_id == course_id, Enrollment.student_id == student_id))
    if not enrollment:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Enrollment not found")
    db.delete(enrollment)
    db.add(AuditLog(actor_id=actor.id, action="course.unenroll", target_type="course", target_id=str(course_id), details={"student_id": student_id}))
    db.commit()


@router.patch("/{course_id}")
def update_course(course_id: int, payload: CourseUpdate, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course not found")
    if actor.role == Role.TEACHER and course.teacher_id != actor.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can manage your courses only")
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(course, field, value.strip() if isinstance(value, str) else value)
    db.add(AuditLog(actor_id=actor.id, action="course.update", target_type="course", target_id=str(course_id), details=changes))
    db.commit()
    db.refresh(course)
    return course_out(course)
