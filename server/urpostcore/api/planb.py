"""Plan B: if urPost can't go live, the team goes live by hand (YouTube Studio, or OBS on the church PC) and tells
urPost, so the receipt is honest. Only for a service that has NOT started: nothing here can touch a running broadcast."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import airs, program
from ..deps import Auth, current, require
from ..models import Broadcast, CalendarEntry, Channel, ContentItem, Delivery, MediaItem, Revision, now as utcnow, title_of

router = APIRouter(prefix="/api/planb", tags=["planb"])
HAND_OK = ("scheduled", "primed")  # not started, not starting: urPost can be told to stand down safely


def _load(auth: Auth, entry_id: int) -> tuple[CalendarEntry, Broadcast, ContentItem, Revision]:
    e = auth.scope.get(CalendarEntry, entry_id)
    b = auth.scope.one(Broadcast, Broadcast.entry_id == entry_id) if e else None
    if e is None or b is None:
        raise HTTPException(404, "That entry is not a live broadcast")
    return e, b, auth.scope.get(ContentItem, e.content_id), auth.scope.get(Revision, e.revision_id)


@router.get("/{entry_id}")
def kit(entry_id: int, auth: Auth = Depends(current)):
    """Everything to go live by hand: the approved words and thumbnail, the recording, the channels."""
    e, b, c, rev = _load(auth, entry_id)
    media = auth.scope.get(MediaItem, b.media_id)
    thumb = auth.scope.get(MediaItem, rev.thumbnail_id) if rev.thumbnail_id else None
    chans = [auth.scope.get(Channel, i) for i in (e.destinations or [])]
    done = {d.channel_id: d for d in auth.scope.all(Delivery, Delivery.entry_id == e.id)}
    title, body = title_of(c, rev), rev.body
    return {
        "entry_id": e.id, "title": title, "description": body, "privacy": b.privacy, "status": b.status,
        "scheduled_at": e.scheduled_at.isoformat(),
        "recording": {"id": media.id, "name": media.filename, "download": f"/api/library/{media.id}/file", "offloaded": bool(media.offloaded_at)} if media else None,
        "thumbnail": {"id": thumb.id, "download": f"/api/library/{thumb.id}/file"} if thumb else None,
        "channels": [{"id": ch.id, "name": ch.name, "provider": ch.provider, "sent_by_hand": bool(done.get(ch.id) and (done[ch.id].detail or {}).get("by_hand"))}
                     for ch in chans if ch],
        "copy": f"{title}\n\n{body}".strip(),
        # The recording downloaded here is the file as it is: urPost's blackouts are only applied when urPost streams it.
        "blackouts": [{"start_s": x["start_s"], "end_s": x["end_s"]} for x in airs.on_air(
            auth.scope.db, auth.scope.org_id, c, rev, program.get_settings(auth.scope.db, auth.scope.org_id)["intro_default"])],
        "can_mark": b.status in HAND_OK and e.status == "scheduled",
        "why_not": None if b.status in HAND_OK and e.status == "scheduled" else
                   "urPost has already started or finished this one. Use the control room instead." if b.status not in HAND_OK
                   else "This entry is not waiting to go out.",
    }


class HandIn(BaseModel):
    channel_ids: list[int] = Field(min_length=1)
    url: str | None = Field(default=None, max_length=500)


@router.post("/{entry_id}/sent-by-hand")
def sent_by_hand(entry_id: int, body: HandIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """The team went live without urPost. Record it per channel, and stand urPost down so it can never start the
    same service a second time (the broadcast becomes final: canceled)."""
    e, b, c, rev = _load(auth, entry_id)
    if b.status not in HAND_OK or e.status != "scheduled":
        raise HTTPException(409, "urPost has already started or finished this one")
    want = set(e.destinations or [])
    if not set(body.channel_ids) <= want:
        raise HTTPException(422, "One of those channels isn't part of this entry")
    auth.scope.db.commit()
    request.app.state.broadcaster.cancel_destinations(auth.scope.db, b)  # remove any primed platform event we made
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
    return {"ok": True, "status": e.status}
