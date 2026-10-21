from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..deps import Auth, require
from ..models import AuditEvent

router = APIRouter(prefix="/api/activity", tags=["activity"])


@router.get("")
def activity(after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
             auth: Auth = Depends(require("audit.read"))):
    """The activity log, newest first (or everything after an id, oldest first, to follow along). Read-only."""
    q = auth.scope.select(AuditEvent)
    q = q.where(AuditEvent.id > after).order_by(AuditEvent.id) if after else q.order_by(AuditEvent.id.desc())
    return [{"id": e.id, "actor_id": e.actor_id, "action": e.action, "subject": e.subject, "detail": e.detail,
             "at": e.at.isoformat()} for e in auth.scope.db.scalars(q.limit(limit))]
