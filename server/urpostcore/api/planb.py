"""Plan B: if urPost can't go live, the team goes live by hand (YouTube Studio, or OBS on the church PC) and tells
urPost, so the receipt is honest. Only for a service that has NOT started: nothing here can touch a running broadcast."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from .. import airs, offline, program
from ..storage import media_path
from ..deps import Auth, current, require
from ..models import Broadcast, CalendarEntry, Channel, ContentItem, Delivery, MediaItem, Revision, now as utcnow, title_of

router = APIRouter(prefix="/api/planb", tags=["planb"])
HAND_OK = ("scheduled", "primed")  # not started, not starting: urPost can be told to stand down safely


def _load(auth: Auth, entry_id: int) -> tuple[CalendarEntry, Broadcast, ContentItem, Revision]:
    e = auth.scope.get(CalendarEntry, entry_id)
    b = auth.scope.one(Broadcast, Broadcast.entry_id == entry_id) if e else None
    if e is None or b is None:
        raise HTTPException(404, "That entry is not a live broadcast")
    c, rev = auth.scope.get(ContentItem, e.content_id), auth.scope.get(Revision, e.revision_id)
    if not c or not rev or rev.content_id != c.id or b.revision_id != rev.id:
        raise HTTPException(409, "The scheduled version is unavailable. Check this service in the calendar.")
    return e, b, c, rev


@router.get("/{entry_id}")
def kit(entry_id: int, request: Request, auth: Auth = Depends(current)):
    """Everything to go live by hand: the approved words and thumbnail, the recording, the channels."""
    e, b, c, rev = _load(auth, entry_id)
    recording, issue, prepare = None, None, False
    try:
        plan = offline.inspect(auth.scope, request.app.state.settings, c, rev, b)
        if plan.ready:
            recording = {"id": plan.original.id, "name": "service.mp4" if plan.composite else plan.original.filename,
                         "download": f"/api/planb/{e.id}/recording?key={plan.key}", "offloaded": False, "composite": plan.composite}
        else:
            prepare = b.status in HAND_OK
            issue = "The approved pieces need preparation before you can download this service."
    except offline.Unavailable as err:
        issue = str(err)
    thumb = auth.scope.get(MediaItem, rev.thumbnail_id) if rev.thumbnail_id else None
    chans = [auth.scope.get(Channel, i) for i in (e.destinations or [])]
    done = {d.channel_id: d for d in auth.scope.all(Delivery, Delivery.entry_id == e.id)}
    title, body = title_of(c, rev), rev.body
    return {
        "entry_id": e.id, "title": title, "description": body, "privacy": b.privacy, "status": b.status,
        "scheduled_at": e.scheduled_at.isoformat(),
        "recording": recording, "recording_issue": issue, "can_prepare": prepare, "rev": rev.rev,
        "thumbnail": {"id": thumb.id, "download": f"/api/library/{thumb.id}/file"} if thumb else None,
        "channels": [{"id": ch.id, "name": ch.name, "provider": ch.provider, "sent_by_hand": bool(done.get(ch.id) and (done[ch.id].detail or {}).get("by_hand"))}
                     for ch in chans if ch],
        "copy": f"{title}\n\n{body}".strip(),
        "blackouts": [{"start_s": x["start_s"], "end_s": x["end_s"]} for x in airs.on_air(
            auth.scope.db, auth.scope.org_id, c, rev, program.get_settings(auth.scope.db, auth.scope.org_id)["intro_default"])],
        "can_mark": b.status in HAND_OK and e.status == "scheduled",
        "why_not": None if b.status in HAND_OK and e.status == "scheduled" else
                   "urPost has already started or finished this one. Use the control room instead." if b.status not in HAND_OK
                   else "This entry is not waiting to go out.",
    }


@router.post("/{entry_id}/prepare")
def prepare(entry_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    e, b, c, rev = _load(auth, entry_id)
    if b.status not in HAND_OK or e.status != "scheduled":
        raise HTTPException(409, "Only a waiting service can prepare an offline copy")
    try:
        plan = offline.inspect(auth.scope, request.app.state.settings, c, rev, b)
    except offline.Unavailable as err:
        raise HTTPException(409, str(err)) from err
    if not plan.ready:
        request.app.state.broadcaster.prepare_soon([b.id])
    return {"ready": plan.ready}


@router.get("/{entry_id}/recording")
def recording(entry_id: int, key: str, request: Request, auth: Auth = Depends(current)):
    """Recheck at download and again after assembly. A saved Plan B URL cannot bypass a newer hide."""
    settings = request.app.state.settings

    def current_plan():
        _, b, c, rev = _load(auth, entry_id)
        plan = offline.inspect(auth.scope, settings, c, rev, b)
        if not plan.ready or key != plan.key:
            raise offline.Unavailable("The service changed or its pieces are not ready. Reopen Plan B.")
        return plan

    headers = {"Cache-Control": "private, no-store"}
    tmp = None
    try:
        plan = current_plan()
        if not plan.composite:
            m = plan.original
            return FileResponse(media_path(settings.media_dir, m), media_type=m.content_type, filename=m.filename, headers=headers)
        auth.scope.db.commit()  # release the connection during the file copy
        path, tmp = offline.assemble(settings, plan)
        auth.scope.db.expire_all()
        try:
            current_plan()
        except HTTPException:
            tmp.cleanup()
            raise
        return FileResponse(path, media_type="video/mp4", filename=f"service-{entry_id}.mp4", headers=headers,
                            background=BackgroundTask(tmp.cleanup))
    except offline.Unavailable as err:
        if tmp:
            tmp.cleanup()
        raise HTTPException(409, str(err)) from err


class HandIn(BaseModel):
    channel_ids: list[int] = Field(min_length=1)
    expected_rev: int | None = None
    url: str | None = Field(default=None, max_length=500)


@router.post("/{entry_id}/sent-by-hand")
def sent_by_hand(entry_id: int, body: HandIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """The team went live without urPost. Record it per channel, and stand urPost down so it can never start the
    same service a second time (the broadcast becomes final: canceled)."""
    entry, _, _, _ = _load(auth, entry_id)
    auth.scope.lock_content(entry.content_id)  # serialize the decision with the broadcaster's start claim on SQLite
    auth.scope.db.expire_all()
    e, b, c, rev = _load(auth, entry_id)
    if b.status not in HAND_OK or e.status != "scheduled":
        raise HTTPException(409, "urPost has already started or finished this one")
    if body.expected_rev is not None and body.expected_rev != rev.rev:
        raise HTTPException(409, "The scheduled version changed. Check the current service before recording the handoff.")
    want = set(e.destinations or [])
    if not set(body.channel_ids) <= want:
        raise HTTPException(422, "One of those channels isn't part of this entry")
    now = utcnow()
    for cid in body.channel_ids:
        row = auth.scope.one(Delivery, Delivery.entry_id == e.id, Delivery.channel_id == cid)
        if row is None:
            row = auth.scope.add(Delivery(entry_id=e.id, channel_id=cid, revision_id=e.revision_id))
        row.status, row.attempts, row.sent_at, row.url, row.error = "sent", 1, now, body.url, None
        row.detail = {"by_hand": True, "by": auth.user.id, "outcome": "ended", "summary": "Went out by hand (Plan B). urPost did not broadcast it."}
    b.status, b.note = "canceled", "Went out by hand (Plan B)"
    rows = auth.scope.all(Delivery, Delivery.entry_id == e.id, Delivery.status == "sent")
    e.status = "published" if want <= {r.channel_id for r in rows} else "partial"
    e.note = "Went out by hand (Plan B). urPost did not broadcast it." if e.status == "published" else "Some channels went out by hand; the others didn't go out"
    auth.scope.audit("planb.sent_by_hand", str(b.id), entry_id=e.id, channels=body.channel_ids)
    auth.scope.db.commit()  # stand down durably before releasing the lock for provider cleanup
    request.app.state.broadcaster.cancel_destinations(auth.scope.db, b)
    auth.scope.db.commit()
    return {"ok": True, "status": e.status}
