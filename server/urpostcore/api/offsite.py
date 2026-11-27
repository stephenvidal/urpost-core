from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import backup, offsite
from ..deps import Auth, require

router = APIRouter(prefix="/api/offsite", tags=["offsite"])


def _view(request: Request, auth: Auth) -> dict:
    s = request.app.state.settings
    from .. import r2

    v = r2.load(s, auth.scope.db, request.app.state.box, auth.org_id)
    age = backup.newest_age_s(s)
    return {**offsite.status(auth.scope.db, request.app.state.box, auth.org_id),
            "r2_ready": bool(v["account_id"] and v["bucket"] and v["key_id"] and v["secret"]),
            "local_age_h": None if age is None else round(age / 3600, 1), "local_count": len(backup.list_backups(s))}


@router.get("")
def read(request: Request, auth: Auth = Depends(require("library.settings"))):
    return _view(request, auth)


@router.post("/enable")
def enable(request: Request, auth: Auth = Depends(require("library.settings"))):
    """Turns the copy on and returns the recovery key, once. Needs the R2 login to be saved first."""
    out = _view(request, auth)
    if not out["r2_ready"]:
        raise HTTPException(409, "Save the R2 login first (Settings › Streambox)")
    key = offsite.enable(auth.scope.db, request.app.state.box, auth.org_id)
    auth.scope.audit("offsite.enable", "")  # never the key
    return {**_view(request, auth), "recovery_key": key}


@router.delete("")
def disable(request: Request, auth: Auth = Depends(require("library.settings"))):
    offsite.disable(auth.scope.db, auth.org_id)
    auth.scope.audit("offsite.disable", "")
    return _view(request, auth)


@router.post("/run")
def run_now(request: Request, auth: Auth = Depends(require("library.settings"))):
    """Makes a fresh backup and copies it to R2 now."""
    s, db = request.app.state.settings, auth.scope.db
    if not offsite.status(db, request.app.state.box, auth.org_id)["enabled"]:
        raise HTTPException(409, "Turn the off-site copy on first")
    made = backup.create_backup(s, s.backup_keep)
    try:
        offsite.upload(s, db, request.app.state.box, auth.org_id, made, transport=getattr(request.app.state, "r2_transport", None))
    except offsite.OffsiteError as e:
        db.commit()  # keep the error on the status
        raise HTTPException(502, str(e)) from e
    auth.scope.audit("offsite.run", "")
    return _view(request, auth)


@router.post("/verify")
def verify(request: Request, auth: Auth = Depends(require("library.settings"))):
    """The restore test: fetch the newest copy, decrypt it, open it like a restore. Changes nothing on this server."""
    try:
        result = offsite.verify(request.app.state.settings, auth.scope.db, request.app.state.box, auth.org_id,
                                transport=getattr(request.app.state, "r2_transport", None))
    except offsite.OffsiteError as e:
        raise HTTPException(409, str(e)) from e
    auth.scope.audit("offsite.verify", "", **result)
    return {**_view(request, auth), "result": result}
