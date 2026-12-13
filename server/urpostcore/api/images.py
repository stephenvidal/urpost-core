"""Studio › generated pictures: the image service login, the faces switch, the monthly cap, and making pictures.

Pictures land in the library marked as generated with a description (alt text). The key is sealed and never returned.
"""

from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import addons, images, modelcatalog
from ..deps import Auth, current, require
from ..models import BrandKit, MediaItem
from ..storage import media_path, safe_name
from .library import media_row
from .studio import DEFAULTS

router = APIRouter(prefix="/api/studio/images", tags=["studio"])


def _view(request: Request, auth: Auth) -> dict:
    db = auth.scope.db
    v = images.load(request.app.state.settings, db, request.app.state.box, auth.org_id)
    return {"configured": bool(v["api_key"]), "key_tail": v["api_key"][-4:] if v["api_key"] else "",
            "base_url": v["base_url"] or images.DEFAULT_BASE, "model": v["model"] or images.DEFAULT_MODEL,
            "no_faces": v["no_faces"], "monthly_cap": v["monthly_cap"], "used": images.used(db, auth.org_id),
            "max_count": images.MAX_COUNT}


@router.get("")
def status(request: Request, auth: Auth = Depends(current)):
    return _view(request, auth)


class SettingsIn(BaseModel):
    api_key: str | None = None  # left out or blank keeps the saved one
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=100)
    no_faces: bool | None = None
    monthly_cap: int | None = Field(default=None, ge=0, le=5000)


@router.put("")
def save_settings(body: SettingsIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    db, box, st = auth.scope.db, request.app.state.box, request.app.state.settings
    cur = images.load(st, db, box, auth.org_id)
    new = {"api_key": (body.api_key or "").strip() or cur["api_key"],
           "base_url": cur["base_url"] if body.base_url is None else body.base_url.strip(),
           "model": cur["model"] if body.model is None else body.model.strip(),
           "no_faces": cur["no_faces"] if body.no_faces is None else body.no_faces,
           "monthly_cap": cur["monthly_cap"] if body.monthly_cap is None else body.monthly_cap}
    if new["base_url"] and not new["base_url"].startswith(("https://", "http://")):
        raise HTTPException(422, "The address starts with https://")
    images.save(db, box, auth.org_id, new)
    auth.scope.audit("images.settings", "", no_faces=new["no_faces"], monthly_cap=new["monthly_cap"])
    db.commit()
    return _view(request, auth)


class TryIn(BaseModel):
    api_key: str | None = None  # blank uses the saved key
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=100)


def _resolve(body: TryIn, request: Request, auth: Auth) -> dict:
    cur = images.load(request.app.state.settings, auth.scope.db, request.app.state.box, auth.org_id)
    base = (body.base_url if body.base_url is not None else cur["base_url"]).strip() or images.DEFAULT_BASE
    key = (body.api_key or "").strip()
    if not key:
        key = cur["api_key"]
        if key and base != (cur["base_url"] or images.DEFAULT_BASE):
            raise HTTPException(422, "Type the key again to use it with a different address.")
    if not base.startswith(("https://", "http://")):
        raise HTTPException(422, "The address starts with https://")
    return {"base_url": base, "api_key": key, "model": (body.model if body.model is not None else cur["model"]).strip() or images.DEFAULT_MODEL}


@router.post("/models")
def models(body: TryIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    c = _resolve(body, request, auth)
    return modelcatalog.listing("images", "openai", c["base_url"], c["api_key"], getattr(request.app.state, "image_transport", None))


@router.post("/test")
def test(body: TryIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    """Checks the key and that the model is on the service's list. Makes no picture, so it costs nothing."""
    c = _resolve(body, request, auth)
    try:
        ids = modelcatalog.fetch("openai", c["base_url"], c["api_key"], getattr(request.app.state, "image_transport", None))
    except modelcatalog.CatalogError as e:
        return {"ok": False, "message": str(e)}
    if ids and c["model"] not in ids:
        return {"ok": False, "message": f"The key works, but this account doesn't list {c['model']}. Pick another model."}
    return {"ok": True, "message": "The key works" + (f" and {c['model']} is available." if ids else f". This service gives no model list, so {c['model']} wasn't checked.")
            + " No picture was made, so nothing was counted."}


@router.delete("/key")
def remove_key(request: Request, auth: Auth = Depends(require("library.settings"))):
    images.forget_key(auth.scope.db, request.app.state.box, auth.org_id, request.app.state.settings)
    auth.scope.audit("images.key.remove", "")
    auth.scope.db.commit()
    return _view(request, auth)


class GenIn(BaseModel):
    prompt: str = Field(min_length=3, max_length=600)
    shape: str = "landscape"
    count: int = Field(default=1, ge=1, le=images.MAX_COUNT)


@router.post("/generate")
def generate(body: GenIn, request: Request, auth: Auth = Depends(require("library.write"))):
    db, box, st = auth.scope.db, request.app.state.box, request.app.state.settings
    cfg = images.load(st, db, box, auth.org_id)
    if not cfg["api_key"]:
        raise HTTPException(409, "Add an image service key in Settings › AI providers › Pictures first.")
    left = cfg["monthly_cap"] - images.used(db, auth.org_id)
    if body.count > left:
        raise HTTPException(409, f"This month's limit of {cfg['monthly_cap']} pictures leaves {max(left, 0)}. "
                                 "An owner or admin can raise it in Settings › AI providers › Pictures.")
    from ..capacity import check_space
    if st.pilot_library_mb > 0 or st.team_library_mb > 0:
        check_space(auth.scope, st, 1)
        db.commit()  # no database write lock while waiting for an external service
    kit = auth.scope.one(BrandKit)
    colors = {**DEFAULTS, **((kit.colors if kit else None) or {})}
    try:
        brief = images.build_prompt(body.prompt, colors, cfg["no_faces"])
        got = images.generate(cfg, brief, body.shape, body.count, getattr(request.app.state, "image_transport", None))
    except images.ImageError as e:
        raise HTTPException(422, str(e)) from e
    images.add_used(db, auth.org_id, len(got))  # counted when the service answered, so a retry loop can't run up a bill
    if st.pilot_library_mb > 0 or st.team_library_mb > 0:
        db.commit()  # billable calls are recorded even when an image can't fit
        check_space(auth.scope, st, sum(len(data) for data, _ in got))
    title = "Generated: " + " ".join(body.prompt.split())[:60]
    written, out = [], []
    try:
        for data, ctype in got:
            ext = "png" if ctype == "image/png" else "jpg"
            m = auth.scope.add(MediaItem(
                kind="image", title=title, filename=f"{safe_name(title)}.{ext}", content_type=ctype, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(), created_by=auth.user.id, generated=True,
                alt=" ".join(body.prompt.split())[:500]))
            path = media_path(st.media_dir, m)
            path.parent.mkdir(parents=True, exist_ok=True)
            written.append(path)
            path.write_bytes(data)
            addons.emit(auth.scope, "media.added", media_id=m.id, kind=m.kind, by="user", generated=True)
            out.append(m)
        auth.scope.audit("images.generate", "", count=len(out), shape=body.shape)
        result = {"items": [media_row(m) for m in out], **_view(request, auth)}
        db.commit()
        return result
    except Exception:
        for p in written:
            p.unlink(missing_ok=True)
        db.rollback()
        raise
