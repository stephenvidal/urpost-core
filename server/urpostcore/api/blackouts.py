"""Blackouts: the church's presets (Settings › Blackouts) and each live service's hidden stretches (its sheet).
See blackout.py for how they air."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import blackout, program, security
from ..broadcast.engine import Broadcaster
from ..deps import Auth, current, require
from ..models import Broadcast, CalendarEntry, ContentItem, MediaItem
from .library import media_row
from .program import _content, _open_broadcasts, _revision

router = APIRouter(tags=["blackouts"])


def _settings_view(auth: Auth) -> dict:
    s = blackout.get_settings(auth.scope.db, auth.scope.org_id)
    rows = []
    for p in s["presets"]:
        m = auth.scope.get(MediaItem, p["media_id"]) if p["media_id"] else None
        rows.append({**p, "media": media_row(m) if m is not None else None})
    return {"presets": rows, "default": s["default"], "can_edit": security.can(auth.role, "library.settings")}


@router.get("/api/blackouts/settings")
def get_settings(auth: Auth = Depends(current)):
    return _settings_view(auth)


class PresetIn(BaseModel):
    id: str | None = Field(None, max_length=40)
    name: str = Field(max_length=60)
    fade_s: float = 0.5
    look: str = "black"
    media_id: int | None = None
    mute: bool = True
    message: str = Field("", max_length=200)


class SettingsIn(BaseModel):
    presets: list[PresetIn]
    default: str | None = None


@router.put("/api/blackouts/settings")
def save_settings(body: SettingsIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    try:
        s = blackout.save_settings(auth.scope.db, request.app.state.settings, auth.scope.org_id,
                                   [p.model_dump() for p in body.presets], body.default)
    except blackout.Invalid as e:
        raise HTTPException(422, str(e)) from e
    auth.scope.audit("blackout.settings", "", presets=len(s["presets"]), default=s["default"])
    auth.scope.db.commit()
    request.app.state.broadcaster.prepare_soon(_open_broadcasts(auth))
    return _settings_view(auth)


# ---- One service ----------------------------------------------------------------------------------------------
def _on_air(auth: Auth, c: ContentItem) -> bool:
    for e in auth.scope.all(CalendarEntry, CalendarEntry.content_id == c.id, CalendarEntry.status == "publishing"):
        bc = auth.scope.one(Broadcast, Broadcast.entry_id == e.id)
        if bc is not None and bc.status in {"starting", "live"}:
            return True
    return False


def _view(auth: Auth, request: Request, c: ContentItem) -> dict:
    st = request.app.state.settings
    pub: Broadcaster = request.app.state.broadcaster
    rev = _revision(auth, c)
    main = pub.live_media(auth.scope.db, c, rev) if c.kind == "broadcast" else None
    if main is None or Broadcaster.sound_only(main) or c.archived_at is not None:
        return {"possible": False}
    pl = program.plan(auth.scope.db, st, auth.scope.org_id, c, rev.data if rev else None, main)
    ready: dict[str, bool] = {}
    for p in pl["parts"]:
        for w in p.get("windows") or []:
            ready[w["id"]] = bool(p["ready"])
    s = blackout.get_settings(auth.scope.db, auth.scope.org_id)
    rows = [{**b, "preset_name": blackout.preset(s, b["preset"])["name"], "ready": ready.get(b["id"], False),
             "skipped": b["end_s"] <= pl["start"]} for b in blackout.items(c)]
    return {"possible": True, "items": rows, "presets": [{k: p[k] for k in ("id", "name", "fade_s", "look", "mute", "message")} for p in s["presets"]],
            "default": s["default"], "duration": pl["duration"], "start": pl["start"], "video_id": main.id,
            "cinematic": bool(rev and rev.media_id and rev.media_id != c.media_id),
            "on_air": _on_air(auth, c), "can_edit": security.can(auth.role, "schedule.edit"), "notes": pl["notes"]}


@router.get("/api/content/{content_id}/blackouts")
def service_view(content_id: int, request: Request, auth: Auth = Depends(current)):
    return _view(auth, request, _content(auth, content_id))


class ItemIn(BaseModel):
    id: str | None = Field(None, max_length=40)
    start_s: float
    end_s: float
    preset: str | None = Field(None, max_length=40)
    note: str = Field("", max_length=200)


class ItemsIn(BaseModel):
    items: list[ItemIn]


@router.put("/api/content/{content_id}/blackouts")
def save_service(content_id: int, body: ItemsIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """The service's blackouts, all at once. Like the intro and closing choice this changes no revision and needs no
    approval: the service video is untouched and a blackout only hides. Refused while the service is on air (its
    running order was fixed when it started)."""
    auth.scope.lock_content(content_id)
    c = _content(auth, content_id)
    if c.archived_at is not None:
        raise HTTPException(409, "This service is archived")
    if _on_air(auth, c):
        raise HTTPException(409, "This service is on air now. Blackouts can be changed before it starts, not while it airs")
    view = _view(auth, request, c)
    if not view["possible"]:
        raise HTTPException(409, "Only a live service with a video can have blackouts")
    s = blackout.get_settings(auth.scope.db, auth.scope.org_id)
    try:
        saved = blackout.save_items(c, [i.model_dump() for i in body.items], view["duration"], s)
    except blackout.Invalid as e:
        raise HTTPException(422, str(e)) from e
    auth.scope.audit("blackout.service", str(c.id), count=len(saved),
                     ranges=[f"{b['start_s']:.0f}-{b['end_s']:.0f}" for b in saved])
    auth.scope.db.commit()
    request.app.state.broadcaster.prepare_soon(_open_broadcasts(auth, c.id))
    return _view(auth, request, c)
