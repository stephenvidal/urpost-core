from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from ..broadcast import preflight
from ..deps import Auth, current, require
from ..models import Broadcast, BroadcastDestination, CalendarEntry, Channel, as_utc

router = APIRouter(prefix="/api/broadcasts", tags=["broadcasts"])


def _dest(auth: Auth, d: BroadcastDestination) -> dict:
    ch = auth.scope.get(Channel, d.channel_id)
    detail = d.detail or {}
    return {  # never the sealed stream address or key
        "channel_id": d.channel_id, "channel": ch.name if ch else None, "status": d.status, "watch_url": d.watch_url,
        "error": d.error, "live": detail.get("live"), "outcome": detail.get("outcome"), "summary": detail.get("summary"),
        "drops": detail.get("drops"), "off_air_s": detail.get("off_air_s"),
    }


def _row(auth: Auth, b: Broadcast) -> dict:
    return {
        "id": b.id, "entry_id": b.entry_id, "receipt": b.receipt, "status": b.status, "privacy": b.privacy, "duration_s": b.duration_s, "note": b.note,
        "publish_at": as_utc(b.publish_at).isoformat(),
        "started_at": as_utc(b.started_at).isoformat() if b.started_at else None,
        "ended_at": as_utc(b.ended_at).isoformat() if b.ended_at else None,
        "checks": b.checks, "reason": (b.receipt or {}).get("reason"),
        "destinations": [_dest(auth, d) for d in auth.scope.all(BroadcastDestination, BroadcastDestination.broadcast_id == b.id,
                                                                order_by=BroadcastDestination.id)],
    }


def _get(auth: Auth, entry_id: int) -> Broadcast:
    b = auth.scope.one(Broadcast, Broadcast.entry_id == entry_id)
    if b is None:
        raise HTTPException(404, "That entry is not a live broadcast")
    return b


@router.get("/{entry_id}")
def read(entry_id: int, request: Request, auth: Auth = Depends(current)):
    b = _get(auth, entry_id)
    return {**_row(auth, b), "checking": request.app.state.broadcaster.checking(b.id)}


@router.post("/{entry_id}/checks", status_code=202)
def run_checks(entry_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """Run the pre-flight checks now (they also run on their own the day before, an hour before and 15 minutes before)."""
    b = _get(auth, entry_id)
    if b.status not in ("scheduled", "primed"):
        raise HTTPException(409, "Checks run before a broadcast starts")
    auth.scope.db.commit()
    if not request.app.state.broadcaster.preflight(b.id, "manual"):
        raise HTTPException(409, "Checks are already running")
    return {"ok": True, "stages": list(preflight.STAGE_LABEL)}


@router.post("/{entry_id}/stop")
def stop(entry_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """Ends a running broadcast early. Every platform event is still closed and the receipt is still written."""
    b = _get(auth, entry_id)
    if not request.app.state.broadcaster.stop(b.id):
        raise HTTPException(409, "This broadcast isn't running")
    auth.scope.audit("broadcast.stop", str(b.id))
    return {"ok": True}


@router.post("/{entry_id}/close")
def close(entry_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """After a restart or crash a person checks each destination, then closes the broadcast out."""
    b = _get(auth, entry_id)
    auth.scope.db.commit()
    if not request.app.state.broadcaster.close(b.id, auth.user.id):
        raise HTTPException(409, "This broadcast doesn't need closing")
    return {"ok": True}
