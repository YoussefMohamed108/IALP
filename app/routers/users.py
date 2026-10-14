from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from ..dependencies import CurrentUser, DB, require_roles
from ..models import AdvisorAssignment, AuditLog, Enrollment, Role, StudentProfile, User
from ..schemas import UserCreate, UserOut, UserUpdate
from ..security import hash_password
from ..config import settings
from ..cloud_ai import key_owner_email, can_manage_gemini


router = APIRouter(prefix="/api/users", tags=["users"])


def _validate_public_password(password: str):
    if settings.public_mode and (len(password) < 12 or password in {"Admin123!", "Teacher123!", "Student123!", "Advisor123!"}):
        raise HTTPException(422, "Website passwords need at least 12 characters and cannot be demo passwords.")


@router.get("", response_model=list[UserOut])
def list_users(user: CurrentUser, db: DB, role: Role | None = None):
    query = select(User).order_by(User.full_name)
    if role:
        query = query.where(User.role == role)
    if user.role == Role.STUDENT:
        query = query.where(User.id == user.id)
    elif user.role == Role.TEACHER:
        student_ids = select(Enrollment.student_id).join(Enrollment.course).where(Enrollment.course.has(teacher_id=user.id))
        advising_ids = select(AdvisorAssignment.student_id).where(AdvisorAssignment.advisor_id == user.id)
        query = query.where((User.id == user.id) | (User.id.in_(student_ids)) | (User.id.in_(advising_ids) if user.can_advise else False))
    elif user.role == Role.ADVISOR:
        student_ids = select(AdvisorAssignment.student_id).where(AdvisorAssignment.advisor_id == user.id)
        query = query.where((User.id == user.id) | (User.id.in_(student_ids)))
    return list(db.scalars(query))


@router.post("", response_model=UserOut, status_code=201)
def create_user(payload: UserCreate, db: DB, actor: User = Depends(require_roles(Role.ADMIN))):
    from ..cloud_ai import personal_mode
    if personal_mode() and payload.role == Role.ADVISOR:
        raise HTTPException(422, "Choose Lecturer and enable advising permission. The desktop has three account roles.")
    if payload.is_advisor and payload.role != Role.TEACHER:
        raise HTTPException(422, "Advising is an optional lecturer permission, not a student or administrator role.")
    if settings.public_mode and payload.email.lower() == key_owner_email() and not can_manage_gemini(actor):
        raise HTTPException(403, "The private owner account is protected")
    _validate_public_password(payload.password)
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered")
    username = payload.username.lower() if payload.username else None
    if username and db.scalar(select(User).where(User.username == username)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Username is already registered")
    user = User(email=payload.email.lower(), username=username, full_name=payload.full_name.strip(), password_hash=hash_password(payload.password), role=payload.role, is_advisor=payload.is_advisor, created_by_id=actor.id)
    db.add(user)
    db.flush()
    if user.role == Role.STUDENT:
        db.add(StudentProfile(student_id=user.id))
    db.add(AuditLog(actor_id=actor.id, action="user.create", target_type="user", target_id=str(user.id), details={"role": user.role.value}))
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, payload: UserUpdate, db: DB, actor: User = Depends(require_roles(Role.ADMIN))):
    if payload.password:
        _validate_public_password(payload.password)
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if payload.is_advisor and target.role != Role.TEACHER:
        raise HTTPException(422, "Only lecturers can receive advising permission.")
    if settings.public_mode and target.email == key_owner_email() and not can_manage_gemini(actor):
        raise HTTPException(403, "The private owner account is protected")
    for field, value in payload.model_dump(exclude_unset=True, exclude={"password"}).items():
        setattr(target, field, value)
    if payload.password:
        target.password_hash = hash_password(payload.password)
    db.add(AuditLog(actor_id=actor.id, action="user.update", target_type="user", target_id=str(target.id)))
    db.commit()
    db.refresh(target)
    return target


@router.delete("/{user_id}", status_code=204)
def deactivate_user(user_id: int, db: DB, actor: User = Depends(require_roles(Role.ADMIN))):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if settings.public_mode and target.email == key_owner_email() and not can_manage_gemini(actor):
        raise HTTPException(403, "The private owner account is protected")
    if target.id == actor.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot deactivate your own account")
    target.is_active = False
    db.add(AuditLog(actor_id=actor.id, action="user.deactivate", target_type="user", target_id=str(target.id)))
    db.commit()
