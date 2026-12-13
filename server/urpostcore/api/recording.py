"""Replace the recording a live service airs (Dec 7, 2026). The Dec 5 Saturday feed came in with 41 skips while the
streambox's own SD-card copy was whole: a person uploads that copy and swaps it in. The words, title and thumbnail stay;
the swap is the next revision, so an Admin approves it like any other change, and the calendar follows the approval.
The service's original recording (`content_items.media_id`) never changes: it is what transcripts, cinematic versions
and the history hang from. Only the revision's own `media_id` says which file airs (`Broadcaster.live_media`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .. import addons, airs
from .. import streambox as sb
from ..broadcast.tools import find_tool, live_problem, probe_codecs, probe_duration
from ..deps import Auth, require
from ..models import Approval, ContentItem, MediaItem, Revision, StreamboxFeed, as_utc
from ..storage import media_path
from .content import VIDEO_EXT, detail

router = APIRouter(tags=["recording"])
CHOICES = 12  # the newest library videos offered


class RecordingIn(BaseModel):
    media_id: int
    expected_rev: int | None = None


def _service(auth: Auth, content_id: int) -> ContentItem:
    c = auth.scope.get(ContentItem, content_id)
    if c is None:
        raise HTTPException(404, "Not found")
    if c.kind != "broadcast" or not c.media_id:
        raise HTTPException(409, "Only a live service with a recording has one to replace")
    return c


def _latest(auth: Auth, c: ContentItem) -> Revision:
    return max(auth.scope.all(Revision, Revision.content_id == c.id), key=lambda r: r.rev)


def _is_video(m: MediaItem) -> bool:
    return (m.content_type or "").startswith("video/") or m.filename.lower().rsplit(".", 1)[-1] in VIDEO_EXT


def _row(request: Request, m: MediaItem | None, *, probe: bool = True) -> dict | None:
    if m is None:
        return None
    settings = request.app.state.settings
    path = media_path(settings.media_dir, m)
    dur = probe_duration(find_tool("ffprobe", settings.ffprobe), path) if probe and not m.offloaded_at else None
    return {"id": m.id, "title": m.title, "filename": m.filename, "size": m.size, "duration_s": dur,
            "created_at": as_utc(m.created_at).isoformat() if m.created_at else None, "offloaded": bool(m.offloaded_at)}


def _feed(request: Request, auth: Auth, media_id: int) -> dict | None:
    """When the recording came in from the streambox: how often the push broke and how much never arrived."""
    f = auth.scope.one(StreamboxFeed, StreamboxFeed.media_id == media_id)
    if f is None:
        return None
    drops, missing_s = sb.missing(f, request.app.state.settings.streambox_grace_s)
    return {"id": f.id, "drops": drops, "missing_s": missing_s, "gaps": (f.detail or {}).get("gaps", [])[:50]}


@router.get("/api/content/{content_id}/recording")
def recording(content_id: int, request: Request, auth: Auth = Depends(require("content.write"))):
    """What the service airs now, its original, and the library videos it could air instead."""
    c = _service(auth, content_id)
    last = _latest(auth, c)
    bc = request.app.state.broadcaster
    airing = bc.live_media(auth.scope.db, c, last)
    original = auth.scope.get(MediaItem, c.media_id)
    used = {x.media_id for x in auth.scope.all(ContentItem, ContentItem.kind == "broadcast", ContentItem.archived_at.is_(None))}
    pool = [m for m in auth.scope.all(MediaItem, MediaItem.parent_id.is_(None), MediaItem.removed_at.is_(None), order_by=MediaItem.id)
            if m.kind in ("recording", "video") and _is_video(m) and not bc.sound_only(m) and m.id not in (c.media_id, airing.id if airing else 0)]
    pool = sorted(pool, key=lambda m: m.id, reverse=True)[:CHOICES]
    return {
        "content_id": c.id, "rev": last.rev, "approved": auth.scope.one(Approval, Approval.revision_id == last.id) is not None,
        "original": _row(request, original), "airing": _row(request, airing) if airing and airing.id != c.media_id else None,
        "feed": _feed(request, auth, c.media_id),
        "choices": [{**_row(request, m), "used_by_another": m.id in used} for m in pool],
        "blackouts": len(airs.of(c, last)["blackouts"]),
    }


@router.put("/api/content/{content_id}/recording")
def replace(content_id: int, body: RecordingIn, request: Request, auth: Auth = Depends(require("content.write"))):
    """The service airs this library video from the next revision on (the same words, title and pictures). Choosing
    the original recording again goes back to it. Nothing is approved here."""
    auth.scope.lock_content(content_id)  # a double tap waits, then finds the first one's revision below
    c = _service(auth, content_id)
    if c.archived_at is not None:
        raise HTTPException(409, "This service is archived")
    m = auth.scope.get(MediaItem, body.media_id)
    if m is None or m.removed_at is not None:
        raise HTTPException(404, "No such library item")
    bc = request.app.state.broadcaster
    if m.id != c.media_id:
        if m.parent_id is not None and m.parent_id != c.media_id:
            raise HTTPException(422, "That file was made from another recording")
        if not _is_video(m) or bc.sound_only(m):
            raise HTTPException(422, "Only a video can be aired: choose a video file")
    if m.offloaded_at:
        raise HTTPException(409, "That file is on the NAS: bring it back first (Studio › Files › the file › Bring it back)")
    prev = _latest(auth, c)
    want = None if m.id == c.media_id else m.id
    if (prev.media_id or None) == want:
        return {**detail(auth, c), "changed": False, "format_problem": None}
    if body.expected_rev is not None and prev.rev != body.expected_rev:
        raise HTTPException(409, "The service changed. Check the latest recording before replacing it.")
    if m.kind != "recording":
        m.kind = "recording"  # an upload whose type the browser didn't name; the broadcaster airs recordings only
    data = {k: v for k, v in (prev.data or {}).items() if k != "cinematic"}  # that note described the other video
    auth.scope.add(Revision(content_id=c.id, rev=prev.rev + 1, body=prev.body, title=prev.title, data=data, media_id=want,
                            thumbnail_id=prev.thumbnail_id, upcoming_thumbnail_mode=prev.upcoming_thumbnail_mode,
                            thumbnail_default_version=prev.thumbnail_default_version, replay_thumbnail_id=prev.replay_thumbnail_id,
                            replay_thumbnail_intent=prev.replay_thumbnail_intent, author_id=auth.user.id))
    auth.scope.audit("content.recording", str(c.id), rev=prev.rev + 1, media=m.id, was=prev.media_id or c.media_id)
    addons.emit(auth.scope, "revision.created", content_id=c.id, rev=prev.rev + 1, by="user")
    settings = request.app.state.settings
    problem = live_problem(probe_codecs(find_tool("ffprobe", settings.ffprobe), media_path(settings.media_dir, m)))
    result = {**detail(auth, c), "changed": True, "format_problem": problem or None}
    auth.scope.db.commit()
    return result
