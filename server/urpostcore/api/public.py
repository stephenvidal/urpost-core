"""The one unauthenticated route: a temporary link to a single library file, so Instagram can fetch what it posts.
The token is sealed and expiring; it names the organization and file, so there is nothing to guess."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..deps import get_db
from ..models import MediaItem
from ..scope import Scope
from ..storage import media_path

router = APIRouter(tags=["public"])


@router.get("/api/public/media/{token}/{name}")
def public_media(token: str, name: str, request: Request, db: Session = Depends(get_db)):
    data = request.app.state.box.open(token)
    if not data or data.get("exp", 0) < time.time():
        raise HTTPException(403, "This link has expired")
    m = Scope(db, int(data["o"])).get(MediaItem, int(data["m"]))
    path = media_path(request.app.state.settings.media_dir, m) if m else None
    if not m or not path.exists():
        raise HTTPException(404, "That file isn't available")
    return FileResponse(path, media_type=m.content_type, filename=m.filename)  # Starlette answers Range requests
