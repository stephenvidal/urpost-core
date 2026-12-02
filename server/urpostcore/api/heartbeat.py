from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import heartbeat, limits
from ..deps import Auth, get_db, require

router = APIRouter(tags=["heartbeat"])


@router.get("/api/heartbeat")
def beat(request: Request, db=Depends(get_db)):
    """For the outside check. Needs its own bearer token (never a person's login); 200 healthy, 503 not."""
    presented = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
    if not heartbeat.token_ok(db, presented, request.app.state.settings.heartbeat_token):
        raise HTTPException(401, "Not allowed")
    limits.note_seen(db, "heartbeat")
    ok, facts = heartbeat.status(db, request.app.state.broadcaster)
    return JSONResponse(facts, status_code=200 if ok else 503, headers={"Cache-Control": "no-store"})


@router.get("/api/heartbeat/settings")
def settings_read(request: Request, auth: Auth = Depends(require("alerts.manage"))):
    return {"token_set": heartbeat.has_token(auth.scope.db, auth.scope.org_id),
            "env_token": bool(request.app.state.settings.heartbeat_token)}


@router.post("/api/heartbeat/token")
def settings_make(auth: Auth = Depends(require("alerts.manage"))):
    """A new token, shown once. The old one stops working."""
    token = heartbeat.make_token(auth.scope.db, auth.scope.org_id)
    auth.scope.audit("heartbeat.token")
    return {"token": token}


@router.delete("/api/heartbeat/token")
def settings_forget(auth: Auth = Depends(require("alerts.manage"))):
    heartbeat.forget_token(auth.scope.db, auth.scope.org_id)
    auth.scope.audit("heartbeat.token_removed")
    return {"ok": True}
