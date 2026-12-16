"""Designs: thumbnails and title cards made in the app's designer.

The designer runs in the browser, so what a person sees is exactly what is saved: the page draws the layout and
sends both the layout (to open and change later) and the picture it drew. Each save writes a new library image;
an image that content already uses is never changed or removed, so an approved thumbnail stays what was approved.
"""

from __future__ import annotations

import hashlib
import json
from io import BytesIO
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from PIL import Image
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import addons
from ..deps import Auth, current, get_db, require
from ..models import CalendarEntry, ContentItem, Design, DesignTemplate, MediaItem, Revision, Series, as_utc, now
from ..security import can
from ..storage import media_path, safe_name
from .library import in_use, media_row
from . import concepts

router = APIRouter(prefix="/api/designs", tags=["designs"])
router.include_router(concepts.router)

MAX_DOC = 200_000  # characters of layout JSON
MAX_IMAGE = 15 * 1024 * 1024
MAX_LAYERS = 80
MIN_SIDE, MAX_SIDE = 200, 4096
IMAGE_TYPES = {"image/jpeg": (b"\xff\xd8\xff", "jpg"), "image/png": (b"\x89PNG\r\n\x1a\n", "png")}


def media_refs(doc: dict) -> set[int]:
    """Library pictures a layout draws (its background and picture layers). 0 is an empty photo frame."""
    ids = set()
    bg = doc.get("bg") if isinstance(doc.get("bg"), dict) else {}
    if isinstance(bg.get("media_id"), int) and bg["media_id"] > 0:
        ids.add(bg["media_id"])
    for layer in doc.get("layers") or []:
        if isinstance(layer, dict) and layer.get("type") == "image" and isinstance(layer.get("media_id"), int) and layer["media_id"] > 0:
            ids.add(layer["media_id"])
    return ids


def _row(d: Design, with_doc: bool = False, used: dict[int, list[dict]] | None = None) -> dict:
    out = {"id": d.id, "name": d.name, "width": d.width, "height": d.height, "media_id": d.media_id, "version": d.version,
           "created_by": d.created_by, "created_at": d.created_at.isoformat(), "updated_at": d.updated_at.isoformat(),
           "template_id": d.template_id, "series_id": d.series_id, "tags": list(d.tags or [])}
    if used is not None:
        out["used_on"] = used.get(d.id, [])
    if with_doc:
        out["doc"] = d.doc
    return out


def _doc(auth: Auth, raw: str) -> dict:
    if len(raw) > MAX_DOC:
        raise HTTPException(422, "This design is too big to save")
    try:
        doc = json.loads(raw)
    except ValueError:
        raise HTTPException(422, "The design couldn't be read") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("layers", []), list):
        raise HTTPException(422, "The design couldn't be read")
    w, h = doc.get("w"), doc.get("h")
    if not (isinstance(w, int) and isinstance(h, int) and MIN_SIDE <= w <= MAX_SIDE and MIN_SIDE <= h <= MAX_SIDE):
        raise HTTPException(422, f"A design is between {MIN_SIDE} and {MAX_SIDE} pixels on each side")
    if len(doc.get("layers", [])) > MAX_LAYERS:
        raise HTTPException(422, f"A design can have up to {MAX_LAYERS} layers")
    for mid in media_refs(doc):
        m = auth.scope.get(MediaItem, mid)
        if not m or not m.content_type.startswith("image/"):
            raise HTTPException(422, "A picture in this design isn't in the library any more")
    return doc


def _save_image(request: Request, auth: Auth, file: UploadFile, name: str, design_id: int, written=None) -> MediaItem:
    data = file.file.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, "The picture is too big")
    kind = IMAGE_TYPES.get(file.content_type or "")
    if not kind or not data.startswith(kind[0]):
        raise HTTPException(422, "Save the design as a JPEG or PNG picture")
    from ..capacity import check_space
    from ..thumbnail_fit import convert
    data, mime = convert(data, file.content_type)
    kind = IMAGE_TYPES[mime]
    check_space(auth.scope, request.app.state.settings, len(data))
    m = auth.scope.add(MediaItem(kind="image", title=name, filename=f"{safe_name(name)}.{kind[1]}", content_type=mime,
                                 size=len(data), sha256=hashlib.sha256(data).hexdigest(), created_by=auth.user.id))
    path = media_path(request.app.state.settings.media_dir, m)
    path.parent.mkdir(parents=True, exist_ok=True)
    if written is not None:
        written.append(path)
    path.write_bytes(data)
    addons.emit(auth.scope, "media.added", media_id=m.id, kind=m.kind, by="user", design_id=design_id)
    return m


# The sizes a quick builder (thumbnail builder, a post's picture) saves: a YouTube thumbnail and the three post shapes.
BUILDER_SIZES = {(1280, 720), (1080, 1080), (1080, 1350), (1080, 1920)}


def _builder_jpeg(file: UploadFile, cover: bool) -> tuple[int, int]:
    """Bound input and fully decode before writing anything; MIME and magic alone are insufficient."""
    data = file.file.read(MAX_IMAGE + 1)
    file.file.seek(0)
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, "The picture is too big")
    if file.content_type != "image/jpeg" or not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9"):
        raise HTTPException(422, "Use a valid JPEG picture")
    try:
        with Image.open(BytesIO(data), formats=["JPEG"]) as img:
            w, h = img.size
            if not (0 < w <= 4096 and 0 < h <= 4096) or (cover and (w, h) not in BUILDER_SIZES):
                raise ValueError("Unexpected JPEG dimensions")
            img.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "Use a valid JPEG with the expected dimensions") from None
    return w, h


def _drop_image(request: Request, auth: Auth, db: Session, media_id: int | None) -> bool:
    """Removes a design's earlier picture unless something uses it (then it stays in the library as it is)."""
    m = auth.scope.get(MediaItem, media_id) if media_id else None
    if not m or in_use(auth.scope, m.id):
        return False
    media_path(request.app.state.settings.media_dir, m).unlink(missing_ok=True)
    db.delete(m)
    return True


def _name(name: str) -> str:
    name = " ".join(name.split())[:200]
    if not name:
        raise HTTPException(422, "Give the design a name")
    return name


def _template(auth: Auth, template_id: int | None) -> int | None:
    """The template a thumbnail was started from, if it is still one of the organization's templates."""
    if not template_id:
        return None
    t = auth.scope.get(DesignTemplate, template_id)
    return t.id if t and t.removed_at is None else None


def _series(auth: Auth, series_id: int | None) -> int | None:
    """The schedule a new thumbnail is made for, if it is still one of the organization's schedules."""
    if not series_id:
        return None
    s = auth.scope.get(Series, series_id)
    return s.id if s and s.removed_at is None else None


def _get(auth: Auth, design_id: int) -> Design:
    d = auth.scope.get(Design, design_id)
    if not d:
        raise HTTPException(404, "Not found")
    return d


def _pictures(d: Design) -> set[int]:
    """Every picture a design's saves made that may still be in use: the newest and the ones content kept."""
    return {m for m in [d.media_id, *(d.past_media or [])] if isinstance(m, int)}


def usage(auth: Auth, designs: list[Design]) -> dict[int, list[dict]]:
    """Where each design's picture is a thumbnail: one line per service or post, with the date it airs (or aired)
    when it is on the calendar, newest first. Archived content is left out."""
    owner = {m: d.id for d in designs for m in _pictures(d)}
    if not owner:
        return {}
    revs = auth.scope.all(Revision, Revision.thumbnail_id.in_(list(owner)))
    by_content: dict[int, list[Revision]] = {}
    for r in revs:
        by_content.setdefault(r.content_id, []).append(r)
    out: dict[int, dict[int, dict]] = {}
    for cid, rs in by_content.items():
        c = auth.scope.get(ContentItem, cid)
        if c is None or c.archived_at is not None:
            continue
        entries = auth.scope.all(CalendarEntry, CalendarEntry.content_id == cid, CalendarEntry.status != "cancelled",
                                 order_by=CalendarEntry.scheduled_at.desc())
        rev_of = {r.id: r for r in auth.scope.all(Revision, Revision.content_id == cid)}
        for r in rs:
            did = owner[r.thumbnail_id]
            # The calendar entry that airs (or aired) this revision's picture, else the newest one of this content.
            entry = next((e for e in entries if (rev_of.get(e.revision_id) and rev_of[e.revision_id].thumbnail_id == r.thumbnail_id)), None)
            line = {"content_id": cid, "title": c.title, "kind": c.kind,
                    "at": as_utc(entry.scheduled_at).isoformat() if entry else None,
                    "aired": bool(entry and entry.status in ("published", "partial")),
                    "chosen_at": as_utc(r.created_at).isoformat()}
            prev = out.setdefault(did, {}).get(cid)
            if prev is None or (line["at"] and not prev["at"]):
                out[did][cid] = line
    return {did: sorted(v.values(), key=lambda x: x["at"] or x["chosen_at"], reverse=True) for did, v in out.items()}


@router.get("")
def list_designs(auth: Auth = Depends(current)):
    designs = auth.scope.all(Design, order_by=Design.updated_at.desc())
    used = usage(auth, designs)
    return [_row(d, used=used) for d in designs]


class DesignPatch(BaseModel):
    name: str | None = None
    series_id: int | None = None
    tags: list[str] | None = None


MAX_TAGS = 8


def clean_tags(tags: list[str]) -> list[str]:
    out: list[str] = []
    for t in tags:
        t = " ".join(str(t).split())[:40]
        if t and t.lower() not in {o.lower() for o in out}:
            out.append(t)
    return out[:MAX_TAGS]


@router.patch("/{design_id}")
def tag(design_id: int, body: DesignPatch, auth: Auth = Depends(require("library.write"))):
    """Names a thumbnail, puts it with a schedule (its series) and gives it a few words to find it by. The picture and
    anything that uses it don't change."""
    d = _get(auth, design_id)
    fields = body.model_fields_set
    if "name" in fields and body.name is not None:
        d.name = _name(body.name)
    if "series_id" in fields:
        if body.series_id is not None:
            s = auth.scope.get(Series, body.series_id)
            if s is None or s.removed_at is not None:
                raise HTTPException(422, "That schedule isn't there any more")
        d.series_id = body.series_id
    if "tags" in fields:
        d.tags = clean_tags(body.tags or [])
    auth.scope.audit("design.tag", str(d.id), series_id=d.series_id, tags=len(d.tags or []))
    return _row(d, used=usage(auth, [d]))


@router.get("/{design_id}")
def get_design(design_id: int, auth: Auth = Depends(current)):
    d = _get(auth, design_id)
    return _row(d, with_doc=True, used=usage(auth, [d]))


@router.post("", status_code=201)
def create(request: Request, name: str = Form(...), doc: str = Form(...), file: UploadFile = File(...),
           frame: UploadFile | None = File(None), create_key: str | None = Form(None), template_id: int | None = Form(None),
           series_id: int | None = Form(None), auth: Auth = Depends(require("library.write")), db: Session = Depends(get_db)):
    if create_key is not None:
        try:
            create_key = str(UUID(create_key))
        except (ValueError, AttributeError):
            raise HTTPException(422, "The create key must be a UUID") from None
        # Decode in memory before acquiring SQLite's shared writer lock.
        size = _builder_jpeg(file, cover=True)
        if frame is not None:
            _builder_jpeg(frame, cover=False)
        # SQLite's deferred SELECT is not a lock: acquire the writer lock BEFORE the lookup.
        db.execute(text("BEGIN IMMEDIATE"))
        existing = auth.scope.one(Design, Design.created_by == auth.user.id, Design.create_key == create_key)
        if existing:
            return {**_row(existing, with_doc=True), "image": media_row(auth.scope.get(MediaItem, existing.media_id))}
        layout = _doc(auth, doc)
        clean_name = _name(name)
        if (layout["w"], layout["h"]) != size:
            raise HTTPException(422, "A builder design must be 1280x720, or 1080 wide for a post, the same size as its picture")
        bg = layout.get("bg")
        framed = [layer for layer in layout.get("layers", []) if isinstance(layer, dict) and layer.get("type") == "image" and layer.get("media_id") == -1]
        if frame is not None and (not isinstance(bg, dict) or bg.get("media_id") is not None):
            raise HTTPException(422, "A frame needs an empty background")
        written = []
        try:
            d = auth.scope.add(Design(name=clean_name, width=size[0], height=size[1], doc=layout,
                                      created_by=auth.user.id, create_key=create_key, template_id=_template(auth, template_id),
                                      series_id=_series(auth, series_id)))
            if frame is not None:
                source = _save_image(request, auth, frame, f"{clean_name} frame", d.id, written)
                if framed:  # a template's photo frame (-1 in the browser) takes the frame; the background stays a colour
                    d.doc = {**layout, "layers": [{**layer, "media_id": source.id} if layer in framed else layer for layer in layout["layers"]]}
                else:
                    d.doc = {**layout, "bg": {**layout["bg"], "media_id": source.id}}
            d.media_id = _save_image(request, auth, file, d.name, d.id, written).id
            auth.scope.audit("design.create", str(d.id), name=d.name)
            result = {**_row(d, with_doc=True), "image": media_row(auth.scope.get(MediaItem, d.media_id))}
            db.commit()  # keep file cleanup inside the same error boundary as the database commit
            return result
        except Exception:
            try:
                # Keep the SQLite writer lock until old paths are removed: rollback can reuse IDs.
                for path in written:
                    path.unlink(missing_ok=True)
            finally:
                db.rollback()
            raise
    if frame is not None:
        raise HTTPException(422, "A frame needs a create key")
    layout = _doc(auth, doc)
    d = auth.scope.add(Design(name=_name(name), width=layout["w"], height=layout["h"], doc=layout, created_by=auth.user.id,
                              template_id=_template(auth, template_id), series_id=_series(auth, series_id)))
    d.media_id = _save_image(request, auth, file, d.name, d.id).id
    auth.scope.audit("design.create", str(d.id), name=d.name)
    return {**_row(d, with_doc=True), "image": media_row(auth.scope.get(MediaItem, d.media_id))}


@router.put("/{design_id}")
def save(design_id: int, request: Request, name: str = Form(...), doc: str = Form(...), version: int = Form(...),
         file: UploadFile = File(...), auth: Auth = Depends(require("library.write")), db: Session = Depends(get_db)):
    """Saves a change. The previous picture is replaced only if nothing uses it; content that does keeps it."""
    d = _get(auth, design_id)
    if version != d.version:
        raise HTTPException(409, "Someone else saved this design while you were editing. Reopen it to see their change.")
    layout = _doc(auth, doc)
    before = d.media_id
    d.name, d.doc, d.width, d.height = _name(name), layout, layout["w"], layout["h"]
    d.media_id = _save_image(request, auth, file, d.name, d.id).id
    d.version, d.updated_at = d.version + 1, now()
    db.flush()
    kept = before is not None and not _drop_image(request, auth, db, before)
    if kept:  # content still shows the old picture: remember it, so "used on" keeps finding it
        d.past_media = [*(d.past_media or []), before][-20:]
    auth.scope.audit("design.save", str(d.id), version=d.version)
    return {**_row(d, with_doc=True), "image": media_row(auth.scope.get(MediaItem, d.media_id)), "kept_previous": kept}


@router.delete("/{design_id}")
def delete(design_id: int, request: Request, auth: Auth = Depends(require("library.write")), db: Session = Depends(get_db)):
    """Deletes the design and its picture. A picture content still uses stays in the library, so nothing scheduled breaks."""
    d = _get(auth, design_id)
    if d.created_by != auth.user.id and not can(auth.role, "library.delete"):
        raise HTTPException(403, "Only the person who made it, an owner or an admin can delete this design")
    image = d.media_id
    db.delete(d)
    db.flush()
    kept = image is not None and not _drop_image(request, auth, db, image)
    auth.scope.audit("design.delete", str(design_id))
    return {"ok": True, "kept_image": kept}
