"""Appearance: the organization's white-label look (owner/admin) and a person's own mode, text size and motion."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import appearance, gfonts
from ..deps import Auth, current, get_db, require
from ..models import MediaItem, Organization

router = APIRouter(prefix="/api/appearance", tags=["appearance"])


class OrgIn(BaseModel):
    colour: str | None = None
    custom: str | None = None
    display_font: str | None = None
    body_font: str | None = None
    app_name: str | None = None
    logo_media_id: int | None = None
    clear_logo: bool = False
    reset: bool = False  # back to urPost defaults


class PrefsIn(BaseModel):
    mode: str | None = None
    text_size: int | None = None
    motion: str | None = None


def _view(request: Request, org: Organization) -> dict:
    return appearance.org_view(org, request.app.state.settings.fonts_dir)


@router.get("")
def read(request: Request, auth: Auth = Depends(current), db: Session = Depends(get_db)):
    return _view(request, db.get(Organization, auth.org_id))


@router.get("/fonts")
def fonts(kind: str = "display", q: str = "", category: str = "", limit: int = 60, offset: int = 0, auth: Auth = Depends(require("library.settings"))):
    """The Google Fonts list (bundled, works offline): suggestions for titles or text, then a search."""
    return {**gfonts.search(q, category, min(max(limit, 1), 100), max(offset, 0)), "suggested": gfonts.suggested(kind if kind in ("display", "body") else "display")}


class GetFont(BaseModel):
    kind: str = "display"


@router.post("/fonts/{font_id}")
def get_font(font_id: str, body: GetFont, request: Request, auth: Auth = Depends(require("library.settings")), db: Session = Depends(get_db)):
    """Downloads a Google font to core so it can be previewed and used without anyone's browser calling out. Fonts that
    end up not chosen are deleted when the church look is saved."""
    kind = body.kind if body.kind in ("display", "body") else "display"
    try:
        gfonts.download(request.app.state.settings.fonts_dir, auth.org_id, font_id, kind, getattr(request.app.state, "font_transport", None))
    except gfonts.FontError as e:
        raise HTTPException(502 if "Couldn't" in str(e) else 422, str(e))
    org = db.get(Organization, auth.org_id)
    return gfonts.info(request.app.state.settings.fonts_dir, auth.org_id, org.slug, font_id, kind)


@router.put("")
def save_org(body: OrgIn, request: Request, auth: Auth = Depends(require("library.settings")), db: Session = Depends(get_db)):
    org = db.get(Organization, auth.org_id)
    if body.reset:
        org.appearance = None
        auth.scope.audit("appearance.reset", str(org.id))
        db.commit()
        gfonts.cleanup(request.app.state.settings.fonts_dir, org.id, set())
        return _view(request, org)
    sent = body.model_dump(exclude_unset=True)
    try:
        fields = appearance.clean_org({k: v for k, v in sent.items() if k in ("colour", "custom", "display_font", "body_font", "app_name") and v is not None})
    except ValueError as e:
        raise HTTPException(422, str(e))
    if body.clear_logo:
        fields["logo_media_id"] = None
    elif body.logo_media_id is not None:
        m = auth.scope.get(MediaItem, body.logo_media_id)
        if not m or not m.content_type.startswith("image/"):
            raise HTTPException(422, "The logo has to be a picture from the library")
        fields["logo_media_id"] = m.id
    fonts_dir, transport = request.app.state.settings.fonts_dir, getattr(request.app.state, "font_transport", None)
    for key, kind in (("display_font", "display"), ("body_font", "body")):
        gid = appearance.google_id(fields.get(key, ""))
        if gid:  # chosen but not downloaded yet (or only half): get what's missing before saving anything
            try:
                gfonts.download(fonts_dir, org.id, gid, kind, transport)
            except gfonts.FontError as e:
                raise HTTPException(422, str(e))
    if fields:
        org.appearance = {**(org.appearance or {}), **fields}
        auth.scope.audit("appearance.org", str(org.id), fields=sorted(fields))
    db.commit()
    gfonts.cleanup(fonts_dir, org.id, appearance.in_use(org))  # fonts nobody chose any more are offloaded
    return _view(request, org)


@router.put("/me")
def save_prefs(body: PrefsIn, auth: Auth = Depends(current), db: Session = Depends(get_db)):
    """A person's own look. Only their own membership is touched, so it never changes anything for anyone else."""
    member = appearance.member_of(db, auth.user.id, auth.org_id)
    if member is None:
        raise HTTPException(403, "Sign in with a church account")
    try:
        fields = appearance.clean_prefs({k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None})
    except ValueError as e:
        raise HTTPException(422, str(e))
    if fields:
        member.prefs = {**(member.prefs or {}), **fields}
        db.commit()
    return appearance.prefs_view(member)
