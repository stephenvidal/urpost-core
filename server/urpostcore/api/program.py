"""Intro and closing: the church's slots (Settings › Intro and closing) and each service's choice (its sheet).
See program.py for the rules."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .. import program, security
from ..broadcast.engine import OPEN, Broadcaster
from ..broadcast.tools import find_tool, probe_duration
from ..deps import Auth, current, require
from ..models import Approval, Broadcast, CalendarEntry, ContentItem, MediaItem, Revision, as_utc, now
from ..storage import media_path
from .library import media_row

router = APIRouter(tags=["program"])
PREPARE_AHEAD = timedelta(days=8)  # after a change, upcoming services within this window get their files made at once
LINES_AFTER_S = 150                 # transcript lines shown up to this long past the start, for choosing it


def _slots(auth: Auth, request: Request) -> dict:
    st = request.app.state.settings
    s = program.get_settings(auth.scope.db, auth.scope.org_id)
    out = {}
    for role in program.ROLES:
        mid = s[role]["media_id"]
        m = auth.scope.get(MediaItem, mid) if mid else None
        here = program.usable(auth.scope.db, st, auth.scope.org_id, mid)
        length = None
        if here is not None and not program.is_image(here):
            length = probe_duration(find_tool("ffprobe", st.ffprobe), media_path(st.media_dir, here))
        out[role] = {"media_id": mid, "seconds": s[role]["seconds"], "media": media_row(m) if m is not None else None,
                     "image": bool(m is not None and program.is_image(m)), "missing": bool(mid) and here is None,
                     "length_s": round(length, 2) if length else None}
    return {**out, "intro_default": s["intro_default"], "can_edit": security.can(auth.role, "library.settings")}


def _open_broadcasts(auth: Auth, content_id: int | None = None) -> list[int]:
    soon = now() + PREPARE_AHEAD
    out = []
    for bc in auth.scope.all(Broadcast, Broadcast.status.in_(OPEN)):
        if as_utc(bc.publish_at) > soon:
            continue
        if content_id is not None:
            e = auth.scope.get(CalendarEntry, bc.entry_id)
            if e is None or e.content_id != content_id:
                continue
        out.append(bc.id)
    return out


@router.get("/api/program/settings")
def get_settings(request: Request, auth: Auth = Depends(current)):
    return _slots(auth, request)


class SettingsIn(BaseModel):
    intro_media_id: int | None = None
    intro_seconds: float | None = None
    closing_media_id: int | None = None
    closing_seconds: float | None = None
    intro_default: str | None = None  # own | slot


@router.put("/api/program/settings")
def save_settings(body: SettingsIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    changes = {k: getattr(body, k) for k in body.model_fields_set}
    try:
        s = program.save_settings(auth.scope.db, request.app.state.settings, auth.scope.org_id, changes)
    except program.Invalid as e:
        raise HTTPException(422, str(e)) from e
    auth.scope.audit("program.settings", "", intro=s["intro"]["media_id"], intro_s=s["intro"]["seconds"],
                     closing=s["closing"]["media_id"], closing_s=s["closing"]["seconds"], intro_default=s["intro_default"])
    auth.scope.db.commit()
    request.app.state.broadcaster.prepare_soon(_open_broadcasts(auth))
    return _slots(auth, request)


# ---- One service ----------------------------------------------------------------------------------------------
def _content(auth: Auth, content_id: int) -> ContentItem:
    c = auth.scope.get(ContentItem, content_id)
    if not c:
        raise HTTPException(404, "Not found")
    return c


def _revision(auth: Auth, c: ContentItem) -> Revision | None:
    """The revision that will air: the calendar entry's, else the newest approved, else the newest."""
    entry = next((e for e in auth.scope.all(CalendarEntry, CalendarEntry.content_id == c.id, order_by=CalendarEntry.scheduled_at.desc())
                  if e.status in {"scheduled", "held", "publishing"} and e.revision_id), None)
    if entry is not None:
        return auth.scope.get(Revision, entry.revision_id)
    revs = auth.scope.all(Revision, Revision.content_id == c.id, order_by=Revision.rev)
    approved = {a.revision_id for a in auth.scope.all(Approval)}
    ok = [r for r in revs if r.id in approved]
    return (ok or revs or [None])[-1]


def _on_air(auth: Auth, c: ContentItem) -> dict | None:
    for e in auth.scope.all(CalendarEntry, CalendarEntry.content_id == c.id, CalendarEntry.status == "publishing"):
        bc = auth.scope.one(Broadcast, Broadcast.entry_id == e.id)
        if bc is not None and bc.status in {"starting", "live"}:
            order = (bc.receipt or {}).get("program") or {}
            return {"start": order.get("start", 0), "roles": [p["role"] for p in order.get("parts", [])], "notes": order.get("notes", [])}
    return None


def _view(auth: Auth, request: Request, c: ContentItem) -> dict:
    st = request.app.state.settings
    pub: Broadcaster = request.app.state.broadcaster
    rev = _revision(auth, c)
    main = pub.live_media(auth.scope.db, c, rev) if c.kind == "broadcast" else None
    if main is None or Broadcaster.sound_only(main) or c.archived_at is not None:
        return {"possible": False}
    pl = program.plan(auth.scope.db, st, auth.scope.org_id, c, rev.data if rev else None, main)
    sug = program.suggest(auth.scope.db, st, c, rev.data if rev else None)
    duration = round(pl["duration"], 2)
    edge = max([pl["choice"]["start_s"] or 0, sug["at"] or 0, pl["start"]]) + LINES_AFTER_S
    s = program.get_settings(auth.scope.db, auth.scope.org_id)
    return {
        "possible": True, "choice": pl["choice"], "suggest": {"at": sug["at"], "how": sug["how"]},
        "lines": [ln for ln in sug["lines"] if ln["start"] <= edge][:60],
        "parts": _parts(pl),
        "total": pl["total"], "start": pl["start"], "notes": pl["notes"], "duration": duration,
        "video_id": main.id, "cinematic": bool(rev and rev.media_id and rev.media_id != c.media_id), "rev": rev.rev if rev else None,
        "slots": {r: bool(s[r]["media_id"]) for r in program.ROLES}, "default": s["intro_default"],
        "on_air": _on_air(auth, c), "can_edit": security.can(auth.role, "schedule.edit"),
    }


def _parts(pl: dict) -> list[dict]:
    """The running order as the panel shows it: the service is one part, however many blackouts split it."""
    out: list[dict] = []
    for p in pl["parts"]:
        if p["role"] in {"main", "blackout"}:
            if out and out[-1]["role"] == "main":
                out[-1]["seconds"] = round(out[-1]["seconds"] + p["seconds"], 3)
                out[-1]["ready"] = out[-1]["ready"] and p["ready"]
                continue
            p = {**p, "role": "main", "inpoint": pl["start"]}
        out.append({k: p[k] for k in ("role", "media_id", "title", "image", "inpoint", "seconds", "ready")})
    return out


@router.get("/api/content/{content_id}/program")
def service_view(content_id: int, request: Request, auth: Auth = Depends(current)):
    return _view(auth, request, _content(auth, content_id))


class ChoiceIn(BaseModel):
    intro: str | None = None      # own | slot | null (follow the church's default)
    start_s: float | None = None  # where the service starts after the intro slot; null uses the suggestion
    closing: bool | None = None   # show the closing slot after it; null = yes


@router.put("/api/content/{content_id}/program")
def save_service(content_id: int, body: ChoiceIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """How this service begins and ends on air. It changes no revision and needs no approval: the service video
    itself is untouched. A service already on air keeps the running order it started with."""
    auth.scope.lock_content(content_id)
    c = _content(auth, content_id)
    if c.archived_at is not None:
        raise HTTPException(409, "This service is archived")
    view = _view(auth, request, c)
    if not view["possible"]:
        raise HTTPException(409, "Only a live service with a video can have an intro and closing")
    try:
        v = program.save_choice(c, body.intro, body.start_s, body.closing, body.model_fields_set, view["duration"])
    except program.Invalid as e:
        raise HTTPException(422, str(e)) from e
    auth.scope.audit("program.service", str(c.id), **{k: v.get(k) for k in ("intro", "start_s", "closing")})
    auth.scope.db.commit()
    request.app.state.broadcaster.prepare_soon(_open_broadcasts(auth, c.id))
    return _view(auth, request, c)
