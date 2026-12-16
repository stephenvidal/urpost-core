from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import addons, offload, uploads
from ..deps import Auth, current, get_db, require
from ..models import BrandKit, Broadcast, CalendarEntry, ContentItem, Delivery, Design, DesignTemplate, Job, MediaItem, Organization, Revision, Upload
from ..scope import Scope
from ..storage import media_path

router = APIRouter(prefix="/api/library", tags=["library"])

KINDS = ("recording", "image", "document", "file")


def media_row(m: MediaItem, design_id: int | None = None, restoring: bool = False, moving: bool = False) -> dict:
    return {
        "keep": bool(m.keep), "offloaded": m.offloaded_at is not None, "restoring": restoring, "moving": moving,
        "id": m.id, "kind": m.kind, "title": m.title, "filename": m.filename,
        "content_type": m.content_type, "size": m.size, "sha256": m.sha256,
        "parent_id": m.parent_id, "created_at": m.created_at.isoformat(),
        "generated": bool(m.generated), "alt": m.alt,
        "design_id": design_id,  # set when this is the picture a design last saved: it can be opened and changed
    }


_row = media_row


def in_use(scope: Scope, media_id: int) -> str | None:
    """What still needs this file, in words, or None. A design's own picture doesn't count: deleting it deletes the design."""
    org = scope.db.get(Organization, scope.org_id)
    if org and org.upcoming_thumbnail_id == media_id:
        return "The workspace default uses this picture"
    from ..approved_program import asset_users
    if asset_users(scope, media_id):
        return "An approved service still needs this file"
    if scope.one(ContentItem, ContentItem.media_id == media_id) or scope.one(Revision, Revision.media_id == media_id):
        return "Content still uses this file"
    if scope.one(Revision, Revision.thumbnail_id == media_id):
        return "Content uses this picture as its thumbnail"
    if scope.one(Revision, Revision.replay_thumbnail_id == media_id):
        return "Content uses this picture for replay"
    if scope.one(BrandKit, BrandKit.logo_media_id == media_id):
        return "The brand kit uses this logo"
    from .. import program

    slot = program.uses(scope.db, scope.org_id, media_id)
    if slot:
        return slot
    from .. import blackout

    slot = blackout.uses(scope.db, scope.org_id, media_id)
    if slot:
        return slot
    from .designs import media_refs  # designs import this module

    if any(media_id in media_refs(d.doc or {}) for d in scope.all(Design)):
        return "A design uses this picture"
    if any(media_id in media_refs(t.doc or {}) for t in scope.all(DesignTemplate)):
        return "A template uses this picture"
    return None


def _designs_by_image(scope: Scope) -> dict[int, int]:
    return {d.media_id: d.id for d in scope.all(Design) if d.media_id}


def _path(request: Request, m: MediaItem):
    return media_path(request.app.state.settings.media_dir, m)


@router.get("")
def list_media(auth: Auth = Depends(current)):
    designs = _designs_by_image(auth.scope)
    coming = {j.subject.get("media_id") for j in auth.scope.all(Job, Job.kind == "restore", Job.status.in_(("queued", "leased")))}
    going = {j.subject.get("media_id") for j in auth.scope.all(Job, Job.kind == "offload", Job.status.in_(("queued", "leased")))}
    return [media_row(m, designs.get(m.id), m.id in coming, m.id in going) for m in auth.scope.all(MediaItem, MediaItem.removed_at.is_(None), order_by=MediaItem.id.desc())]


def _added(auth: Auth, m: MediaItem) -> dict:
    auth.scope.audit("media.add", str(m.id), title=m.title)
    addons.emit(auth.scope, "media.added", media_id=m.id, kind=m.kind, by="user")
    # Nothing is queued for an add-on here: a person asks for a transcript, drafts or clips when they want them.
    return _row(m)


@router.post("", status_code=201)
def upload(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(""),
    kind: str = Form("file"),
    auth: Auth = Depends(require("library.write")),
):
    """A whole file in one request. Fine for small files and scripts; the app sends pieces (below) instead."""
    if kind not in KINDS:
        raise HTTPException(422, "Unknown kind")
    settings = request.app.state.settings
    file.file.seek(0, 2)
    size = file.file.tell()
    file.file.seek(0)
    uploads.check_size(auth.scope, settings, size)
    from ..thumbnail_fit import prepare
    from io import BytesIO
    data, filename, mime = prepare(file.file, size, kind, file.filename or "file", file.content_type or "application/octet-stream")
    if data is not None and len(data) > size:
        uploads.check_size(auth.scope, settings, len(data))
    source = BytesIO(data) if data is not None else file.file
    m = auth.scope.add(
        MediaItem(
            kind=kind, title=title or file.filename or "Untitled", filename=filename,
            content_type=mime, size=len(data) if data is not None else size, created_by=auth.user.id,
        )
    )
    path = _path(request, m)
    path.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with path.open("wb") as out:  # copied a megabyte at a time: a big recording never sits in memory
        for block in iter(lambda: source.read(uploads.MB), b""):
            h.update(block)
            out.write(block)
    m.sha256 = h.hexdigest()
    return _added(auth, m)


# ---- the upload limit ---------------------------------------------------------------------------------------

def _limits(request: Request, auth: Auth) -> dict:
    settings = request.app.state.settings
    org = auth.scope.db.get(Organization, auth.org_id)
    return {
        "upload_limit_mb": uploads.limit_mb(auth.scope, settings),
        "default_mb": settings.upload_limit_mb,
        "custom": bool(org and org.upload_limit_mb),
        "max_mb": uploads.MAX_LIMIT_MB,
        "free_mb": uploads.free_bytes(settings) // uploads.MB,
        "reserve_mb": settings.disk_reserve_mb,
        "chunk_bytes": uploads.CHUNK,
    }


class LimitIn(BaseModel):
    upload_limit_mb: int | None = Field(None, ge=1, le=uploads.MAX_LIMIT_MB)  # None goes back to the default


@router.get("/limits")
def get_limits(request: Request, auth: Auth = Depends(current)):
    return _limits(request, auth)


@router.put("/limits")
def set_limits(body: LimitIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    org = auth.scope.db.get(Organization, auth.org_id)
    org.upload_limit_mb = body.upload_limit_mb
    auth.scope.audit("library.limit", "", upload_limit_mb=body.upload_limit_mb)
    auth.scope.db.flush()
    return _limits(request, auth)


# ---- uploads in pieces --------------------------------------------------------------------------------------

class UploadIn(BaseModel):
    filename: str = Field(min_length=1, max_length=300)
    size: int = Field(gt=0)
    title: str = Field("", max_length=300)
    kind: str = "file"
    content_type: str = Field("", max_length=100)


def _upload_row(u: Upload) -> dict:
    return {"id": u.id, "filename": u.filename, "size": u.size, "received": u.received, "chunk_bytes": uploads.CHUNK}


def _mine(auth: Auth, upload_id: int) -> Upload:
    u = auth.scope.get(Upload, upload_id)
    if not u or u.created_by != auth.user.id:
        raise HTTPException(404, "Not found")
    return u


async def _piece(request: Request) -> bytes:
    """The raw body of one piece, refused before it is read when it says it is bigger than a piece may be."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > uploads.CHUNK:
        raise HTTPException(413, "A piece is at most 8 MB")
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > uploads.CHUNK:
            raise HTTPException(413, "A piece is at most 8 MB")
    return bytes(data)


@router.post("/uploads", status_code=201)
def start_upload(body: UploadIn, request: Request, auth: Auth = Depends(require("library.write"))):
    if body.kind not in KINDS:
        raise HTTPException(422, "Unknown kind")
    u = uploads.start(auth.scope, request.app.state.settings, filename=body.filename, size=body.size,
                      title=body.title, kind=body.kind, content_type=body.content_type)
    return _upload_row(u)


@router.get("/uploads/{upload_id}")
def upload_status(upload_id: int, auth: Auth = Depends(require("library.write"))):
    return _upload_row(_mine(auth, upload_id))


@router.put("/uploads/{upload_id}")
def upload_piece(upload_id: int, offset: int, request: Request, data: bytes = Depends(_piece),
                 auth: Auth = Depends(require("library.write"))):
    u = uploads.append(auth.scope, request.app.state.settings, _mine(auth, upload_id), offset, data)
    return _upload_row(u)


@router.post("/uploads/{upload_id}/finish", status_code=201)
def finish_upload(upload_id: int, request: Request, auth: Auth = Depends(require("library.write"))):
    m = uploads.finish(auth.scope, request.app.state.settings, _mine(auth, upload_id))
    return _added(auth, m)


@router.delete("/uploads/{upload_id}")
def cancel_upload(upload_id: int, request: Request, auth: Auth = Depends(require("library.write"))):
    uploads.cancel(auth.scope, request.app.state.settings, _mine(auth, upload_id))
    return {"ok": True}


@router.get("/{media_id}")
def get_media(media_id: int, auth: Auth = Depends(current)):
    m = auth.scope.get(MediaItem, media_id)
    if not m:
        raise HTTPException(404, "Not found")
    return media_row(m, _designs_by_image(auth.scope).get(m.id), offload.restoring(auth.scope, m.id), offload.moving(auth.scope, m.id))


@router.get("/{media_id}/file")
def get_file(media_id: int, request: Request, inline: bool = False, auth: Auth = Depends(current)):
    m = auth.scope.get(MediaItem, media_id)
    path = _path(request, m) if m else None
    if m and m.offloaded_at and not path.exists():
        raise HTTPException(409, "This recording is on the NAS. Bring it back to open it.")
    if not m or not path.exists():
        raise HTTPException(404, "Not found")
    # Range requests are answered by FileResponse, so video and audio can seek. `inline` is for the in-app preview.
    return FileResponse(path, media_type=m.content_type, filename=m.filename,
                        content_disposition_type="inline" if inline else "attachment")


class MediaPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    alt: str | None = Field(default=None, max_length=500)  # what the picture shows, for people who can't see it


@router.patch("/{media_id}")
def rename_media(media_id: int, body: MediaPatch, auth: Auth = Depends(require("library.write"))):
    """Renames a library item. Only its label changes: the file, and anything approved that uses it, stays the same."""
    m = auth.scope.get(MediaItem, media_id)
    if not m:
        raise HTTPException(404, "Not found")
    if body.title is not None:
        m.title = body.title.strip() or m.title
    if body.alt is not None:
        m.alt = body.alt.strip() or None
    auth.scope.audit("media.rename", str(media_id))
    return _row(m)


class KeepIn(BaseModel):
    keep: bool


@router.put("/{media_id}/keep")
def set_keep(media_id: int, body: KeepIn, auth: Auth = Depends(require("library.write"))):
    """Keep: this file stays on the server and is never moved to the NAS. (A file already there is not brought back by this.)"""
    m = auth.scope.get(MediaItem, media_id)
    if not m:
        raise HTTPException(404, "Not found")
    m.keep = body.keep
    auth.scope.audit("media.keep", str(media_id), keep=body.keep)
    return _row(m)


@router.post("/{media_id}/offload", status_code=202)
def move_now(media_id: int, request: Request, auth: Auth = Depends(require("library.write"))):
    """Moves a recording to the NAS now, without waiting the usual days (short on space, say). Keep, scheduled use,
    a weekly-service tag and unfinished broadcasts still keep it here, and the same checksum check applies."""
    m = auth.scope.get(MediaItem, media_id)
    if not m:
        raise HTTPException(404, "Not found")
    if not offload.request_move(auth.scope, request.app.state.settings, m) and not offload.moving(auth.scope, m.id):
        raise HTTPException(409, "No NAS add-on is connected")
    auth.scope.audit("offload.requested", str(media_id), title=m.title)
    return _row(m, moving=True)


@router.post("/{media_id}/restore", status_code=202)
def restore(media_id: int, auth: Auth = Depends(require("library.write"))):
    """Brings a file back from the NAS. The NAS add-on does it; the file shows up here once its checksum matches."""
    m = auth.scope.get(MediaItem, media_id)
    if not m:
        raise HTTPException(404, "Not found")
    if not m.offloaded_at:
        raise HTTPException(409, "This file is already here")
    if not offload.request_restore(auth.scope, m) and not offload.restoring(auth.scope, m.id):
        raise HTTPException(409, "No NAS add-on is connected to bring it back")
    auth.scope.audit("offload.restore_requested", str(media_id))
    return _row(m, restoring=True)


PENDING_ENTRY = ("scheduled", "publishing", "held")  # still to go out, or waiting on a person
DONE_BROADCAST = ("completed", "canceled")


def locks(scope: Scope, media_id: int) -> list[dict]:
    """What really still needs this file, each with where to open it: content queued or scheduled to go out, a live
    broadcast in progress, a weekly service waiting for it, the brand kit, a design or template, an open job.
    Aired, archived or draft content and old references don't count: they are history, not a plan."""
    out: list[dict] = []
    org = scope.db.get(Organization, scope.org_id)
    if org and org.upcoming_thumbnail_id == media_id:
        out.append({"text": "The workspace default cover uses this picture", "go": {"tab": "library", "open": None}})
    from ..approved_program import asset_users
    for item in asset_users(scope, media_id):
        out.append({"text": f"An approved version of “{item.title}” uses this file",
                    "go": {"tab": "content", "open": {"content": item.id}}})
    cids = {c.id for c in scope.all(ContentItem, ContentItem.media_id == media_id)}
    for r in scope.all(Revision, (Revision.media_id == media_id) | (Revision.thumbnail_id == media_id)
                       | (Revision.replay_thumbnail_id == media_id)):
        cids.add(r.content_id)
    me = scope.get(MediaItem, media_id)
    derived = bool(me and me.parent_id)  # a clip or picture made from a recording belongs to the post made with it
    thumb_cids = {r.content_id for r in scope.all(Revision, (Revision.thumbnail_id == media_id) | (Revision.replay_thumbnail_id == media_id))}
    # a post's own picture (a revision chose it, batch 2) is part of what an Admin approves, like a thumbnail
    thumb_cids |= {r.content_id for r in scope.all(Revision, Revision.media_id == media_id)
                   if (c := scope.get(ContentItem, r.content_id)) is not None and c.kind == "post" and c.media_id != media_id}
    post_pic = {r.content_id for r in scope.all(Revision, Revision.media_id == media_id)}
    for cid in sorted(cids):
        c = scope.get(ContentItem, cid)
        if c is None or c.archived_at:
            continue
        if (cid in thumb_cids or derived) and not _sent(scope, cid):  # a not-yet-sent post would be left without its picture or clip
            out.append({"text": f"“{c.title or f'Post {cid}'}” uses it" + (" as its thumbnail" if cid in thumb_cids and cid not in post_pic else ""), "go": {"tab": "content", "open": {"content": cid}}})
            continue
        entries = scope.all(CalendarEntry, CalendarEntry.content_id == cid, CalendarEntry.status != "cancelled")
        queued = [e for e in entries if e.status in PENDING_ENTRY]
        go = {"tab": "content", "open": {"content": cid}}
        name = c.title or f"Post {cid}"
        if queued:
            when = min(e.scheduled_at for e in queued)
            out.append({"text": f"“{name}” is scheduled for {when:%b} {when.day}", "go": go})
        elif c.series_id and not entries and c.media_id == media_id:
            out.append({"text": f"“{name}” is waiting for a weekly service", "go": go})
    for b in scope.all(Broadcast, Broadcast.media_id == media_id, Broadcast.status.notin_(DONE_BROADCAST)):
        e = scope.get(CalendarEntry, b.entry_id)
        out.append({"text": "A live broadcast using it hasn't finished", "go": {"tab": "calendar", "open": {"entry": e.id} if e else None}})
    for j in scope.all(Job, Job.status.in_(("queued", "leased"))):
        if (j.subject or {}).get("media_id") == media_id:
            out.append({"text": f"A {j.kind} job is still waiting or running for it", "go": {"tab": "library", "open": None}})
    if scope.one(BrandKit, BrandKit.logo_media_id == media_id):
        out.append({"text": "The brand kit uses this logo. Choose another logo first", "go": {"tab": "library", "open": None}})
    from .. import program

    slot = program.uses(scope.db, scope.org_id, media_id)
    if slot:
        out.append({"text": f"{slot}. Choose another file in Settings › Intro and closing first", "go": {"tab": "program", "open": None}})
    from .. import blackout

    slot = blackout.uses(scope.db, scope.org_id, media_id)
    if slot:
        out.append({"text": f"{slot}. Choose another picture in Settings › Blackouts first", "go": {"tab": "blackouts", "open": None}})
    from .designs import media_refs  # designs import this module

    for d in scope.all(Design):
        if media_id in media_refs(d.doc or {}) and d.media_id != media_id:
            out.append({"text": f"The design “{d.name}” uses this picture", "go": {"tab": "library", "open": None}})
    for t in scope.all(DesignTemplate):
        if media_id in media_refs(t.doc or {}):
            where = " (in Recently removed; restore and change it, or wait 30 days)" if t.removed_at else ""
            out.append({"text": f"The template “{t.name}” uses this picture{where}", "go": {"tab": "library", "open": None}})
    return out


def _sent(scope: Scope, content_id: int) -> bool:
    ids = [e.id for e in scope.all(CalendarEntry, CalendarEntry.content_id == content_id)]
    return bool(ids and (scope.one(Delivery, Delivery.entry_id.in_(ids))
                         or scope.one(Broadcast, Broadcast.entry_id.in_(ids), Broadcast.status == "completed")))


def _history(scope: Scope, media_id: int) -> bool:
    """Whether a kept record (a revision, a content item, a broadcast receipt) still names this file."""
    return bool(scope.one(ContentItem, ContentItem.media_id == media_id)
                or scope.one(Revision, (Revision.media_id == media_id) | (Revision.thumbnail_id == media_id)
                             | (Revision.replay_thumbnail_id == media_id))
                or scope.one(Broadcast, Broadcast.media_id == media_id))


@router.get("/{media_id}/locks")
def media_locks(media_id: int, auth: Auth = Depends(current)):
    if not auth.scope.get(MediaItem, media_id):
        raise HTTPException(404, "Not found")
    return locks(auth.scope, media_id)


@router.delete("/{media_id}")
def delete_media(media_id: int, request: Request, auth: Auth = Depends(require("library.delete")), db: Session = Depends(get_db)):
    auth.scope.lock_media(media_id)
    m = auth.scope.get(MediaItem, media_id)
    if not m or m.removed_at:
        raise HTTPException(404, "Not found")
    kids = auth.scope.all(MediaItem, MediaItem.parent_id == m.id, MediaItem.removed_at.is_(None))  # transcripts, clips, pictures made from it
    blockers = locks(auth.scope, m.id)
    for k in kids:
        blockers += [{**b, "text": f"{k.title}: {b['text']}"} for b in locks(auth.scope, k.id)]
    if blockers:
        raise HTTPException(409, {"message": "Still needed: " + blockers[0]["text"] + (f" (and {len(blockers) - 1} more)" if len(blockers) > 1 else ""),
                                  "blockers": blockers})
    from ..models import StreamboxFeed

    gone, kept = 0, 0
    for item in [*kids, m]:
        for d in auth.scope.all(Design, Design.media_id == item.id):  # a design is its picture: removing one removes both
            db.delete(d)
            auth.scope.audit("design.delete", str(d.id), via="library")
        for f in auth.scope.all(StreamboxFeed, StreamboxFeed.media_id == item.id):
            f.media_id = None
        _path(request, item).unlink(missing_ok=True)
        db.flush()
        if _history(auth.scope, item.id):  # old content or an aired broadcast's receipt still names it: keep the name, drop the file
            item.removed_at = datetime.now(timezone.utc)
            item.size = 0
            kept += 1
        else:
            db.delete(item)
            gone += 1
    auth.scope.audit("media.delete", str(media_id), title=m.title, files=gone + kept, kept_as_history=kept)
    return {"ok": True}
