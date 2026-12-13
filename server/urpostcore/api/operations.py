"""Separate private practice evidence, recording diagnostics and crew handoffs from broadcast controls."""
from __future__ import annotations

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import operations
from ..deps import Auth, current, require
from ..models import MediaItem, as_utc, now
from ..security import can
from ..workspace import lock, read, write
from .broadcasts import _get

router = APIRouter(prefix="/api/operations", tags=["control room"])


class Practice(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    approver: str = Field(min_length=1, max_length=120)
    scenario: str
    decision: int = Field(ge=0, le=2)
    note: str = Field(default="", max_length=800)
    alert_seen: Literal[True]


@router.get("/practice")
def practice(auth: Auth = Depends(current)):
    saved = read(auth, "rehearsals", private=True)
    return {"scenarios": [{"id": k, "title": s[0], "situation": s[1], "choices": s[2]} for k, s in operations.SCENARIOS.items()],
            "history": saved.value["receipts"] if saved else []}


@router.post("/practice")
def rehearse(body: Practice, auth: Auth = Depends(current)):
    s = operations.SCENARIOS.get(body.scenario)
    if not s or not body.approver.strip() or not body.title.strip():
        raise HTTPException(422, "Select a scenario and name a service and approver.")
    if body.decision != s[3]:
        return {"ok": False, "reason": s[4]}
    if body.scenario == "handoff" and not body.note.strip():
        raise HTTPException(422, "Leave a handoff note for the next person.")
    receipt = {"at": now().isoformat(), "title": body.title.strip(), "approver": body.approver.strip(), "scenario": s[0],
               "decision": s[2][body.decision], "note": body.note.strip(), "reason": s[4], "public_sends": 0}
    saved = can(auth.role, "content.write")
    if saved:
        lock(auth)
        previous = read(auth, "rehearsals", private=True)
        history = previous.value["receipts"] if previous else []
        write(auth, "rehearsals", {"receipts": [receipt, *history[:19]]}, previous.version if previous else 0, private=True)
        auth.scope.audit("practice.complete", body.scenario, public_sends=0)
    return {"ok": True, "receipt": receipt, "saved": saved}


def _key(b):
    return f"{b.id}-{as_utc(b.created_at).isoformat()}"


@router.get("/{entry_id}/handoff")
def history(entry_id: int, auth: Auth = Depends(require("schedule.edit"))):
    b = _get(auth, entry_id)
    notes = read(auth, "handoff", _key(b))
    sample = read(auth, "source_sample", _key(b))
    return {"notes": notes.value["notes"] if notes else [], "sample": sample.value if sample and sample.value["revision_id"] == b.revision_id else None}


class Note(BaseModel):
    text: str = Field(min_length=1, max_length=800)
    kind: Literal["Handoff", "Incident", "Resolved"] = "Handoff"


@router.post("/{entry_id}/handoff")
def add(entry_id: int, body: Note, auth: Auth = Depends(require("schedule.edit"))):
    if not body.text.strip():
        raise HTTPException(422, "Enter a short note.")
    lock(auth)
    b = _get(auth, entry_id)
    previous = read(auth, "handoff", _key(b))
    notes = previous.value["notes"] if previous else []
    position = (as_utc(b.ended_at or now()) - as_utc(b.started_at)).total_seconds() if b.started_at else None
    note = {"name": auth.user.name or "Operator", "at": now().isoformat(), "kind": body.kind, "text": body.text.strip(),
            "position": max(0, round(position)) if position is not None else None, "stage": b.status}
    write(auth, "handoff", {"notes": [note, *notes[:99]]}, previous.version if previous else 0, _key(b))
    auth.scope.audit("broadcast.handoff", str(b.id), kind=body.kind)
    return note


@router.post("/{entry_id}/signal")
def signal(entry_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    if not request.app.state.signal_lock.acquire(blocking=False):
        raise HTTPException(409, "Another recording check is running.")
    try:
        b = _get(auth, entry_id)
        if b.status not in ("scheduled", "primed", "live"):
            raise HTTPException(409, "This recording cannot be checked at the current stage.")
        key, rid = _key(b), b.revision_id
        cached = read(auth, "source_sample", key)
        if cached and cached.value["revision_id"] == rid and as_utc(cached.updated_at) > now()-timedelta(seconds=30):
            return cached.value
        media = auth.scope.get(MediaItem, b.media_id)
        auth.scope.db.commit()
        data = {**operations.diagnose(request.app.state.settings, b, media), "revision_id": rid}
        lock(auth)
        auth.scope.db.expire_all()
        current_b = _get(auth, entry_id)
        if current_b.revision_id != rid or _key(current_b) != key:
            raise HTTPException(409, "The scheduled recording changed. Run the check again.")
        write(auth, "source_sample", data, cached.version if cached else 0, key)
        return data
    finally:
        request.app.state.signal_lock.release()
