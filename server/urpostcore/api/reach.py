"""Reach (batch 3): viewers while live and views of the replay, as ``reach.ReachReader`` read them. Read-only.

    GET /api/reach/entry/{entry_id}   one service: each channel and the totals
    GET /api/reach/last               the last service that aired (Home). Comparisons live in Insights.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException

from .. import reach
from ..deps import Auth, current
from ..models import Broadcast, CalendarEntry, ContentItem, Revision, title_of, now as utcnow

router = APIRouter(prefix="/api/reach", tags=["reach"])
LAST_WITHIN = timedelta(days=30)


def _title(auth: Auth, b: Broadcast) -> str:
    e = auth.scope.get(CalendarEntry, b.entry_id)
    c = auth.scope.get(ContentItem, e.content_id) if e else None
    return (title_of(c, auth.scope.get(Revision, b.revision_id)) if c else "") or "Live service"


@router.get("/entry/{entry_id}")
def for_entry(entry_id: int, auth: Auth = Depends(current)):
    b = auth.scope.one(Broadcast, Broadcast.entry_id == entry_id)
    if b is None:
        raise HTTPException(404, "That entry is not a live broadcast")
    return {**reach.summary(auth.scope, b), "title": _title(auth, b)}


@router.get("/last")
def last(auth: Auth = Depends(current)):
    """The newest service that really aired in the last 30 days, without a premature comparison."""
    aired = auth.scope.all(Broadcast, Broadcast.status == "completed", Broadcast.started_at.isnot(None),
                           Broadcast.ended_at >= utcnow() - LAST_WITHIN, order_by=Broadcast.ended_at.desc())
    if not aired:
        return {"last": None}
    cur = {**reach.summary(auth.scope, aired[0]), "title": _title(auth, aired[0])}
    # Platform totals here are still moving. Insights compares only completed, matched readings.
    return {"last": cur, "change": None}
