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
from ..models import BrandKit, Design, DesignTemplate, MediaItem, now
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
# A template is a starting layout. "Use this template" makes a thumbnail (a design) and leaves the template as it is;
# "Update template" changes it in place; a new template is only made on purpose (the app asks first), and a name
# can't be used twice. Removing one puts it in Recently removed; tidying look-alikes keeps one and removes the rest.

class TemplateIn(BaseModel):
    name: str
    doc: dict


class TemplateUpdate(BaseModel):
    version: int
    name: str | None = None
    doc: dict | None = None


class MergeIn(BaseModel):
    keep: int
    remove: list[int]


def _used(auth: Auth) -> dict[int, int]:
    out: dict[int, int] = {}
    for d in auth.scope.all(Design, Design.template_id.is_not(None)):
        out[d.template_id] = out.get(d.template_id, 0) + 1
    return out


def _trow(t: DesignTemplate, used: dict[int, int] | None = None, auth: Auth | None = None) -> dict:
    mine = auth is not None and (t.created_by == auth.user.id or can(auth.role, "library.delete"))
    return {"can_change": mine and can(auth.role, "library.write"), "id": t.id, "name": t.name, "width": t.width, "height": t.height, "doc": t.doc, "created_by": t.created_by,
            "created_at": t.created_at.isoformat(), "updated_at": (t.updated_at or t.created_at).isoformat(),
            "version": t.version or 1, "used_by": (used or {}).get(t.id, 0)}


def _active(auth: Auth) -> list[DesignTemplate]:
    return auth.scope.all(DesignTemplate, DesignTemplate.removed_at.is_(None), order_by=DesignTemplate.created_at.desc())


def _get_template(auth: Auth, template_id: int) -> DesignTemplate:
    t = auth.scope.get(DesignTemplate, template_id)
    if not t or t.removed_at is not None:
        raise HTTPException(404, "Not found")
    return t


def _may_change(auth: Auth, t: DesignTemplate) -> None:
    if t.created_by != auth.user.id and not can(auth.role, "library.delete"):
        raise HTTPException(403, "Only the person who made it, an owner or an admin can change this template")


def _unique_name(auth: Auth, name: str, but: int | None = None) -> str:
    name = _name(name)
    for t in _active(auth):
        if t.id != but and t.name.casefold() == name.casefold():
            raise HTTPException(409, f"There's already a template called “{t.name}”. Open it and choose Update template, or pick another name.")
    return name


_TAIL = re.compile(r"(\s*(\(\d+\)|copy|\d+|v\d+|#\d+|-|–))+$", re.I)


def _base_name(name: str) -> str:
    return _TAIL.sub("", " ".join(name.casefold().split())).strip()


def _skeleton(doc: dict) -> list[tuple]:
    return [(x.get("type"), x.get("shape"), x.get("slot")) for x in doc.get("layers") or [] if isinstance(x, dict)]


def look_alike(a: DesignTemplate, b: DesignTemplate) -> bool:
    """Same size, and either the same name apart from a number or "copy" at the end, or nearly the same layers
    (at least 4 in 5 layers of the same kind and slot, in the same order)."""
    if (a.width, a.height) != (b.width, b.height):
        return False
    if _base_name(a.name) and _base_name(a.name) == _base_name(b.name):
        return True
    sa, sb = _skeleton(a.doc or {}), _skeleton(b.doc or {})
    if not sa or not sb:
        return False
    same = sum(1 for x, y in zip(sa, sb) if x == y)
    return same / max(len(sa), len(sb)) >= 0.8


def alike_groups(templates: list[DesignTemplate]) -> list[list[int]]:
    parent = {t.id: t.id for t in templates}

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(templates):
        for b in templates[i + 1:]:
            if look_alike(a, b):
                parent[root(a.id)] = root(b.id)
    groups: dict[int, list[int]] = {}
    for t in templates:  # newest first, as listed
        groups.setdefault(root(t.id), []).append(t.id)
    return [g for g in groups.values() if len(g) > 1]


@router.get("/templates")
def templates(auth: Auth = Depends(current)):
    used = _used(auth)
    return [_trow(t, used, auth) for t in _active(auth)]


@router.get("/templates/alike")
def templates_alike(auth: Auth = Depends(current)):
    """Groups of templates that look like copies of each other, so a person can keep one."""
    return alike_groups(_active(auth))


@router.post("/templates", status_code=201)
def save_template(body: TemplateIn, auth: Auth = Depends(require("library.write"))):
    import json

    layout = _doc(auth, json.dumps(body.doc))
    t = auth.scope.add(DesignTemplate(name=_unique_name(auth, body.name), width=layout["w"], height=layout["h"], doc=layout,
                                      created_by=auth.user.id, version=1, updated_at=now(), updated_by=auth.user.id))
    auth.scope.audit("template.create", str(t.id), name=t.name)
    return _trow(t, None, auth)


@router.put("/templates/{template_id}")
def update_template(template_id: int, body: TemplateUpdate, auth: Auth = Depends(require("library.write")),
                    db: Session = Depends(get_db)):
    """Update template: saves over it. Thumbnails already made from it keep their own layout."""
    import json

    t = _get_template(auth, template_id)
    _may_change(auth, t)
    if body.version != (t.version or 1):
        raise HTTPException(409, "Someone else changed this template while you were editing. Reopen it to see their change.")
    if body.name is not None:
        t.name = _unique_name(auth, body.name, but=t.id)
    if body.doc is not None:
        layout = _doc(auth, json.dumps(body.doc))
        if (layout["w"], layout["h"]) != (t.width, t.height):
            raise HTTPException(422, f"This template is {t.width} × {t.height}; save a different size as a new template")
        t.doc = layout
    t.version, t.updated_at, t.updated_by = (t.version or 1) + 1, now(), auth.user.id
    auth.scope.audit("template.update", str(t.id), version=t.version)
    db.commit()
    return _trow(t, _used(auth), auth)


@router.delete("/templates/{template_id}")
def delete_template(template_id: int, auth: Auth = Depends(require("library.write")), db: Session = Depends(get_db)):
    """Moves it to Recently removed. Thumbnails made from it are not changed."""
    t = _get_template(auth, template_id)
    _may_change(auth, t)
    t.removed_at = now()
    auth.scope.audit("template.delete", str(template_id), name=t.name)
    db.commit()
    return {"ok": True}


@router.post("/templates/merge")
def merge_templates(body: MergeIn, auth: Auth = Depends(require("library.write")), db: Session = Depends(get_db)):
    """Keep one, remove the others (to Recently removed). Thumbnails made from a removed one now count as made from
    the one kept; their pictures and layouts don't change."""
    keep = _get_template(auth, body.keep)
    ids = [i for i in dict.fromkeys(body.remove) if i != keep.id]
    if not ids:
        raise HTTPException(422, "Choose at least one other template to remove")
    gone = [_get_template(auth, i) for i in ids]
    for t in gone:
        if (t.width, t.height) != (keep.width, keep.height):
            raise HTTPException(422, f"“{t.name}” is a different size, so it can't be merged into “{keep.name}”")
        _may_change(auth, t)
    for d in auth.scope.all(Design, Design.template_id.in_(ids)):
        d.template_id = keep.id
    when = now()
    for t in gone:
        t.removed_at = when
    auth.scope.audit("template.merge", str(keep.id), removed=ids)
    db.commit()
    return {"kept": _trow(keep, _used(auth), auth), "removed": ids}
