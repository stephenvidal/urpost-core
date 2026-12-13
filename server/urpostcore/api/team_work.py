"""Requests are visible only to those involved and Admins. Completing one never approves a revision."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import or_

from ..deps import Auth, require
from ..models import ContentItem, Membership, Revision, Series, Slot, User, WorkRequest, as_utc, now
from ..security import can
from ..workspace import lock

router = APIRouter(prefix="/api/team-work", tags=["team"])


def _eligible(auth: Auth) -> dict[int, dict]:
    rows = auth.scope.all(Membership, Membership.active.is_(True))
    people = {m.user_id: m.role for m in rows if can(m.role, "content.write")}
    return {uid: {"id": uid, "name": (auth.scope.db.get(User, uid).name or f"Team member {uid}"), "role": role}
            for uid, role in people.items()}


@router.get("/roster")
def roster(auth: Auth = Depends(require("content.write"))):
    return {"people": list(_eligible(auth).values()), "me": auth.user.id}


def _visible(auth: Auth, *where) -> list[WorkRequest]:
    uid = auth.user.id
    if not can(auth.role, "content.approve"):
        where = (*where, or_(WorkRequest.assignee == uid, WorkRequest.requested_by == uid))
    return auth.scope.all(WorkRequest, *where, order_by=WorkRequest.due_at)


def _rows(auth: Auth, rows: list[WorkRequest]) -> list[dict]:
    if not rows:
        return []
    people = _eligible(auth)
    ids = {r.content_id for r in rows if r.content_id}
    latest = {}
    if ids:
        for cid, rev in auth.scope.columns(Revision, Revision.content_id.in_(ids), fields=[Revision.content_id, Revision.rev]):
            latest[cid] = max(rev, latest.get(cid, 0))
    active = {c.id for c in auth.scope.all(ContentItem, ContentItem.id.in_(ids), ContentItem.archived_at.is_(None))} if ids else set()
    slots = {r.slot_id for r in rows if r.slot_id}
    current = {s.id: s for s in auth.scope.all(Slot, Slot.id.in_(slots), Slot.status == "open")} if slots else {}
    def label(uid):
        return people.get(uid, {}).get("name", "Former team member")
    result = []
    for r in rows:
        if r.slot_id:
            slot = current.get(r.slot_id)
            stale = not slot or as_utc(slot.scheduled_at) != as_utc(r.slot_at)
        else:
            stale = r.content_id not in active or latest.get(r.content_id) != r.rev
        result.append({"id": r.id, "task": r.task, "title": r.title, "status": r.status, "stale": stale,
                       "content_id": r.content_id, "rev": r.rev, "slot_id": r.slot_id, "slot_at": as_utc(r.slot_at).isoformat() if r.slot_at else None,
                       "due_at": as_utc(r.due_at).isoformat(), "assigned_to": label(r.assignee), "requested_by": label(r.requested_by),
                       "mine": r.assignee == auth.user.id, "requester": r.requested_by == auth.user.id,
                       "messages": [{**m, "name": label(m["by"])} for m in r.messages]})
    return result


@router.get("")
def requests(content_id: int | None = None, slot_id: int | None = None, auth: Auth = Depends(require("content.write"))):
    where = []
    if content_id is not None:
        where.append(WorkRequest.content_id == content_id)
    if slot_id is not None:
        where.append(WorkRequest.slot_id == slot_id)
    if not where:
        where.append(WorkRequest.status.in_(["open", "changes"]))
    return _rows(auth, _visible(auth, *where))


class Assign(BaseModel):
    content_id: int | None = None
    rev: int | None = None
    slot_id: int | None = None
    expected_key: str | None = None
    assignee: int
    due_at: AwareDatetime
    task: Literal["Review", "Prepare", "Record", "Design", "Produce", "Follow up"]
    text: str = Field("", max_length=2000)


def _message(auth, text, kind, second=None):
    return {"by": auth.user.id, "text": text.strip(), "kind": kind, "second": second, "at": now().isoformat()}


@router.post("", status_code=201)
def assign(body: Assign, auth: Auth = Depends(require("content.write"))):
    if (body.slot_id is None) == (body.content_id is None):
        raise HTTPException(422, "Choose one date or one content revision")
    if body.due_at <= now():
        raise HTTPException(422, "Choose a future deadline")
    lock(auth)
    if body.assignee not in _eligible(auth):
        raise HTTPException(422, "Choose an active team member with writing access")
    at = None
    if body.slot_id is not None:
        from .series import _slot_row
        if not can(auth.role, "schedule.edit") or body.rev is not None:
            raise HTTPException(403, "Only schedulers can assign dates")
        slot = auth.scope.get(Slot, body.slot_id)
        series = auth.scope.get(Series, slot.series_id) if slot else None
        if not slot or not series or series.removed_at or not series.active or slot.status != "open" or as_utc(slot.scheduled_at) <= now():
            raise HTTPException(409, "Choose an open future date")
        data = _slot_row(auth, slot)
        if data["details_key"] != body.expected_key:
            raise HTTPException(409, "The service changed. Check the new details.")
        at = slot.scheduled_at
        title = data["default_title"] or series.name
    else:
        content = auth.scope.get(ContentItem, body.content_id)
        if not content or content.archived_at:
            raise HTTPException(404, "No such item")
        rev = auth.scope.db.scalars(auth.scope.select(Revision).where(Revision.content_id == content.id)
                                    .order_by(Revision.rev.desc()).limit(1)).first()
        if not rev or rev.rev != body.rev:
            raise HTTPException(409, "Choose the latest revision")
        title = rev.title or content.title
    duplicate = auth.scope.one(WorkRequest, WorkRequest.slot_id == body.slot_id, WorkRequest.content_id == body.content_id,
                               WorkRequest.rev == body.rev, WorkRequest.task == body.task, WorkRequest.assignee == body.assignee,
                               WorkRequest.requested_by == auth.user.id, WorkRequest.status.in_(["open", "changes"]))
    if duplicate:
        raise HTTPException(409, "This person already has that request")
    r = auth.scope.add(WorkRequest(content_id=body.content_id, rev=body.rev, slot_id=body.slot_id, slot_at=at, title=title,
                                    task=body.task, requested_by=auth.user.id, assignee=body.assignee, due_at=body.due_at,
                                    messages=[_message(auth, body.text, "request")]))
    auth.scope.audit("team.request", str(r.id), assignee=body.assignee, rev=body.rev, slot=body.slot_id)
    return _rows(auth, [r])[0]


class Feedback(BaseModel):
    text: str = Field("", max_length=2000)
    second: float | None = Field(None, ge=0, le=86400, allow_inf_nan=False)
    action: Literal["comment", "changes", "done", "close", "remind"]


@router.post("/{request_id}/feedback")
def respond(request_id: int, body: Feedback, auth: Auth = Depends(require("content.write"))):
    lock(auth)
    found = _visible(auth, WorkRequest.id == request_id)
    if not found:
        raise HTTPException(404, "No such request")
    r = found[0]
    if r.status in ("done", "closed"):
        raise HTTPException(409, "This request is closed")
    if body.action in ("done", "changes") and auth.user.id != r.assignee:
        raise HTTPException(403, "Only the assignee can give a decision")
    if body.action in ("close", "remind") and auth.user.id != r.requested_by and not can(auth.role, "content.approve"):
        raise HTTPException(403, "Only the requester or Admin can do that")
    if body.action != "close" and _rows(auth, [r])[0]["stale"]:
        raise HTTPException(409, "This concerns an older version. Open a fresh request.")
    if body.action in ("comment", "changes") and not body.text.strip():
        raise HTTPException(422, "Add a note for the team")
    if len(r.messages) >= 150 and body.action != "close":
        raise HTTPException(409, "Close this thread and open a new one")
    if body.second is not None:
        item = auth.scope.get(ContentItem, r.content_id) if r.content_id else None
        if not item or not item.media_id:
            raise HTTPException(422, "Timestamps require a recording")
    r.messages = [*r.messages, _message(auth, body.text, body.action, body.second)]
    r.status = {"close": "closed", "done": "done", "changes": "changes"}.get(body.action, r.status)
    auth.scope.audit("team." + body.action, str(r.id), rev=r.rev)
    return _rows(auth, [r])[0]
