from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import offload
from ..broadcast.tools import find_tool, live_problem, probe_codecs
from ..deps import Auth, current, require
from ..models import Approval, Broadcast, CalendarEntry, Channel, ContentItem, Delivery, MediaItem, Revision, as_utc
from ..storage import media_path
from .content import find_revision

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


class Website(BaseModel):
    publish: bool = False
    category: int | None = Field(default=None, ge=1, le=2_147_483_647)
    featured: bool = False


class EntryIn(BaseModel):
    website: Website | None = None
    content_id: int
    rev: int
    scheduled_at: datetime
    destinations: list[int] = Field(default_factory=list)  # channel ids
    privacy: str = "public"  # who can watch a YouTube video or live broadcast: public | unlisted | private


class EntryPatch(BaseModel):
    rev: int | None = None
    scheduled_at: datetime | None = None
    destinations: list[int] | None = None
    status: str | None = None


def _row(auth: Auth, e: CalendarEntry) -> dict:
    return _rows(auth, [e])[0]


def _rows(auth: Auth, entries: list[CalendarEntry]) -> list[dict]:
    if not entries:
        return []
    scope = auth.scope
    ids = [e.id for e in entries]
    revisions = {r.id: r.rev for r in scope.columns(Revision, Revision.id.in_({e.revision_id for e in entries}),
                                               fields=(Revision.id, Revision.rev))}
    live = {b.entry_id for b in scope.columns(Broadcast, Broadcast.entry_id.in_(ids), fields=(Broadcast.entry_id,))}
    deliveries = defaultdict(list)
    for d in scope.all(Delivery, Delivery.entry_id.in_(ids), order_by=Delivery.id):
        deliveries[d.entry_id].append(d)
    return [{
        "id": e.id, "content_id": e.content_id, "rev": revisions.get(e.revision_id),
        "scheduled_at": as_utc(e.scheduled_at).isoformat(), "destinations": e.destinations, "status": e.status,
        "website": e.website, "note": e.note, "acknowledged_at": as_utc(e.acknowledged_at).isoformat() if e.acknowledged_at else None, "live": e.id in live,
        "deliveries": [
            {
                "channel_id": d.channel_id, "status": d.status, "url": d.url, "error": d.error, "attempts": d.attempts,
                "website": (d.detail or {}).get("website"), "sent_at": as_utc(d.sent_at).isoformat() if d.sent_at else None,
            }
            for d in deliveries[e.id]
        ],
    } for e in entries]


def _channels(auth: Auth, ids: list[int]) -> list[int]:
    for cid in ids:
        ch = auth.scope.get(Channel, cid)
        if not ch or ch.status == "removed":
            raise HTTPException(422, f"No such channel: {cid}")
    return list(dict.fromkeys(ids))


def _aware(d: datetime) -> datetime:
    if d.tzinfo is None:
        raise HTTPException(422, "scheduled_at needs a time zone, e.g. 2026-10-25T19:30:00-04:00")
    return as_utc(d)


def _approved_revision(auth: Auth, content_id: int, rev: int) -> Revision:
    c = auth.scope.get(ContentItem, content_id)
    if not c:
        raise HTTPException(404, "No such content")
    if c.archived_at:
        raise HTTPException(409, "This content is archived. Restore it first")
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
    return _rows(auth, auth.scope.all(CalendarEntry, *where, order_by=CalendarEntry.scheduled_at))


def _live_channels(request: Request, auth: Auth, ids: list[int]) -> None:
    """A recording goes out live only to channels that can take a live stream."""
    live = request.app.state.broadcaster.providers
    for cid in ids:
        ch = auth.scope.get(Channel, cid)
        if ch.provider not in live:
            raise HTTPException(422, f"{ch.name} can't take a live broadcast")


def _needs_files_here(auth: Auth, content_id: int, r: Revision) -> None:
    """A recording on the NAS is brought back first; nothing is scheduled with a file that isn't on this server."""
    c = auth.scope.get(ContentItem, content_id)
    for mid in {r.media_id, c.media_id if c else None} - {None}:
        m = auth.scope.get(MediaItem, mid)
        if m is not None and m.removed_at:
            raise HTTPException(409, f"“{m.title}” was deleted from the library, so this can't be scheduled")
        offload.need_here(auth.scope, m)


def _when(auth: Auth, at: datetime) -> str:
    from ..series import org_tz

    local = as_utc(at).astimezone(org_tz(auth.scope.db, auth.org_id))
    return f"{local:%A}, {local:%B} {local.day} at {local:%I:%M %p}".replace(" 0", " ")


DUPLICATE_WINDOW_S = 300  # the same post to the same channel this close together is a second tap, not a plan


def _already(auth: Auth, content: ContentItem, live: bool, at: datetime, dest: list[int]) -> None:
    """Nothing goes out twice by accident. A live service has one place on the calendar: scheduling it again is
    refused with where it already is (move that one instead). A post may go out more than once, but never twice to the
    same channel at the same time."""
    title = content.title or "This"
    for e in auth.scope.all(CalendarEntry, CalendarEntry.content_id == content.id, CalendarEntry.status.in_(("scheduled", "held", "publishing"))):
        if live:
            raise HTTPException(409, f"“{title}” is already scheduled for {_when(auth, e.scheduled_at)}. "
                                     "Change that time instead of scheduling it again")
        if abs((as_utc(e.scheduled_at) - at).total_seconds()) < DUPLICATE_WINDOW_S and set(e.destinations or []) & set(dest):
            raise HTTPException(409, f"“{title}” is already going to that channel at {_when(auth, e.scheduled_at)}")


def _fills_slot(auth: Auth, content: ContentItem, e: CalendarEntry) -> None:
    """Scheduled by hand at the very time of an open week of the service it is meant for: that week is filled by it."""
    from ..models import Slot

    if content.series_id is None:
        return
    for x in auth.scope.all(Slot, Slot.series_id == content.series_id, Slot.status == "open"):
        if as_utc(x.scheduled_at) == as_utc(e.scheduled_at):
            x.status, x.entry_id, x.note = "filled", e.id, None
            return


def _website(auth, request, r, dest, body):
    from ..platforms import ProviderError
    from ..security import can
    from ..website import check
    ids = [i for i in dest if (ch := auth.scope.get(Channel, i)) and ch.provider == "wordpress"]
    if not ids:
        if body:
            raise HTTPException(422, "Select a website first.")
        return None
    opts = (body or Website()).model_dump()
    if opts["publish"] and not can(auth.role, "content.approve"):
        raise HTTPException(403, "An Owner or Admin must confirm public website delivery.")
    try:
        check(auth.scope, request.app.state.settings, auth.scope.get(ContentItem, r.content_id), r, opts)
    except ProviderError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {**opts, "revision": r.id, "channels": ids, "approved_by": auth.user.id if opts["publish"] else None}


@router.post("", status_code=201)
def schedule(body: EntryIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    auth.scope.lock_content(body.content_id)  # a double tap waits here, then is refused as already scheduled
    r = _approved_revision(auth, body.content_id, body.rev)
    from ..creative import blocked
    if blocked(auth.scope, request.app.state.settings, body.content_id, r):
        raise HTTPException(409, "The recording or transcript changed. Revisit the source before scheduling.")
    dest = _channels(auth, body.destinations)
    _needs_files_here(auth, body.content_id, r)
    bcaster = request.app.state.broadcaster
    content = auth.scope.get(ContentItem, body.content_id)
    live = bcaster.live_media(auth.scope.db, content) is not None
    if body.privacy not in ("public", "unlisted", "private"):
        raise HTTPException(422, "Privacy must be public, unlisted or private")
    if live:
        if bcaster.sound_only(bcaster.live_media(auth.scope.db, content, r)):
            raise HTTPException(409, "This is a sound recording, so it can't go live as it is. Make its cinematic version and approve that first")
        _live_channels(request, auth, dest)
    _already(auth, content, live, _aware(body.scheduled_at), dest)
    e = auth.scope.add(
        CalendarEntry(
            content_id=body.content_id, revision_id=r.id, scheduled_at=_aware(body.scheduled_at),
            destinations=dest, privacy=body.privacy, created_by=auth.user.id,
            website=_website(auth, request, r, dest, body.website),
        )
    )
    if e.website:
        auth.scope.audit("website.schedule", str(e.id), **e.website)
    if live:
        bcaster.sync_entry(auth.scope, e).privacy = body.privacy
        _fills_slot(auth, content, e)
    auth.scope.audit("calendar.add", str(e.id), content=body.content_id, rev=body.rev, live=live)
    row = _row(auth, e)
    if live:
        # Not a refusal: a person may fix the file before the day. Pre-flight checks it again.
        m = bcaster.live_media(auth.scope.db, auth.scope.get(ContentItem, body.content_id), r)
        problem = live_problem(probe_codecs(find_tool("ffprobe", request.app.state.settings.ffprobe), media_path(request.app.state.settings.media_dir, m)))
        if problem:
            row["warnings"] = [f"“{m.title}”: {problem}"]
    return row


@router.patch("/{entry_id}")
def change(entry_id: int, body: EntryPatch, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    e = auth.scope.get(CalendarEntry, entry_id)
    if not e:
        raise HTTPException(404, "Not found")
    if e.status not in ("scheduled", "held"):
        raise HTTPException(409, f"A {e.status} entry can't be changed")
    from ..security import can
    if (e.website or {}).get("publish") and body.status != "cancelled" and (
            not can(auth.role, "content.approve") or
            (body.rev is not None and auth.scope.get(Revision, e.revision_id).rev != body.rev) or
            (body.destinations is not None and set(body.destinations) != set(e.destinations))):
        raise HTTPException(409, "Public website intent is tied to its version and channels. Cancel and schedule again.")
    if body.rev is not None:
        e.revision_id = _approved_revision(auth, e.content_id, body.rev).id
        _needs_files_here(auth, e.content_id, auth.scope.get(Revision, e.revision_id))
    if body.scheduled_at is not None:
        e.scheduled_at = _aware(body.scheduled_at)
    if body.destinations is not None:
        e.destinations = _channels(auth, body.destinations)
        if auth.scope.one(Broadcast, Broadcast.entry_id == e.id):
            _live_channels(request, auth, e.destinations)
    if body.status != "cancelled" and (body.rev is not None or body.destinations is not None):
        still_website = any((ch := auth.scope.get(Channel, i)) and ch.provider == "wordpress" for i in e.destinations)
        options = Website.model_validate(e.website or {}) if still_website else None
        e.website = _website(auth, request, auth.scope.get(Revision, e.revision_id), e.destinations, options)
    if body.status is not None:
        if body.status not in ("scheduled", "cancelled"):
            raise HTTPException(422, "Status can only be set to scheduled or cancelled")
        e.status = body.status
        e.note = None
    request.app.state.broadcaster.sync_entry(auth.scope, e)  # a live entry's broadcast follows it
    auth.scope.audit("calendar.change", str(e.id))
    return _row(auth, e)


@router.post("/{entry_id}/retry")
def retry(entry_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """Tries again the channels that failed. Channels that were sent, skipped or unknown are left alone."""
    e = auth.scope.get(CalendarEntry, entry_id)
    if not e:
        raise HTTPException(404, "Not found")
    if auth.scope.one(Broadcast, Broadcast.entry_id == e.id):
        raise HTTPException(409, "A live broadcast is never run twice. Schedule it again if it needs to go out again")
    auth.scope.db.commit()
    if not request.app.state.publisher.start(e.id, retry=True):
        raise HTTPException(409, "Only a partly sent or failed entry can be retried")
    return {"ok": True}


class Ack(BaseModel):
    undo: bool = False


@router.post("/{entry_id}/acknowledge")
def acknowledge(entry_id: int, body: Ack, auth: Auth = Depends(require("schedule.edit"))):
    """Puts a finished problem away: it stops showing in Needs you. Nothing about the entry or its receipts changes."""
    e = auth.scope.get(CalendarEntry, entry_id)
    if not e:
        raise HTTPException(404, "Not found")
    if body.undo:
        e.acknowledged_at = None
        auth.scope.audit("calendar.unacknowledge", str(e.id))
        return _row(auth, e)
    if e.status not in ("failed", "partial"):
        raise HTTPException(409, "Only a failed or partly sent entry can be marked as reviewed")
    if any(d.status == "unknown" for d in auth.scope.all(Delivery, Delivery.entry_id == e.id)):
        raise HTTPException(409, "Check whether it posted first: say it was posted or send it again")
    e.acknowledged_at = datetime.now(UTC)
    auth.scope.audit("calendar.acknowledge", str(e.id), status=e.status)
    return _row(auth, e)


class Decision(BaseModel):
    decision: str  # sent | resend


@router.post("/{entry_id}/deliveries/{channel_id}/resolve")
def resolve(entry_id: int, channel_id: int, body: Decision, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """A person checked the channel for a delivery nobody could confirm: it was sent, or send it again."""
    pub = request.app.state.publisher
    try:
        pub.resolve(auth.scope, entry_id, channel_id, body.decision)
    except ValueError as err:
        raise HTTPException(409, str(err)) from err
    auth.scope.db.commit()
    auth.scope.db.expire_all()
    return _row(auth, auth.scope.get(CalendarEntry, entry_id))
