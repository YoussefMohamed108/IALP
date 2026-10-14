from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, or_, select

from ..config import settings
from ..dependencies import CurrentUser, DB
from ..models import AuditLog, Session, User
from ..rate_limit import limiter, reject_if_limited
from ..schemas import LoginRequest, UserOut
from ..security import new_session_token, token_hash, verify_password


router = APIRouter(prefix="/api/auth", tags=["authentication"])


@router.post("/login")
def login(payload: LoginRequest, db: DB):
    limit_key = f"login:{payload.email.strip().lower()}"
    identifier = payload.email.strip().lower()
    user = db.scalar(select(User).where(or_(User.email == identifier, User.username == identifier)))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        reject_if_limited(limit_key, limit=5, window_seconds=60)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    limiter.clear(limit_key)
    raw_token = new_session_token()
    db.add(Session(token_hash=token_hash(raw_token), user_id=user.id, expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.session_hours)))
    db.add(AuditLog(actor_id=user.id, action="auth.login", target_type="user", target_id=str(user.id)))
    db.commit()
    return {"token": raw_token, "user": UserOut.model_validate(user)}


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    return user


@router.post("/logout", status_code=204)
def logout(user: CurrentUser, db: DB):
    from ..shared_campus import connections
    campus = connections.pop(user.id, None)
    if campus: campus.close()
    db.execute(delete(Session).where(Session.user_id == user.id))
    db.add(AuditLog(actor_id=user.id, action="auth.logout", target_type="user", target_id=str(user.id)))
    db.commit()
