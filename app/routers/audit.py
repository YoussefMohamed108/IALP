from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from ..dependencies import DB, require_roles
from ..models import AuditLog, Role, User


router = APIRouter(prefix="/api/audit-logs", tags=["audit"])


@router.get("")
def list_audit_logs(db: DB, _actor: User = Depends(require_roles(Role.ADMIN)), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    total = db.scalar(select(func.count(AuditLog.id))) or 0
    logs = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).offset(offset).limit(limit))
    return {"total": total, "items": [{"id": log.id, "actor_id": log.actor_id, "action": log.action, "target_type": log.target_type, "target_id": log.target_id, "details": log.details, "created_at": log.created_at} for log in logs]}

