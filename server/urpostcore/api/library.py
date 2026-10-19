from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import addons
from ..deps import Auth, current, get_db, require
from ..models import ContentItem, MediaItem, Revision
from ..storage import media_path

router = APIRouter(prefix="/api/library", tags=["library"])

KINDS = ("recording", "image", "document", "file")


def _row(m: MediaItem) -> dict:
    return {
        "id": m.id, "kind": m.kind, "title": m.title, "filename": m.filename,
        "content_type": m.content_type, "size": m.size, "sha256": m.sha256,
        "parent_id": m.parent_id, "created_at": m.created_at.isoformat(),
    }


def _path(request: Request, m: MediaItem):
    return media_path(request.app.state.settings.media_dir, m)


@router.get("")
def list_media(auth: Auth = Depends(current)):
    return [_row(m) for m in auth.scope.all(MediaItem, order_by=MediaItem.id.desc())]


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
    return _row(m)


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
    if auth.scope.one(ContentItem, ContentItem.media_id == m.id) or auth.scope.one(Revision, Revision.media_id == m.id):
        raise HTTPException(409, "Content still uses this file")
    _path(request, m).unlink(missing_ok=True)
    db.delete(m)
    auth.scope.audit("media.delete", str(media_id))
    return {"ok": True}
