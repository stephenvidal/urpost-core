from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import addons
from ..deps import Auth, current, get_db, require
from ..models import ContentItem, Design, MediaItem, Revision
from ..scope import Scope
from ..storage import media_path

router = APIRouter(prefix="/api/library", tags=["library"])

KINDS = ("recording", "image", "document", "file")


def media_row(m: MediaItem, design_id: int | None = None) -> dict:
    return {
        "id": m.id, "kind": m.kind, "title": m.title, "filename": m.filename,
        "content_type": m.content_type, "size": m.size, "sha256": m.sha256,
        "parent_id": m.parent_id, "created_at": m.created_at.isoformat(),
        "design_id": design_id,  # set when this is the picture a design last saved: it can be opened and changed
    }


_row = media_row


def in_use(scope: Scope, media_id: int) -> str | None:
    """What still needs this file, in words, or None. A design's own picture doesn't count: deleting it deletes the design."""
    if scope.one(ContentItem, ContentItem.media_id == media_id) or scope.one(Revision, Revision.media_id == media_id):
        return "Content still uses this file"
    if scope.one(Revision, Revision.thumbnail_id == media_id):
        return "Content uses this picture as its thumbnail"
    from .designs import media_refs  # designs import this module

    if any(media_id in media_refs(d.doc or {}) for d in scope.all(Design)):
        return "A design uses this picture"
    return None


def _designs_by_image(scope: Scope) -> dict[int, int]:
    return {d.media_id: d.id for d in scope.all(Design) if d.media_id}


def _path(request: Request, m: MediaItem):
    return media_path(request.app.state.settings.media_dir, m)


@router.get("")
def list_media(auth: Auth = Depends(current)):
    designs = _designs_by_image(auth.scope)
    return [media_row(m, designs.get(m.id)) for m in auth.scope.all(MediaItem, order_by=MediaItem.id.desc())]


@router.post("", status_code=201)
def upload(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(""),
    kind: str = Form("file"),
    auth: Auth = Depends(require("library.write")),
):
    if kind not in KINDS:
        raise HTTPException(422, "Unknown kind")
    data = file.file.read()
    m = auth.scope.add(
        MediaItem(
            kind=kind, title=title or file.filename or "Untitled", filename=file.filename or "file",
            content_type=file.content_type or "application/octet-stream", size=len(data),
            sha256=hashlib.sha256(data).hexdigest(), created_by=auth.user.id,
        )
    )
    path = _path(request, m)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    auth.scope.audit("media.add", str(m.id), title=m.title)
    addons.emit(auth.scope, "media.added", media_id=m.id, kind=m.kind, by="user")
    if m.kind == "recording":  # a transcript is made for every recording when a transcripts add-on is on
        addons.queue_if_taken(auth.scope, "transcribe", {"media_id": m.id})
    return _row(m)


@router.get("/{media_id}")
def get_media(media_id: int, auth: Auth = Depends(current)):
    m = auth.scope.get(MediaItem, media_id)
    if not m:
        raise HTTPException(404, "Not found")
    return media_row(m, _designs_by_image(auth.scope).get(m.id))


@router.get("/{media_id}/file")
def get_file(media_id: int, request: Request, auth: Auth = Depends(current)):
    m = auth.scope.get(MediaItem, media_id)
    path = _path(request, m) if m else None
    if not m or not path.exists():
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type=m.content_type, filename=m.filename)


class MediaPatch(BaseModel):
    title: str = Field(min_length=1, max_length=300)


@router.patch("/{media_id}")
def rename_media(media_id: int, body: MediaPatch, auth: Auth = Depends(require("library.write"))):
    """Renames a library item. Only its label changes: the file, and anything approved that uses it, stays the same."""
    m = auth.scope.get(MediaItem, media_id)
    if not m:
        raise HTTPException(404, "Not found")
    m.title = body.title.strip() or m.title
    auth.scope.audit("media.rename", str(media_id))
    return _row(m)


@router.delete("/{media_id}")
def delete_media(media_id: int, request: Request, auth: Auth = Depends(require("library.delete")), db: Session = Depends(get_db)):
    m = auth.scope.get(MediaItem, media_id)
    if not m:
        raise HTTPException(404, "Not found")
    if why := in_use(auth.scope, m.id):
        raise HTTPException(409, why)
    for d in auth.scope.all(Design, Design.media_id == m.id):  # a design is its picture: removing one removes both
        db.delete(d)
        auth.scope.audit("design.delete", str(d.id), via="library")
    _path(request, m).unlink(missing_ok=True)
    db.delete(m)
    auth.scope.audit("media.delete", str(media_id))
    return {"ok": True}
