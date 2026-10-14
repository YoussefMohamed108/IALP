from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession, joinedload

from .database import get_db
from .models import Role, Session, User
from .security import token_hash


DB = Annotated[DBSession, Depends(get_db)]


async def current_user(
    db: DB,
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
    raw_token = authorization.removeprefix("Bearer ").strip()
    session = db.scalar(
        select(Session)
        .options(joinedload(Session.user))
        .where(Session.token_hash == token_hash(raw_token))
    )
    if not session:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid session")
    expires = session.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= datetime.now(timezone.utc):
        db.delete(session)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")
    if not session.user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is disabled")
    from .cloud_ai import model_user_id
    context = model_user_id.set(session.user.id)
    try:
        yield session.user
    finally:
        model_user_id.reset(context)


CurrentUser = Annotated[User, Depends(current_user)]


def require_roles(*roles: Role):
    def dependency(user: CurrentUser) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission for this action")
        return user

    return dependency


def require_advising(user: CurrentUser) -> User:
    if not user.can_advise:
        raise HTTPException(403, "Advising permission is required for this action")
    return user
