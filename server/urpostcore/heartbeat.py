"""The outside heartbeat (M5). A free check that runs somewhere else (a Cloudflare Worker, every minute) asks
`GET /api/heartbeat` with a bearer token. A 200 means the app answers and, if a service is on air, that its broadcaster
is alive and has saved its health lately. Anything else (no answer, 503) is what the Worker tells the team about.

The token is made in Settings › Alerts (shown once, only its hash is kept) or set as URPOST_HEARTBEAT_TOKEN."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Broadcast, BroadcastDestination, CalendarEntry, ContentItem, ServerState, as_utc

STALE_S = 120  # a service on air whose destinations haven't saved health for this long is stalled
SOON = timedelta(hours=3)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _row(org_id: int) -> str:
    return f"heartbeat:{org_id}"


def make_token(db: Session, org_id: int) -> str:
    """A new token for this organization; the old one stops working. Returned once, only its hash is stored."""
    token = "uph_" + secrets.token_urlsafe(24)
    row = db.get(ServerState, _row(org_id))
    if row is None:
        db.add(ServerState(key=_row(org_id), value={"hash": _hash(token)}))
    else:
        row.value = {"hash": _hash(token)}
    return token


def forget_token(db: Session, org_id: int) -> None:
    row = db.get(ServerState, _row(org_id))
    if row is not None:
        db.delete(row)


def has_token(db: Session, org_id: int) -> bool:
    row = db.get(ServerState, _row(org_id))
    return bool(row and (row.value or {}).get("hash"))


def token_ok(db: Session, presented: str, env_token: str | None) -> bool:
    if not presented:
        return False
    if env_token and hmac.compare_digest(presented, env_token):
        return True
    h = _hash(presented)
    for row in db.scalars(select(ServerState).where(ServerState.key.like("heartbeat:%"))):
        if hmac.compare_digest((row.value or {}).get("hash", ""), h):
            return True
    return False


def status(db: Session, broadcaster, now: datetime | None = None) -> tuple[bool, dict]:
    """(ok, facts). Facts name no person, no channel and no title."""
    now = now or datetime.now(timezone.utc)
    on_air = db.scalars(select(Broadcast).where(Broadcast.status.in_(("starting", "live")))).all()
    out: dict = {"ok": True, "now": now.isoformat(), "on_air": len(on_air)}
    for b in on_air:
        if not broadcaster.running(b.id):
            return False, {**out, "ok": False, "problem": "a service is on air but its broadcaster is not running"}
        saved = [as_utc(datetime.fromisoformat(d.detail["live"]["at"])) for d in db.scalars(
            select(BroadcastDestination).where(BroadcastDestination.broadcast_id == b.id)) if (d.detail or {}).get("live", {}).get("at")]
        started = as_utc(b.started_at) if b.started_at else now
        if (now - started).total_seconds() > STALE_S and (not saved or (now - max(saved)).total_seconds() > STALE_S):
            return False, {**out, "ok": False, "problem": f"on air, but nothing has saved its health for over {STALE_S} s"}
    soon = db.scalars(select(CalendarEntry).join(ContentItem, ContentItem.id == CalendarEntry.content_id).where(
        ContentItem.kind == "broadcast", CalendarEntry.status == "scheduled", CalendarEntry.scheduled_at >= now,
        CalendarEntry.scheduled_at <= now + SOON).order_by(CalendarEntry.scheduled_at)).first()
    out["next_start_s"] = round((as_utc(soon.scheduled_at) - now).total_seconds()) if soon else None
    return True, out
