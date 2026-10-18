from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..deps import Auth, current, require
from ..models import Approval, CalendarEntry, ContentItem, Revision, as_utc
from .content import find_revision

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


class EntryIn(BaseModel):
    content_id: int
    rev: int
    scheduled_at: datetime
    destinations: list[str] = Field(default_factory=list)


class EntryPatch(BaseModel):
    rev: int | None = None
    scheduled_at: datetime | None = None
    destinations: list[str] | None = None
    status: str | None = None


def _row(auth: Auth, e: CalendarEntry) -> dict:
    r = auth.scope.get(Revision, e.revision_id)
    return {
        "id": e.id, "content_id": e.content_id, "rev": r.rev if r else None,
        "scheduled_at": as_utc(e.scheduled_at).isoformat(), "destinations": e.destinations, "status": e.status,
    }


def _aware(d: datetime) -> datetime:
    if d.tzinfo is None:
        raise HTTPException(422, "scheduled_at needs a time zone, e.g. 2026-10-25T19:30:00-04:00")
    return as_utc(d)


def _approved_revision(auth: Auth, content_id: int, rev: int) -> Revision:
    if not auth.scope.get(ContentItem, content_id):
        raise HTTPException(404, "No such content")
    r = find_revision(auth, content_id, rev)
    if not auth.scope.one(Approval, Approval.revision_id == r.id):
        raise HTTPException(409, "That revision hasn't been approved")
    return r


@router.get("")
def list_entries(since: datetime | None = None, until: datetime | None = None, auth: Auth = Depends(current)):
    where = []
    if since:
        where.append(CalendarEntry.scheduled_at >= _aware(since))
    if until:
        where.append(CalendarEntry.scheduled_at < _aware(until))
    return [_row(auth, e) for e in auth.scope.all(CalendarEntry, *where, order_by=CalendarEntry.scheduled_at)]


@router.post("", status_code=201)
def schedule(body: EntryIn, auth: Auth = Depends(require("schedule.edit"))):
    r = _approved_revision(auth, body.content_id, body.rev)
    e = auth.scope.add(
        CalendarEntry(
            content_id=body.content_id, revision_id=r.id, scheduled_at=_aware(body.scheduled_at),
            destinations=body.destinations, created_by=auth.user.id,
        )
    )
    auth.scope.audit("calendar.add", str(e.id), content=body.content_id, rev=body.rev)
    return _row(auth, e)


@router.patch("/{entry_id}")
def change(entry_id: int, body: EntryPatch, auth: Auth = Depends(require("schedule.edit"))):
    e = auth.scope.get(CalendarEntry, entry_id)
    if not e:
        raise HTTPException(404, "Not found")
    if e.status not in ("scheduled", "held"):
        raise HTTPException(409, f"A {e.status} entry can't be changed")
    if body.rev is not None:
        e.revision_id = _approved_revision(auth, e.content_id, body.rev).id
    if body.scheduled_at is not None:
        e.scheduled_at = _aware(body.scheduled_at)
    if body.destinations is not None:
        e.destinations = body.destinations
    if body.status is not None:
        if body.status not in ("scheduled", "cancelled"):
            raise HTTPException(422, "Status can only be set to scheduled or cancelled")
        e.status = body.status
    auth.scope.audit("calendar.change", str(e.id))
    return _row(auth, e)
