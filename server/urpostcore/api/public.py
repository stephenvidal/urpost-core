"""The one unauthenticated route: a temporary link to a single library file, so Instagram can fetch what it posts.
The token is sealed and expiring; it names the organization and file, so there is nothing to guess."""

from __future__ import annotations

import re
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .. import gfonts, service_source
from ..deps import get_db
from ..models import MediaItem, Organization
from ..scope import Scope
from ..storage import media_path

router = APIRouter(tags=["public"])


@router.get("/api/public/media/{token}/{name}")
def public_media(token: str, name: str, request: Request, db: Session = Depends(get_db)):
    data = request.app.state.box.open(token)
    if not data or data.get("exp", 0) < time.time():
        raise HTTPException(403, "This link has expired")
    scope = Scope(db, int(data["o"]))
    m = scope.get(MediaItem, int(data["m"]))
    path = media_path(request.app.state.settings.media_dir, m) if m else None
    if not m or m.removed_at or not path.exists() or service_source.raw_blocked(scope, m, request.app.state.settings):
        raise HTTPException(404, "That file isn't available")
    return FileResponse(path, media_type=m.content_type, filename=m.filename, headers={"Cache-Control": "no-store"})  # Starlette answers Range requests


@router.get("/api/public/fonts/{slug}/{font_id}/{name}")
def public_font(slug: str, font_id: str, name: str, request: Request, db: Session = Depends(get_db)):
    """A Google font core downloaded for this church. Public on purpose: fonts are not private and the page needs them
    before anyone signs in. Only files that `gfonts.download` wrote can be asked for (the name must match exactly)."""
    org = db.query(Organization).filter_by(slug=slug).first()
    if not org or not gfonts.ID.match(font_id) or not re.fullmatch(r"\d{3}-(normal|italic)\.woff2", name):
        raise HTTPException(404, "No such font")
    path = gfonts.folder(request.app.state.settings.fonts_dir, org.id, font_id) / name
    if not path.is_file():
        raise HTTPException(404, "No such font")
    return FileResponse(path, media_type="font/woff2", headers={"Cache-Control": "public, max-age=31536000, immutable"})
