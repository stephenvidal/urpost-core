"""Appearance: the organization's white-label look (owner/admin) and a person's own mode, text size and motion."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import appearance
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


@router.get("")
def read(auth: Auth = Depends(current), db: Session = Depends(get_db)):
    return appearance.org_view(db.get(Organization, auth.org_id))


@router.put("")
def save_org(body: OrgIn, auth: Auth = Depends(require("library.settings")), db: Session = Depends(get_db)):
    org = db.get(Organization, auth.org_id)
    if body.reset:
        org.appearance = None
        auth.scope.audit("appearance.reset", str(org.id))
        db.commit()
        return appearance.org_view(org)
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
    if fields:
        org.appearance = {**(org.appearance or {}), **fields}
        auth.scope.audit("appearance.org", str(org.id), fields=sorted(fields))
    db.commit()
    return appearance.org_view(org)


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
