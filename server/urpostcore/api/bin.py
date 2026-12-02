"""Recently removed: what a person removed stays here for 30 days and can be brought back.

Nothing in the bin is erased by urPost. After 30 days an item stops being offered for restore; receipts and approved
revisions are never touched by removing anything, so the history of what went out stays true.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import series as svc
from ..deps import Auth, current, require
from ..models import ContentItem, DesignTemplate, Series, Slot, as_utc, now

router = APIRouter(prefix="/api/bin", tags=["bin"])

KEEP_DAYS = 30


def _fresh(when) -> bool:  # noqa: ANN001
    return when is not None and now() - as_utc(when) <= timedelta(days=KEEP_DAYS)


@router.get("")
def items(auth: Auth = Depends(current)):
    out = []
    for s in auth.scope.all(Series, Series.removed_at.is_not(None)):
        if _fresh(s.removed_at):
            out.append({"kind": "schedule", "id": s.id, "name": s.name, "removed_at": as_utc(s.removed_at).isoformat(),
                        "detail": "Schedule", "expires_at": (as_utc(s.removed_at) + timedelta(days=KEEP_DAYS)).isoformat()})
    for c in auth.scope.all(ContentItem, ContentItem.archived_at.is_not(None)):
        if _fresh(c.archived_at):
            out.append({"kind": "content", "id": c.id, "name": c.title or f"Content {c.id}", "removed_at": as_utc(c.archived_at).isoformat(),
                        "detail": c.kind.capitalize(), "expires_at": (as_utc(c.archived_at) + timedelta(days=KEEP_DAYS)).isoformat()})
    for t in auth.scope.all(DesignTemplate, DesignTemplate.removed_at.is_not(None)):
        if _fresh(t.removed_at):
            out.append({"kind": "template", "id": t.id, "name": t.name, "removed_at": as_utc(t.removed_at).isoformat(),
                        "detail": f"Template · {t.width} × {t.height}", "expires_at": (as_utc(t.removed_at) + timedelta(days=KEEP_DAYS)).isoformat()})
    return sorted(out, key=lambda r: r["removed_at"], reverse=True)


@router.post("/schedule/{series_id}/restore")
def restore_schedule(series_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    s = auth.scope.get(Series, series_id)
    if not s or not s.removed_at or not _fresh(s.removed_at):
        raise HTTPException(404, "Not in Recently removed")
    s.removed_at, s.active = None, True
    for x in auth.scope.all(Slot, Slot.series_id == s.id, Slot.status == "skipped", Slot.note == "The series was removed"):
        if as_utc(x.scheduled_at) > now():
            x.status, x.note, x.warned = "open", None, False
    svc.tick_org(auth.scope, request.app.state.broadcaster)
    auth.scope.audit("series.restore", str(s.id), name=s.name)
    return {"ok": True}


@router.post("/content/{content_id}/restore")
def restore_content(content_id: int, auth: Auth = Depends(require("schedule.edit"))):
    c = auth.scope.get(ContentItem, content_id)
    if not c or not c.archived_at or not _fresh(c.archived_at):
        raise HTTPException(404, "Not in Recently removed")
    c.archived_at = None
    auth.scope.audit("content.restore", str(c.id))
    return {"ok": True}


@router.post("/template/{template_id}/restore")
def restore_template(template_id: int, auth: Auth = Depends(require("library.write"))):
    t = auth.scope.get(DesignTemplate, template_id)
    if not t or not t.removed_at or not _fresh(t.removed_at):
        raise HTTPException(404, "Not in Recently removed")
    taken = {x.name.casefold() for x in auth.scope.all(DesignTemplate, DesignTemplate.removed_at.is_(None))}
    base, n = t.name, 2
    while t.name.casefold() in taken:  # names stay unique; a restored copy gets a number
        t.name, n = f"{base} ({n})", n + 1
    t.removed_at = None
    auth.scope.audit("template.restore", str(t.id), name=t.name)
    return {"ok": True, "name": t.name}
