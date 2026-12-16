from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import update
from .. import addons, plans, services
from ..postai import LABEL as PLATFORM_LABEL, LIMITS as PLATFORM_LIMITS
from ..deps import Auth, current, require
from ..security import can as _can
from ..models import (AddonToken, Approval, Broadcast, BroadcastDestination, CalendarEntry, ContentItem, ContentPlan, Delivery, Design, Job, MediaItem,
                      Organization, Revision, Series, Slot, StreamboxFeed, as_utc, now, title_of)
from ..storage import media_path
from .thumbnail_settings import validate_image

router = APIRouter(prefix="/api/content", tags=["content"])

KINDS = ("post", "broadcast")


class ContentIn(BaseModel):
    suggest_time: bool = False
    compose_version: int | None = Field(None, ge=0)
    kind: str = "post"
    title: str = ""
    body: str = ""
    data: dict = Field(default_factory=dict)
    media_id: int | None = None
    thumbnail_id: int | None = None
    thumbnail_default_version: int | None = None
    series_id: int | None = None  # a live broadcast meant for a recurring service
    plan_id: int | None = None  # the content plan it belongs to; a post without one gets its own one-item plan
    plan: plans.PlanIn | None = None  # goal, brief and dates for that new one-item plan


class ServiceIn(BaseModel):
    media_id: int
    title: str = ""
    series_id: int | None = None  # a recurring service this recording is meant for
    slot_id: int | None = None  # one open date of that service: it airs on that date, not an earlier one
    expected_key: str | None = None  # only use the date and words seen when choosing a recording


class SeriesTag(BaseModel):
    series_id: int | None = None  # null takes the tag off


class WithdrawDate(BaseModel):
    id: int
    rev: int
    scheduled_at: datetime
    destinations: list[int]


class RevisionIn(BaseModel):
    withdraw: WithdrawDate | None = None
    body: str
    expected_rev: int | None = Field(default=None, ge=1)
    title: str | None = None  # left out: keeps the last one's. The title YouTube and Facebook show; part of what is approved
    data: dict | None = None  # left out: the next revision keeps the last one's (an AI draft's moment, a clip's cut)
    thumbnail_id: int | None = None  # left out: keeps the last one's; null removes it
    media_id: int | None = None  # a post's picture or video, part of what is approved; left out keeps it, null removes it


class CoversIn(BaseModel):
    expected_rev: int = Field(ge=1)
    upcoming_mode: Literal['inherit', 'custom', 'leave_unchanged'] | None = None
    upcoming_thumbnail_id: int | None = None
    thumbnail_default_version: int | None = Field(default=None, ge=0)
    replay_thumbnail_id: int | None = None


class ClipIn(BaseModel):
    pan: float = Field(default=0.5, ge=0, le=1, allow_inf_nan=False)
    start: float
    end: float
    format: str = "vertical"
    captions: bool = True


CLIP_FORMATS = ("vertical", "square", "landscape")
CLIP_MIN_S, CLIP_MAX_S = 5.0, 180.0


def check_versions(data: dict | None) -> None:
    """``data.versions`` holds the words for one platform where they differ from the main text (approved with it)."""
    v = (data or {}).get("versions")
    if v is None:
        return
    if not isinstance(v, dict):
        raise HTTPException(422, "Versions are words per platform")
    for k, words in v.items():
        if k not in PLATFORM_LIMITS or not isinstance(words, str):
            raise HTTPException(422, f"Unknown platform version: {k}")
        if len(words) > PLATFORM_LIMITS[k]:
            raise HTTPException(422, f"The {PLATFORM_LABEL[k]} version is {len(words):,} characters; {PLATFORM_LABEL[k]} takes {PLATFORM_LIMITS[k]:,}")


def revision_row(r: Revision, approval: Approval | None, addon_names: dict[int, str] | None = None) -> dict:
    return {
        "rev": r.rev, "body": r.body, "title": r.title, "data": r.data, "media_id": r.media_id, "thumbnail_id": r.thumbnail_id,
        "upcoming_thumbnail_mode": r.upcoming_thumbnail_mode, "thumbnail_default_version": r.thumbnail_default_version,
        "replay_thumbnail_id": r.replay_thumbnail_id, "replay_thumbnail_intent": r.replay_thumbnail_intent,
        "author_kind": r.author_kind,
        "author_name": (addon_names or {}).get(r.author_id or 0) if r.author_kind == "addon" else None,
        "created_at": r.created_at.isoformat(),
        "approved": approval is not None,
        "approved_by": approval.approved_by if approval else None,
        "approved_at": approval.approved_at.isoformat() if approval else None,
    }


def detail(auth: Auth, c: ContentItem) -> dict:
    return _rows(auth, [c])[0]


def _rows(auth: Auth, items: list[ContentItem], *, all_items: bool = False, compact: bool = False) -> list[dict]:
    """One serializer for the work list and an individual response. Never load program snapshots here."""
    if not items:
        return []
    scope = auth.scope
    where = () if all_items else (Revision.content_id.in_([c.id for c in items]),)
    revs = services.working_revisions(scope) if compact and all_items else scope.all(Revision, *where, order_by=Revision.rev)
    by_content = defaultdict(list)
    for r in revs:
        by_content[r.content_id].append(r)
    where = () if all_items else (Approval.revision_id.in_([r.id for r in revs]),)
    approvals = {a.revision_id: a for a in scope.columns(Approval, *where,
                 fields=(Approval.revision_id, Approval.approved_at, Approval.approved_by))}
    authors = {r.author_id for r in revs if r.author_kind == "addon"}
    names = {t.id: t.name for t in scope.columns(AddonToken, AddonToken.id.in_(authors),
             fields=(AddonToken.id, AddonToken.name))} if authors else {}
    plan_ids = {c.plan_id for c in items if c.plan_id}
    selected = scope.all(ContentPlan, ContentPlan.id.in_(plan_ids)) if plan_ids else []
    plans_by_id = {p["id"]: p for p in plans.rows(scope, selected, items if all_items else None)}
    placements = _placements(auth, items, {r.id: r.rev for r in revs})
    rows = [_render(c, by_content[c.id], approvals, names, placements.get(c.id), plans_by_id.get(c.plan_id)) for c in items]
    from .. import postplan
    from ..series import org_tz
    if any(c.suggest_at for c in items):
        tz, current_time = org_tz(scope.db, scope.org_id), now()
        for c, row in zip(items, rows):
            if c.suggest_at and row["plan"]:
                row["plan"]["at"] = postplan.pending_time(c, tz, current_time).isoformat()
    from ..models import StudioOrigin
    formats = {o.content_id: o.kind for o in scope.columns(StudioOrigin, *(
        () if all_items else (StudioOrigin.content_id.in_([c.id for c in items]),)
    ), fields=(StudioOrigin.content_id, StudioOrigin.kind))}
    for row in rows:
        row["format"] = formats.get(row["id"])
        if not row["format"] and any(v["author_kind"] == "addon" and isinstance((v["data"] or {}).get("ai"), dict)
                                     and v["data"]["ai"].get("part") == "article" for v in row["revisions"]):
            row["format"] = "article"
    if compact:
        for row in rows:
            if len(row["revisions"]) < row["latest_rev"]:
                row["more_history"] = True
    return rows


def _render(c: ContentItem, revs: list[Revision], approvals: dict[int, Approval], names: dict[int, str],
            placement: dict | None, plan: dict | None) -> dict:
    rows = [revision_row(r, approvals.get(r.id), names) for r in revs]
    for row, r in zip(rows, revs):
        row["title"] = title_of(c, r)  # what this revision goes out with
    approved = [r["rev"] for r in rows if r["approved"]]
    return {
        "id": c.id, "kind": c.kind, "title": rows[-1]["title"] if rows else c.title, "media_id": c.media_id, "series_id": c.series_id,
        "created_at": c.created_at.isoformat(), "archived_at": as_utc(c.archived_at).isoformat() if c.archived_at else None, "latest_rev": rows[-1]["rev"] if rows else 0,
        "latest_approved_rev": max(approved) if approved else None, "revisions": rows,
        # what the schedule's post plan suggests for this draft (a suggestion only; a person schedules it)
        "airs": placement,
        "plan": {"purpose": c.plan_purpose, "at": as_utc(c.suggest_at).isoformat() if c.suggest_at else None,
                 "channels": c.suggest_channels or []} if c.plan_purpose else None,
        # the content plan it belongs to: goal, brief and dates (a post written on its own has a one-item plan)
        "content_plan": plan,
    }


OPEN_ENTRY = ("scheduled", "held", "publishing")


def airs(auth: Auth, c: ContentItem) -> dict | None:
    """Where a live service stands on the calendar, in one answer the app can show: its one open calendar entry, or
    the weekly-service date it will take once approved, or nothing yet. Posts answer None."""
    return _placements(auth, [c]).get(c.id)


def _placements(auth: Auth, items: list[ContentItem], revnums: dict[int, int] | None = None) -> dict[int, dict]:
    from ..series import reserved_for

    scope = auth.scope
    services = [c for c in items if c.kind == "broadcast" and c.media_id]
    if not services:
        return {}
    entries = scope.all(CalendarEntry, CalendarEntry.content_id.in_([c.id for c in services]),
                        CalendarEntry.status != "cancelled", order_by=CalendarEntry.scheduled_at)
    by_content = defaultdict(list)
    for e in entries:
        by_content[e.content_id].append(e)
    if revnums is None:
        revnums = {r.id: r.rev for r in scope.columns(Revision, Revision.id.in_({e.revision_id for e in entries}),
                                                  fields=(Revision.id, Revision.rev))} if entries else {}
    ids = {c.series_id for c in services if c.series_id}
    series = {s.id: s for s in scope.all(Series, Series.id.in_(ids))} if ids else {}
    waiting = {c.series_id for c in services if c.series_id in series and not by_content[c.id]}
    held = reserved_for(scope, waiting)
    slots = defaultdict(list)
    if waiting:
        for x in scope.all(Slot, Slot.series_id.in_(waiting), Slot.status == "open", order_by=Slot.scheduled_at):
            slots[x.series_id].append(x)
    return {c.id: _placement(c, by_content[c.id], revnums, series.get(c.series_id), slots[c.series_id], held) for c in services}


def _placement(c: ContentItem, entries: list[CalendarEntry], revnums: dict[int, int], s: Series | None,
               slots: list[Slot], held: set[int]) -> dict:
    if entries:
        # A waiting entry wins. Otherwise a service has already gone out (or tried to), so never project a second date.
        e = next((x for x in entries if x.status in OPEN_ENTRY), entries[-1])
        out = {"state": e.status, "at": as_utc(e.scheduled_at).isoformat(), "entry_id": e.id, "rev": revnums.get(e.revision_id),
               "series": s.name if s else None, "destinations": e.destinations, "privacy": e.privacy}
        if e.status not in OPEN_ENTRY:
            out.update(state="aired", status=e.status)
        return out
    if not s or s.removed_at:
        return {"state": "none"}
    floor = as_utc(c.not_before) if c.not_before else None
    for x in slots:
        if c.slot_id == x.id or (not c.slot_id and x.id not in held and (floor is None or as_utc(x.scheduled_at) >= floor)):
            return {"state": "waiting", "at": as_utc(x.scheduled_at).isoformat(), "slot_id": x.id, "series": s.name,
                    "destinations": s.destinations or [], "privacy": s.privacy, "paused": not s.active}
    return {"state": "no_date", "series": s.name}


def _thumbnail(auth: Auth, media_id: int | None) -> int | None:
    if media_id is None:
        return None
    m = auth.scope.get(MediaItem, media_id)
    if not m or m.removed_at or m.content_type not in ("image/jpeg", "image/png"):
        raise HTTPException(422, "A thumbnail is a JPEG or PNG picture from the library")
    return m.id


def find_revision(auth: Auth, content_id: int, rev: int) -> Revision:
    r = auth.scope.one(Revision, Revision.content_id == content_id, Revision.rev == rev)
    if not r:
        raise HTTPException(404, "No such revision")
    return r


@router.get("")
def list_content(auth: Auth = Depends(current), compact: bool = False):
    return _rows(auth, auth.scope.all(ContentItem, order_by=ContentItem.id.desc()), all_items=True, compact=compact)


@router.post("", status_code=201)
def create(body: ContentIn, request: Request, auth: Auth = Depends(require("content.write"))):
    if body.compose_version is not None:
        from ..workspace import write
        # Consume the private draft and create the shared post in one transaction.
        write(auth, "compose", {}, body.compose_version, private=True)
    if body.kind not in KINDS:
        raise HTTPException(422, "Unknown kind")
    if body.series_id is not None:
        _series_for(auth, body.kind, body.series_id)
    if body.media_id is not None and (lambda mm: not mm or mm.removed_at)(auth.scope.get(MediaItem, body.media_id)):
        raise HTTPException(422, "No such library item")
    thumb = _thumbnail(auth, body.thumbnail_id)
    check_versions(body.data)
    plan_id = None
    if body.plan_id is not None:
        p = auth.scope.get(ContentPlan, body.plan_id)
        if p is None or p.archived_at:
            raise HTTPException(422, "No such plan")
        plan_id = p.id
    elif body.kind == "post" or body.plan is not None:
        plan_id = plans.single_for(auth.scope, body.title, body.plan, auth.user.id).id
    mode, version = None, None
    if body.kind == 'broadcast' and body.thumbnail_default_version is not None and 'thumbnail_id' not in body.model_fields_set:
        thumb = _inherit(auth, request, body.thumbnail_default_version, allow_empty=True)
        mode = 'inherit' if thumb is not None else 'leave_unchanged'
        version = body.thumbnail_default_version if thumb is not None else None
    c = auth.scope.add(ContentItem(kind=body.kind, title=body.title, media_id=body.media_id, series_id=body.series_id,
                                   created_by=auth.user.id, plan_id=plan_id))
    auth.scope.add(Revision(content_id=c.id, rev=1, body=body.body, data=body.data, thumbnail_id=thumb,
                            upcoming_thumbnail_mode=mode, thumbnail_default_version=version, author_id=auth.user.id))
    if body.suggest_time and c.kind == "post":
        from .. import postplan
        postplan.prefill(auth.scope, c, "post", window=auth.scope.get(ContentPlan, plan_id))
    auth.scope.audit("content.create", str(c.id), kind=c.kind)
    result = detail(auth, c)
    if body.kind == 'broadcast' and body.thumbnail_default_version is not None:
        auth.scope.db.commit()
    return result


def _inherit(auth: Auth, request: Request, version: int, allow_empty: bool = False) -> int | None:
    # Lock settings until the reviewed choice has been snapshotted.
    result = auth.scope.db.execute(update(Organization).where(
        Organization.id == auth.org_id, Organization.thumbnail_settings_version == version
    ).values(thumbnail_settings_version=Organization.thumbnail_settings_version))
    if result.rowcount != 1:
        raise HTTPException(409, "Thumbnail settings changed; refresh and review")
    org = auth.scope.db.get(Organization, auth.org_id)
    if org.upcoming_thumbnail_id is None:
        if allow_empty:
            return None
        raise HTTPException(422, "There is no workspace default")
    return validate_image(auth, request, org.upcoming_thumbnail_id)


def _series_for(auth: Auth, kind: str, series_id: int) -> None:
    s = auth.scope.get(Series, series_id)
    if not s or s.removed_at:
        raise HTTPException(422, "No such series")
    if kind != "broadcast":
        raise HTTPException(422, "Only a live broadcast can be meant for a recurring service")


VIDEO_EXT = ("mp4", "m4v", "mov", "mkv", "webm", "ts", "mpg", "mpeg")


@router.post("/from-media", status_code=201)
def use_as_service(body: ServiceIn, request: Request, auth: Auth = Depends(require("content.write"))):
    """An uploaded video becomes a live service: the same kind of item a streambox recording becomes, so it goes through
    the same approval and the same calendar. It is only ever a draft here: a person still approves it (Admin)."""
    from ..broadcast.tools import find_tool, live_problem, probe_codecs
    from .. import series as svc

    auth.scope.lock_media(body.media_id)  # a double tap waits here, then finds the first one's draft below
    m = auth.scope.get(MediaItem, body.media_id)
    if m is None or m.removed_at:
        raise HTTPException(404, "No such library item")
    is_video = (m.content_type or "").startswith("video/") or m.filename.lower().rsplit(".", 1)[-1] in VIDEO_EXT
    sound = request.app.state.broadcaster.sound_only(m)  # a recorded study with no picture airs as its cinematic version
    if m.parent_id is not None or not (is_video or sound):
        raise HTTPException(422, "Only an uploaded video or sound recording can be used as a service")
    for c in auth.scope.all(ContentItem, ContentItem.media_id == m.id, ContentItem.kind == "broadcast", ContentItem.archived_at.is_(None)):
        return {**detail(auth, c), "created": False}
    series = slot = None
    if body.slot_id is not None:
        if not _can(auth.role, "schedule.edit"):
            raise HTTPException(403, "Only owners, admins and producers can pick a service")
        slot = auth.scope.get(Slot, body.slot_id)
        if slot is None or slot.status != "open" or as_utc(slot.scheduled_at) <= now():
            raise HTTPException(409, "That date is no longer open")
        body.series_id = slot.series_id
    if body.series_id is not None:
        if not _can(auth.role, "schedule.edit"):
            raise HTTPException(403, "Only owners, admins and producers can pick a service")
        _series_for(auth, "broadcast", body.series_id)
        series = auth.scope.get(Series, body.series_id)
        if slot:
            from .series import _slot_row
            row = _slot_row(auth, slot)
            if not series.active or (body.expected_key is not None and row["details_key"] != body.expected_key):
                raise HTTPException(409, "The date changed. Reopen it and choose the recording again.")
            if row["chosen"] and body.expected_key is None:
                raise HTTPException(409, "A recording is already chosen. Change the video from Services.")
            if row["chosen"]:
                auth.scope.get(ContentItem, row["chosen"]["content_id"]).slot_id = None
    if m.kind != "recording":
        m.kind = "recording"  # an upload whose type the browser didn't name
    tz = svc.org_tz(auth.scope.db, auth.scope.org_id)
    prepared_title, description = svc.slot_words(series, slot, tz) if slot else (None, series.default_description if series else "")
    title = body.title.strip()
    if not title:
        from ..broadcast.engine import SOUND_EXT
        stem = m.title.rsplit(".", 1)[0] if m.title.lower().endswith(tuple("." + e for e in VIDEO_EXT + SOUND_EXT)) else m.title
        title = prepared_title or stem
    c = auth.scope.add(ContentItem(kind="broadcast", title=title[:300], media_id=m.id, series_id=series.id if series else None,
                                   not_before=(as_utc(slot.scheduled_at) - timedelta(minutes=1)) if slot else None,
                                   slot_id=slot.id if slot else None, created_by=auth.user.id))
    speaker = (slot.prefill_speaker if slot else None) or (series.default_speaker if series else None)
    auth.scope.add(Revision(content_id=c.id, rev=1, body=description or "",
                            airs=series.air_defaults if series else None, data={"speaker": speaker} if speaker else {}, author_kind="upload", author_id=auth.user.id))
    auth.scope.audit("content.from_media", str(c.id), media_id=m.id, series=series.id if series else None, slot=slot.id if slot else None)
    problem = "Sound only: make its cinematic version and approve that to air it." if sound else \
        live_problem(probe_codecs(find_tool("ffprobe", request.app.state.settings.ffprobe), media_path(request.app.state.settings.media_dir, m)))
    if series is not None:
        svc.tick_org(auth.scope, request.app.state.broadcaster)
    result = {**detail(auth, c), "created": True, "format_problem": problem or None}
    auth.scope.db.commit()
    return result


@router.put("/{content_id}/series")
def tag_series(content_id: int, body: SeriesTag, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """Meant for this recurring service: once it is approved, the series puts it in the next empty week."""
    c = _open(auth, content_id)
    if body.series_id is not None:
        _series_for(auth, c.kind, body.series_id)
    if body.series_id != c.series_id:
        c.slot_id = None  # a date chosen in another schedule no longer applies
    c.series_id = body.series_id
    auth.scope.audit("content.series", str(c.id), series=body.series_id)
    if body.series_id is not None:
        from .. import series as svc

        svc.tick_org(auth.scope, request.app.state.broadcaster)
    return detail(auth, c)


@router.get("/{content_id}")
def get_content(content_id: int, auth: Auth = Depends(current)):
    c = auth.scope.get(ContentItem, content_id)
    if not c:
        raise HTTPException(404, "Not found")
    return detail(auth, c)


@router.post("/{content_id}/archive")
def archive(content_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """Puts content away. Anything still scheduled for it is cancelled and work queued for it is dropped.
    Nothing is deleted, and nothing is archived while it is being sent or is on air."""
    c = auth.scope.get(ContentItem, content_id)
    if not c:
        raise HTTPException(404, "Not found")
    if c.archived_at:
        return detail(auth, c)
    entries = auth.scope.all(CalendarEntry, CalendarEntry.content_id == c.id)
    if any(e.status == "publishing" for e in entries):
        raise HTTPException(409, "It's being sent right now. Archive it once that's done")
    for e in entries:
        b = auth.scope.one(Broadcast, Broadcast.entry_id == e.id)
        if b and b.status in ("starting", "live", "finalizing", "recovery_required"):
            raise HTTPException(409, "Its broadcast is on air or needs a decision. Archive it once that's settled")
    cancelled = 0
    for e in entries:
        if e.status in ("scheduled", "held"):
            e.status, e.note = "cancelled", "Cancelled because the content was archived"
            request.app.state.broadcaster.sync_entry(auth.scope, e)
            cancelled += 1
    for j in auth.scope.all(Job, Job.status.in_(("queued", "leased"))):
        if (j.subject or {}).get("content_id") == c.id:
            j.status, j.lease_until, j.error = "canceled", None, "The content was archived"
    c.archived_at = now()
    auth.scope.audit("content.archive", str(c.id), entries_cancelled=cancelled)
    return detail(auth, c)


@router.post("/{content_id}/restore")
def restore(content_id: int, auth: Auth = Depends(require("schedule.edit"))):
    """Brings archived content back. Cancelled entries stay cancelled: schedule it again if it should go out."""
    c = auth.scope.get(ContentItem, content_id)
    if not c:
        raise HTTPException(404, "Not found")
    if c.archived_at:
        c.archived_at = None
        auth.scope.audit("content.restore", str(c.id))
    return detail(auth, c)


def never_went_out(auth: Auth, entries: list[CalendarEntry]) -> str | None:
    """Why this content can't be deleted for good, or None. Anything with a receipt or an airing keeps its history."""
    ids = [e.id for e in entries]
    if not ids:
        return None
    if auth.scope.one(Delivery, Delivery.entry_id.in_(ids)):
        return "It was sent to a channel, so its receipts stay. It remains archived"
    for b in auth.scope.all(Broadcast, Broadcast.entry_id.in_(ids)):
        if b.started_at or b.status not in ("scheduled", "canceled"):
            return "It went on air (or was getting ready to), so its receipts stay. It remains archived"
    return None


@router.delete("/{content_id}")
def delete_for_good(content_id: int, request: Request, auth: Auth = Depends(require("content.delete"))):
    """Erases archived content that never went out: its words, revisions, approvals, cancelled schedule entries and
    the files only it used. Content with a receipt or an airing can't be deleted (409): that history stays true.
    The audit trail keeps a line saying who deleted what."""
    from .library import in_use  # library imports this module's siblings

    auth.scope.lock_content(content_id)
    c = auth.scope.get(ContentItem, content_id)
    if not c:
        raise HTTPException(404, "Not found")
    if not c.archived_at:
        raise HTTPException(409, "Archive it first. Only archived content can be deleted for good")
    entries = auth.scope.all(CalendarEntry, CalendarEntry.content_id == c.id)
    if any(e.status in ("publishing",) for e in entries):
        raise HTTPException(409, "It's being sent right now")
    if why := never_went_out(auth, entries):
        raise HTTPException(409, why)
    db = auth.scope.db
    revs = auth.scope.all(Revision, Revision.content_id == c.id)
    candidates = {m for m in [c.media_id] + [x for r in revs for x in (r.media_id, r.thumbnail_id, r.replay_thumbnail_id)] if m}
    title, kind, n_revs = c.title, c.kind, len(revs)
    ids = [e.id for e in entries]
    for b in auth.scope.all(Broadcast, Broadcast.entry_id.in_(ids)) if ids else []:
        for d in auth.scope.all(BroadcastDestination, BroadcastDestination.broadcast_id == b.id):
            db.delete(d)
        db.delete(b)
    for x in auth.scope.all(Slot, Slot.entry_id.in_(ids)) if ids else []:
        x.entry_id = None
    for f in auth.scope.all(StreamboxFeed, StreamboxFeed.content_id == c.id):
        f.content_id = None
    db.flush()
    for e in entries:
        db.delete(e)
    db.flush()
    for r in revs:
        for a in auth.scope.all(Approval, Approval.revision_id == r.id):
            db.delete(a)
    db.flush()
    for r in revs:
        db.delete(r)
    db.flush()
    from ..models import StudioOrigin, WorkRequest
    for origin in auth.scope.all(StudioOrigin, StudioOrigin.content_id == c.id):
        db.delete(origin)
    for thread in auth.scope.all(WorkRequest, WorkRequest.content_id == c.id):
        db.delete(thread)
    db.delete(c)
    db.flush()
    removed, kept = 0, 0
    for mid in sorted(candidates):
        m = auth.scope.get(MediaItem, mid)
        if m is None:
            continue
        # A design's picture is a reusable thumbnail: it stays in the library with its design.
        if auth.scope.one(Design, Design.media_id == mid) or in_use(auth.scope, mid):
            kept += 1
            continue
        for child in auth.scope.all(MediaItem, MediaItem.parent_id == mid):  # transcripts, clips and pictures made from it
            if not in_use(auth.scope, child.id):
                media_path(request.app.state.settings.media_dir, child).unlink(missing_ok=True)
                db.delete(child)
                removed += 1
        for f in auth.scope.all(StreamboxFeed, StreamboxFeed.media_id == mid):
            f.media_id = None
        media_path(request.app.state.settings.media_dir, m).unlink(missing_ok=True)
        db.delete(m)
        removed += 1
    auth.scope.audit("content.delete", str(content_id), title=title, kind=kind, revisions=n_revs, entries=len(entries),
                     files_removed=removed, files_kept=kept)
    return {"ok": True, "files_removed": removed, "files_kept": kept}


@router.post("/delete-archived")
def delete_all_archived(request: Request, auth: Auth = Depends(require("content.delete"))):
    """Delete for good every archived item that can be: one that never went out and isn't being sent. The rest stays
    archived (its receipts are history) and is counted. Each item is its own savepoint, so one refusal changes nothing."""
    deleted, kept, files = 0, 0, 0
    for c in auth.scope.all(ContentItem, ContentItem.archived_at.is_not(None)):
        try:
            with auth.scope.db.begin_nested():
                r = delete_for_good(c.id, request, auth)
        except HTTPException:
            kept += 1
            continue
        deleted += 1
        files += r["files_removed"]
    return {"ok": True, "deleted": deleted, "kept": kept, "files_removed": files}


def _open(auth: Auth, content_id: int) -> ContentItem:
    c = auth.scope.get(ContentItem, content_id)
    if not c:
        raise HTTPException(404, "Not found")
    if c.archived_at:
        raise HTTPException(409, "This is archived. Restore it first")
    return c


@router.post("/{content_id}/revisions", status_code=201)
def edit(content_id: int, body: RevisionIn, auth: Auth = Depends(require("content.write"))):
    result = edit_in_transaction(content_id, body, auth)
    auth.scope.db.commit()  # a wizard advancing to the next step must immediately see the revision
    return result


def edit_in_transaction(content_id: int, body: RevisionIn, auth: Auth):
    """An edit never changes an existing revision. It writes the next one, which needs approval again."""
    auth.scope.lock_content(content_id)  # two saves at once make revisions N+1 and N+2, never two N+1s
    c = _open(auth, content_id)
    prev = _latest(auth, c.id)
    if body.expected_rev is not None and body.expected_rev != prev.rev:
        raise HTTPException(409, "Another version was saved. Check the latest words before saving again.")
    title = prev.title
    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(422, "Give it a title")
        if len(title) > 300:
            raise HTTPException(422, "Keep the title under 300 characters")
        if title == title_of(c, prev) and prev.title is None:
            title = None  # unchanged: an older revision's title still comes from the item
    check_versions(body.data)
    media = prev.media_id
    if "media_id" in body.model_fields_set:
        if c.kind != "post":
            raise HTTPException(422, "Only a post's picture can be changed here")
        if body.media_id is not None:
            m = auth.scope.get(MediaItem, body.media_id)
            if m is None or m.removed_at or not ((m.content_type or "").startswith(("image/", "video/")) or m.kind in ("image", "clip", "recording")):
                raise HTTPException(422, "A post's picture is a picture or video from the library")
            if m.offloaded_at:
                raise HTTPException(409, "That file is on the NAS. Bring it back first")
        media = body.media_id
    if body.data is None and body.body == prev.body and title == prev.title and "thumbnail_id" not in body.model_fields_set \
            and media == prev.media_id:
        return detail(auth, c)  # nothing changed: no new revision to approve again
    if body.withdraw:
        if not _can(auth.role, "schedule.edit"):
            raise HTTPException(403, "Only a scheduler can withdraw a post.")
        selected = body.withdraw
        e = auth.scope.get(CalendarEntry, selected.id)
        if (not e or c.kind != "post" or e.content_id != c.id or e.status not in ("scheduled", "held")
                or body.expected_rev != prev.rev or find_revision(auth, c.id, selected.rev).id != e.revision_id
                or selected.scheduled_at.tzinfo is None or as_utc(e.scheduled_at) != selected.scheduled_at
                or e.destinations != selected.destinations or auth.scope.one(Delivery, Delivery.entry_id == e.id)):
            raise HTTPException(409, "The scheduled post changed. Reopen the calendar before editing.")
        # This runs under lock_content. Saving and withdrawing must succeed or roll back together.
        e.status, e.note = "cancelled", None
        c.plan_purpose = c.plan_purpose or "post"
        c.suggest_at, c.suggest_channels = e.scheduled_at, list(e.destinations)
        auth.scope.audit("calendar.withdraw", str(e.id), content=c.id, rev=selected.rev)
    thumb = _thumbnail(auth, body.thumbnail_id) if "thumbnail_id" in body.model_fields_set else prev.thumbnail_id
    mode, version = prev.upcoming_thumbnail_mode, prev.thumbnail_default_version
    if mode is not None and 'thumbnail_id' in body.model_fields_set and thumb != prev.thumbnail_id:
        mode, version = ('custom' if thumb is not None else 'leave_unchanged'), None
    # A rendered clip and its thumbnail stay with the words: changing the caption keeps both, and all need approval again.
    auth.scope.add(Revision(content_id=c.id, rev=prev.rev + 1, body=body.body, title=title, data=prev.data if body.data is None else body.data,
                            media_id=media, thumbnail_id=thumb, upcoming_thumbnail_mode=mode,
                            thumbnail_default_version=version, replay_thumbnail_id=prev.replay_thumbnail_id,
                            replay_thumbnail_intent=prev.replay_thumbnail_intent, author_id=auth.user.id))
    auth.scope.audit("content.edit", str(c.id), rev=prev.rev + 1, **({"picture": media} if media != prev.media_id else {}))
    addons.emit(auth.scope, "revision.created", content_id=c.id, rev=prev.rev + 1, by="user")
    return detail(auth, c)


def _latest(auth: Auth, content_id: int) -> Revision:
    return max(auth.scope.all(Revision, Revision.content_id == content_id), key=lambda r: r.rev)


def _cover_tuple(r: Revision) -> tuple:
    return (r.thumbnail_id, r.upcoming_thumbnail_mode, r.thumbnail_default_version,
            r.replay_thumbnail_id, r.replay_thumbnail_intent)


def _retry_matches(body: CoversIn, old: Revision, new: Revision) -> bool:
    if (new.body, new.data, new.media_id) != (old.body, old.data, old.media_id):
        return False
    fields = body.model_fields_set
    mode = body.upcoming_mode if 'upcoming_mode' in fields else old.upcoming_thumbnail_mode
    if 'upcoming_mode' not in fields:
        upcoming_ok = (new.thumbnail_id, new.upcoming_thumbnail_mode, new.thumbnail_default_version) == _cover_tuple(old)[:3]
    elif mode == 'inherit':
        upcoming_ok = (new.upcoming_thumbnail_mode == mode and new.thumbnail_id is not None and
                       new.thumbnail_default_version == body.thumbnail_default_version)
    elif mode == 'custom':
        upcoming_ok = (new.upcoming_thumbnail_mode == mode and new.thumbnail_id == body.upcoming_thumbnail_id and
                       new.thumbnail_default_version is None)
    else:
        upcoming_ok = (new.upcoming_thumbnail_mode == mode and new.thumbnail_id is None and new.thumbnail_default_version is None)
    replay = body.replay_thumbnail_id if 'replay_thumbnail_id' in fields else old.replay_thumbnail_id
    return upcoming_ok and new.replay_thumbnail_id == replay and new.replay_thumbnail_intent == ('draft_only' if replay is not None else None)


@router.put('/{content_id}/covers')
def covers(content_id: int, body: CoversIn, request: Request, auth: Auth = Depends(require('content.write'))):
    auth.scope.lock_content(content_id)
    c = _open(auth, content_id)
    prev = _latest(auth, c.id)
    fields = body.model_fields_set
    if 'upcoming_mode' in fields and body.upcoming_mode is None:
        raise HTTPException(422, 'Choose an upcoming mode')
    if 'upcoming_mode' not in fields and ('upcoming_thumbnail_id' in fields or 'thumbnail_default_version' in fields):
        raise HTTPException(422, 'Choose an upcoming mode')
    if body.upcoming_mode == 'inherit' and (c.kind != 'broadcast' or body.thumbnail_default_version is None or 'upcoming_thumbnail_id' in fields):
        raise HTTPException(422, 'Inherit requires a broadcast and reviewed settings version')
    if body.upcoming_mode == 'custom' and (body.upcoming_thumbnail_id is None or 'thumbnail_default_version' in fields):
        raise HTTPException(422, 'Custom requires an image')
    if body.upcoming_mode == 'leave_unchanged' and ('upcoming_thumbnail_id' in fields or 'thumbnail_default_version' in fields):
        raise HTTPException(422, 'Leave unchanged does not take an image or settings version')
    if 'replay_thumbnail_id' in fields and c.kind != 'broadcast':
        raise HTTPException(422, 'Replay is only available for broadcasts')
    if prev.rev != body.expected_rev:
        if prev.rev == body.expected_rev + 1:
            old = find_revision(auth, c.id, body.expected_rev)
            if _retry_matches(body, old, prev):
                result = detail(auth, c)
                auth.scope.db.commit()
                return result
        raise HTTPException(409, 'Content changed; refresh and review')
    thumb, mode, version, replay, intent = _cover_tuple(prev)
    if body.upcoming_mode == 'inherit':
        thumb, mode, version = _inherit(auth, request, body.thumbnail_default_version), 'inherit', body.thumbnail_default_version
    elif body.upcoming_mode == 'custom':
        thumb, mode, version = validate_image(auth, request, body.upcoming_thumbnail_id), 'custom', None
    elif body.upcoming_mode == 'leave_unchanged':
        thumb, mode, version = None, 'leave_unchanged', None
    if 'replay_thumbnail_id' in fields:
        replay = validate_image(auth, request, body.replay_thumbnail_id) if body.replay_thumbnail_id is not None else None
        intent = 'draft_only' if replay is not None else None
    if (thumb, mode, version, replay, intent) == _cover_tuple(prev):
        result = detail(auth, c)
        auth.scope.db.commit()
        return result
    auth.scope.add(Revision(content_id=c.id, rev=prev.rev + 1, body=prev.body, title=prev.title, data=prev.data, media_id=prev.media_id,
                            thumbnail_id=thumb, upcoming_thumbnail_mode=mode, thumbnail_default_version=version,
                            replay_thumbnail_id=replay, replay_thumbnail_intent=intent, author_id=auth.user.id))
    auth.scope.audit('content.covers', str(c.id), rev=prev.rev + 1)
    addons.emit(auth.scope, 'revision.created', content_id=c.id, rev=prev.rev + 1, by='user')
    result = detail(auth, c)
    auth.scope.db.commit()
    return result


def _clip_profile(auth: Auth, c: ContentItem, rec: MediaItem) -> dict:
    from .. import church
    from ..models import StudioOrigin

    scope = auth.scope
    origin = scope.one(StudioOrigin, StudioOrigin.content_id == c.id)
    filters = [ContentItem.kind == "broadcast", ContentItem.media_id == rec.id, ContentItem.archived_at.is_(None)]
    if origin:
        filters.append(ContentItem.id == origin.source_id)
    service = scope.one(ContentItem, *filters, order_by=ContentItem.id.desc())
    series = scope.get(Series, service.series_id) if service and service.series_id else None
    study = bool(series and series.kind == "study")
    brand = church.view(scope.db.get(Organization, scope.org_id))["broadcast_name"]
    return {"style": "study" if study else "speaker", "broadcast_name": brand,
            "video": rec.content_type.startswith("video/")}


@router.get("/{content_id}/clip-profile")
def clip_profile(content_id: int, auth: Auth = Depends(require("jobs.create"))):
    c = _open(auth, content_id)
    data = _latest(auth, c.id).data or {}
    rec = auth.scope.get(MediaItem, (data.get("ai") or {}).get("recording_id") or 0)
    if not rec or rec.kind != "recording" or rec.removed_at:
        raise HTTPException(404, "Recording unavailable")
    return _clip_profile(auth, c, rec)


@router.post("/{content_id}/clip", status_code=201)
def make_clip(content_id: int, body: ClipIn, request: Request, auth: Auth = Depends(require("jobs.create"))):
    """Queues the video for a clip post: this moment of its recording, cut and framed by the clips add-on.
    The video comes back as the post's next revision, which a person approves like any other."""
    c = _open(auth, content_id)
    last = _latest(auth, c.id)
    ai = last.data.get("ai") if isinstance(last.data, dict) and isinstance(last.data.get("ai"), dict) else {}
    rec = auth.scope.get(MediaItem, ai.get("recording_id") or 0) if ai.get("recording_id") else None
    if rec is None or rec.kind != "recording" or rec.removed_at:
        raise HTTPException(422, "This post isn't a moment from a recording")
    if body.format not in CLIP_FORMATS:
        raise HTTPException(422, "Choose vertical, square or landscape")
    start, end = round(max(0.0, body.start), 2), round(body.end, 2)
    if end - start < CLIP_MIN_S:
        raise HTTPException(422, f"A clip needs at least {int(CLIP_MIN_S)} seconds")
    if end - start > CLIP_MAX_S:
        raise HTTPException(422, "Keep clips under 3 minutes")
    from .. import service_source
    if not service_source.for_recording(auth.scope, rec.id, request.app.state.settings).allows(start, end):
        raise HTTPException(409, "Choose a clip inside the reviewed start and end, outside every hidden section.")
    if "clip" not in addons.registered_kinds(auth.scope):
        raise HTTPException(409, "Turn on the Clips add-on first")
    subject = {"content_id": c.id, "recording_id": rec.id}
    for j in auth.scope.all(Job, Job.kind == "clip", Job.status.in_(("queued", "leased"))):
        if j.subject == subject:  # a newer cut replaces one still waiting or rendering
            j.status, j.lease_until, j.error = "canceled", None, "Replaced by a newer cut"
    payload = {"start": start, "end": end, "format": body.format, "captions": body.captions,
               "rev": last.rev, "title": c.title}
    if body.format == "vertical":
        profile = _clip_profile(auth, c, rec)
        payload.update(style=profile["style"], broadcast_name=profile["broadcast_name"],
                       pan=body.pan if profile["style"] == "speaker" else 0.5)
    j = addons.enqueue(auth.scope, "clip", subject, payload)
    auth.scope.audit("content.clip", str(c.id), job=j.id)
    return {"job_id": j.id, "status": j.status}


def follow_approval(auth: Auth, bcaster, c: ContentItem, r: Revision) -> int:  # noqa: ANN001
    """A person approved a newer revision of something already on the calendar: what goes out is now that revision.
    Only entries still waiting move (a held one keeps waiting for its new time); anything that started, was sent or
    is on air keeps the revision it went out with. Returns how many entries moved."""
    moved = 0
    for e in auth.scope.all(CalendarEntry, CalendarEntry.content_id == c.id, CalendarEntry.status.in_(("scheduled", "held"))):
        cur = auth.scope.get(Revision, e.revision_id)
        if cur is not None and cur.rev >= r.rev:
            continue
        bc = auth.scope.one(Broadcast, Broadcast.entry_id == e.id)
        if bc is not None and bc.status not in ("scheduled", "priming", "primed", "canceled"):
            continue
        e.revision_id = r.id
        if e.status == "scheduled":
            bcaster.sync_entry(auth.scope, e)  # a live event set up with the old words is set up again with these
        auth.scope.audit("calendar.follow", str(e.id), content=c.id, rev=r.rev, was=cur.rev if cur else None)
        moved += 1
    return moved


def prepare_approval(auth: Auth, request: Request, c: ContentItem, rev: Revision) -> None:
    """After commit, prebuild only if this service actually needs additional files."""
    from .. import airs as program_airs, approved_program
    from .program import _open_broadcasts
    snapshot = approved_program.saved(auth.scope, rev)
    if snapshot and (snapshot["assets"] or snapshot["presets"] or program_airs.hides(auth.scope.db, c.org_id, c.id)):
        request.app.state.broadcaster.prepare_soon(_open_broadcasts(auth, c.id))


class ReviewIn(BaseModel):
    review_key: str | None = Field(default=None, max_length=64)
    timings_checked: bool = False


def record_approval(auth: Auth, request: Request, c: ContentItem, r: Revision, review: ReviewIn) -> bool:
    """The caller holds the write lock. Both review and the schedule wizard approve exactly what was checked."""
    from .. import approved_program, services

    if not _can(auth.role, "content.approve"):
        raise HTTPException(403, "Only an Admin can approve this version")
    if auth.scope.one(Approval, Approval.revision_id == r.id):
        return False  # a retried approval never moves an entry backwards
    if r.rev != _latest(auth, c.id).rev:
        raise HTTPException(409, "A newer revision is waiting. Review that version before approving.")
    from ..creative import blocked
    if blocked(auth.scope, request.app.state.settings, c.id, r):
        raise HTTPException(409, "Check the studio source. A clip must finish rendering and the transcript must still match.")
    snapshot = None
    if services.is_service(c):
        snapshot = approved_program.resolve(auth.scope, request.app.state.settings, c, r)
        if review.review_key is not None and review.review_key != approved_program.review_key(auth.scope, c, r, snapshot, airs(auth, c)):
            raise HTTPException(409, "The program, hidden sections or date changed. Review the service again.")
        if approved_program.needs_timing_check(auth.scope, c, r) and not (review.review_key and review.timings_checked):
            raise HTTPException(409, "The video changed. Check the start, end and hidden sections on this recording before approving.")
    auth.scope.add(Approval(revision_id=r.id, approved_by=auth.user.id, air_snapshot=snapshot))
    from .. import share
    share.on_approval(auth.scope, r)
    auth.scope.audit("content.approve", str(c.id), rev=r.rev, **({"timings_checked": True} if review.timings_checked else {}))
    addons.emit(auth.scope, "revision.approved", content_id=c.id, rev=r.rev)
    return True


@router.post("/{content_id}/revisions/{rev}/approve")
def approve(content_id: int, rev: int, request: Request, body: ReviewIn | None = None,
            auth: Auth = Depends(require("content.approve"))):
    auth.scope.lock_content(content_id)
    c = _open(auth, content_id)
    r = find_revision(auth, content_id, rev)
    prepare = False
    reviewed = airs(auth, c) if body and body.review_key else None
    if record_approval(auth, request, c, r, body or ReviewIn()):
        follow_approval(auth, request.app.state.broadcaster, c, r)
        prepare = c.kind == "broadcast" and bool(c.media_id)
        if c.series_id is not None:
            from .. import series as svc
            svc.tick_org(auth.scope, request.app.state.broadcaster)
            if reviewed and reviewed["state"] in ("waiting", "no_date"):
                placed = airs(auth, c)
                if placed["state"] == "scheduled" and any(placed.get(k) != reviewed.get(k) for k in ("at", "destinations", "privacy")):
                    raise HTTPException(409, "That date or its channels changed. Review the service again.")
    result = detail(auth, c)
    auth.scope.db.commit()
    if prepare:
        prepare_approval(auth, request, c, r)
    return result
