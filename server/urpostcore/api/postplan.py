from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import addons, postplan
from ..deps import Auth, current, require
from ..models import Broadcast, CalendarEntry, ContentItem, Job, Series, as_utc, now

router = APIRouter(prefix="/api/postplan", tags=["posts"])

RECENT_DAYS = 60


def _state(auth: Auth, bc_id: int) -> str:
    """none | working | done, from the jobs that carry this service's plan marker."""
    jobs = [j for j in auth.scope.all(Job, Job.kind.in_(("transcribe", "draft"))) if (j.payload or {}).get("plan_broadcast_id") == bc_id]
    if any(j.status in ("queued", "leased") for j in jobs):
        return "working"
    return "done" if any(j.kind == "draft" and j.status == "succeeded" for j in jobs) else ("failed" if jobs else "none")


@router.get("/services")
def services(auth: Auth = Depends(current)):
    """Services that finished airing in the last two months: what posts can be made from them."""
    since = now() - timedelta(days=RECENT_DAYS)
    out = []
    for bc in auth.scope.all(Broadcast, Broadcast.status == "completed", Broadcast.ended_at >= since, order_by=Broadcast.ended_at.desc()):
        entry = auth.scope.get(CalendarEntry, bc.entry_id)
        c = auth.scope.get(ContentItem, entry.content_id) if entry else None
        s = auth.scope.get(Series, c.series_id) if c and c.series_id else None
        lines = ((s.post_plan or {}).get("lines") or []) if s is not None else []
        out.append({"broadcast_id": bc.id, "title": c.title if c else "Service", "series": s.name if s else None,
                    "ended_at": as_utc(bc.ended_at).isoformat(), "plan_lines": len(lines), "state": _state(auth, bc.id)})
    return out


class RunIn(BaseModel):
    broadcast_id: int
    parts: list[str] = Field(default_factory=list)  # video | clips | post; empty uses the schedule's plan


@router.post("/run", status_code=202)
def run(body: RunIn, auth: Auth = Depends(require("jobs.create"))):
    """"Make posts from this service": drafts only. Nothing is approved or scheduled."""
    bc = auth.scope.get(Broadcast, body.broadcast_id)
    if bc is None:
        raise HTTPException(404, "Not found")
    if any(p not in addons.DRAFT_PARTS for p in body.parts):
        raise HTTPException(422, f"Choose from: {', '.join(addons.DRAFT_PARTS)}")
    try:
        postplan.run_now(auth.scope, bc, body.parts)
    except postplan.PlanError as err:
        raise HTTPException(409, str(err)) from err
    auth.scope.audit("postplan.run", str(bc.id))
    return {"state": _state(auth, bc.id)}
