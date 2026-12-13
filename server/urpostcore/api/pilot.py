"""Dedicated installation controls. No copy of a login, key or database leaves this process."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from .. import pilot
from ..deps import Auth, require
from ..workspace import lock, read, write

router = APIRouter(prefix="/api/installation", tags=["installation"])


@router.get("")
def status(request: Request, auth: Auth = Depends(require("organization.manage"))):
    return pilot.status(auth, request.app.state)


@router.get("/export")
def export_data(auth: Auth = Depends(require("organization.manage"))):
    payload = pilot.portable(auth.scope)
    auth.scope.audit("installation.export", str(auth.org_id), entries=len(payload["entries"]))
    return JSONResponse(payload, headers={"Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="urpost-editorial.json"'})


@router.post("/rehearse")
def rehearse(request: Request, auth: Auth = Depends(require("organization.manage"))):
    result = pilot.rehearse(auth, request.app.state)
    lock(auth)
    existing = read(auth, "recovery_drill")
    write(auth, "recovery_drill", result, existing.version if existing else 0)
    auth.scope.audit("installation.rehearse", str(auth.org_id), database=result["database"], playable=result["media"])
    return result
