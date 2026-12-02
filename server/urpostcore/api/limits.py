"""Settings › Limits and status: meters for each limit and each part's last sign of life. Read only, apart from
"Measure R2 now", which lists the bucket at once instead of waiting for the hourly pass."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from .. import limits
from ..deps import Auth, require

router = APIRouter(prefix="/api/limits", tags=["limits"])


@router.get("")
def read(request: Request, auth: Auth = Depends(require("limits.read"))):
    s = request.app.state
    return limits.report(s.settings, auth.scope.db, s.box, auth.scope.org_id, getattr(s, "streambox", None))


@router.post("/r2/measure")
def measure_r2(request: Request, auth: Auth = Depends(require("library.settings"))):
    s = request.app.state
    got = limits.refresh_r2(s.settings, auth.scope.db, s.box, auth.scope.org_id,
                            transport=getattr(s, "r2_transport", None), force=True)
    return {"ok": not got.get("error"), "error": got.get("error"), "bytes": got.get("bytes")}
