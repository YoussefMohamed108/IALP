from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select

from ..dependencies import CurrentUser, DB, require_roles
from ..models import AdvisorAssignment, AuditLog, Enrollment, Role, StudentProfile, User
from ..schemas import UserCreate, UserOut, UserUpdate
from ..security import hash_password


router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=list[UserOut])
def list_users(user: CurrentUser, db: DB, role: Role | None = None):
    query = select(User).order_by(User.full_name)
    if role:
        query = query.where(User.role == role)
    if user.role == Role.STUDENT:
        query = query.where(User.id == user.id)
    elif user.role == Role.TEACHER:
        student_ids = select(Enrollment.student_id).join(Enrollment.course).where(Enrollment.course.has(teacher_id=user.id))
        query = query.where((User.id == user.id) | (User.id.in_(student_ids)) | (User.created_by_id == user.id))
    elif user.role == Role.ADVISOR:
        student_ids = select(AdvisorAssignment.student_id).where(AdvisorAssignment.advisor_id == user.id)
        query = query.where((User.id == user.id) | (User.id.in_(student_ids)))
    return list(db.scalars(query))


@router.post("", response_model=UserOut, status_code=201)
def create_user(payload: UserCreate, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    if actor.role == Role.TEACHER and payload.role != Role.STUDENT:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Teachers may create student accounts only")
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered")
    user = User(email=payload.email.lower(), full_name=payload.full_name.strip(), password_hash=hash_password(payload.password), role=payload.role, created_by_id=actor.id)
    db.add(user)
    db.flush()
    if user.role == Role.STUDENT:
        db.add(StudentProfile(student_id=user.id))
    db.add(AuditLog(actor_id=actor.id, action="user.create", target_type="user", target_id=str(user.id), details={"role": user.role.value}))
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, payload: UserUpdate, db: DB, actor: User = Depends(require_roles(Role.ADMIN, Role.TEACHER))):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if actor.role == Role.TEACHER and (target.role != Role.STUDENT or target.created_by_id != actor.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Teachers may update students they created")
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
    if target.id == actor.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot deactivate your own account")
    target.is_active = False
    db.add(AuditLog(actor_id=actor.id, action="user.deactivate", target_type="user", target_id=str(target.id)))
    db.commit()
