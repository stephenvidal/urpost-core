"""Studio: the brand kit. Colours, two fonts and a logo that templates and auto-design start from.

Anyone signed in reads it; owners and admins change it. A saved design keeps its own colours, so changing the kit
never alters anything already made or approved.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from sqlalchemy.orm import Session

from ..deps import Auth, current, get_db, require
from ..models import BrandKit, DesignTemplate, MediaItem, now
from ..security import can
from .designs import _doc, _name

router = APIRouter(prefix="/api/studio", tags=["studio"])

FONTS = ("montserrat", "bricolage", "instrument", "anton", "oswald", "playfair", "vibes")
COLOR_KEYS = ("primary", "accent", "light", "dark")
DEFAULTS = {"primary": "#0e6b73", "accent": "#e2b45c", "light": "#f6f1e7", "dark": "#0d1630"}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class KitIn(BaseModel):
    colors: dict[str, str] | None = None
    heading_font: str | None = None
    body_font: str | None = None
    logo_media_id: int | None = None
    clear_logo: bool = False


def _view(k: BrandKit | None) -> dict:
    return {"colors": {**DEFAULTS, **((k.colors if k else None) or {})},
            "heading_font": k.heading_font if k else "bricolage", "body_font": k.body_font if k else "instrument",
            "logo_media_id": k.logo_media_id if k else None, "saved": bool(k),
            "updated_at": k.updated_at.isoformat() if k else None}


@router.get("/brand")
def get_kit(auth: Auth = Depends(current)):
    return _view(auth.scope.one(BrandKit))


@router.put("/brand")
def put_kit(body: KitIn, auth: Auth = Depends(require("library.settings")), db: Session = Depends(get_db)):
    k = auth.scope.one(BrandKit)
    colors = dict((k.colors if k else None) or {})
    for key, val in (body.colors or {}).items():
        if key not in COLOR_KEYS or not HEX.match(val):
            raise HTTPException(422, "Colours are written like #0e6b73")
        colors[key] = val.lower()
    for f in (body.heading_font, body.body_font):
        if f is not None and f not in FONTS:
            raise HTTPException(422, "That font isn't one of the bundled fonts")
    logo = k.logo_media_id if k else None
    if body.clear_logo:
        logo = None
    elif body.logo_media_id is not None:
        m = auth.scope.get(MediaItem, body.logo_media_id)
        if not m or not m.content_type.startswith("image/"):
            raise HTTPException(422, "The logo has to be a picture from the library")
        logo = m.id
    if not k:
        k = auth.scope.add(BrandKit())
    k.colors = colors
    if body.heading_font is not None:
        k.heading_font = body.heading_font
    if body.body_font is not None:
        k.body_font = body.body_font
    k.logo_media_id, k.updated_by, k.updated_at = logo, auth.user.id, now()
    auth.scope.audit("studio.brand", str(k.id))
    db.commit()
    return _view(k)


# ---- templates ---------------------------------------------------------------------------------------------

class TemplateIn(BaseModel):
    name: str
    doc: dict


def _trow(t: DesignTemplate) -> dict:
    return {"id": t.id, "name": t.name, "width": t.width, "height": t.height, "doc": t.doc, "created_by": t.created_by,
            "created_at": t.created_at.isoformat()}


@router.get("/templates")
def templates(auth: Auth = Depends(current)):
    return [_trow(t) for t in auth.scope.all(DesignTemplate, order_by=DesignTemplate.created_at.desc())]


@router.post("/templates", status_code=201)
def save_template(body: TemplateIn, auth: Auth = Depends(require("library.write"))):
    import json

    layout = _doc(auth, json.dumps(body.doc))
    t = auth.scope.add(DesignTemplate(name=_name(body.name), width=layout["w"], height=layout["h"], doc=layout, created_by=auth.user.id))
    auth.scope.audit("template.create", str(t.id), name=t.name)
    return _trow(t)


@router.delete("/templates/{template_id}")
def delete_template(template_id: int, auth: Auth = Depends(require("library.write")), db: Session = Depends(get_db)):
    t = auth.scope.get(DesignTemplate, template_id)
    if not t:
        raise HTTPException(404, "Not found")
    if t.created_by != auth.user.id and not can(auth.role, "library.delete"):
        raise HTTPException(403, "Only the person who made it, an owner or an admin can remove this template")
    db.delete(t)
    auth.scope.audit("template.delete", str(template_id))
    db.commit()
    return {"ok": True}
