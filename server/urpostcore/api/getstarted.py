"""Home's "Get set up" list: what a church sets up once, in order, worked out from what exists. It only reads.
Each step says who can do it, so someone who can't is told to ask an admin rather than shown a button that 403s."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from .. import accounts, alerts, church, images, security
from ..deps import Auth, current
from ..models import BrandKit, Channel, Organization, MediaItem, ProfileVersion, Series
from .alerts import _public

router = APIRouter(prefix="/api/getstarted", tags=["get started"])


def _step(auth: Auth, key: str, title: str, detail: str, done: bool, perm: str, tab: str, action: str) -> dict:
    return {"key": key, "title": title, "detail": detail, "done": done, "can": security.can(auth.role, perm),
            "tab": tab, "action": action}


@router.get("")
def checklist(request: Request, auth: Auth = Depends(current)):
    db, scope, app = auth.scope.db, auth.scope, request.app.state
    chans = [c for c in scope.all(Channel) if c.status != "removed"]
    live = [c for c in chans if c.provider in ("youtube", "facebook") and c.status == "connected"]
    schedules = scope.all(Series, Series.removed_at.is_(None))
    recordings = scope.all(MediaItem, MediaItem.kind == "recording", MediaItem.parent_id.is_(None), MediaItem.removed_at.is_(None))
    kit = scope.one(BrandKit)
    voice = scope.one(ProfileVersion, ProfileVersion.scope == "brand", ProfileVersion.status == "approved")
    cfg, sec = alerts.get_config(db, app.box, auth.org_id)
    pub = _public(cfg, sec)
    alerts_on = bool(pub["telegram"]["ready"] or pub["email"]["ready"])
    pictures = bool(images.load(app.settings, db, app.box, auth.org_id).get("api_key"))
    steps = [
        _step(auth, "church", "Tell urPost about your church", "Your service day and time, time zone and speaker, so nothing is guessed.",
              church.view(db.get(Organization, auth.org_id))["saved"], "library.settings", "church", "Open church details"),
        _step(auth, "channels", "Connect where you go live", "Sign in to the church's YouTube channel or Facebook Page.",
              bool(live), "channels.manage", "channels", "Connect a channel"),
        _step(auth, "team", "Invite your team", "Send each person a link to set their own password.",
              accounts.team_size(db, auth.org_id) > 1, "people.manage", "people", "Invite someone"),
        _step(auth, "alerts", "Choose who hears about problems", "Telegram or email, so a dropped stream reaches a phone.",
              alerts_on, "alerts.manage", "alerts", "Set up alerts"),
        _step(auth, "schedule", "Add your weekly service", "The day and time it airs, and where it goes.",
              bool(schedules), "schedule.edit", "services", "Add a schedule"),
        _step(auth, "recording", "Add a recording", "Upload a service video, or let the streambox record one.",
              bool(recordings), "library.write", "library", "Upload a recording"),
        _step(auth, "kit", "Set the brand kit", "Colours, fonts and a logo, so every thumbnail looks like you.",
              bool(kit and (kit.logo_media_id or kit.colors)), "library.settings", "library", "Open the brand kit"),
        _step(auth, "voice", "Approve a brand voice", "How posts should sound. Drafts follow the approved version.",
              voice is not None, "brand.write", "brand", "Start the brand voice"),
        _step(auth, "pictures", "Turn on AI pictures", "Optional. Lets Studio make backgrounds for thumbnails.",
              pictures, "library.settings", "pictures", "Add a picture key"),
    ]
    return {"steps": steps, "done": sum(s["done"] for s in steps), "total": len(steps)}
