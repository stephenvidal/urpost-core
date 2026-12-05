"""Settings › Storage: where the church's recordings live (this server, the NAS, R2), what uses the server disk, when
each recording here will move, and the two rules that keep it healthy (`storagekeep`). Reading it changes nothing;
"Tidy R2 now" lists the bucket and removes copies only as the R2 budget rule allows."""
from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from .. import addons, limits, offload, r2, security, storagekeep
from ..deps import Auth, require
from ..models import MediaItem, as_utc

router = APIRouter(prefix="/api/storage", tags=["storage"])


def _size(path: Path) -> tuple[int, int]:
    """Bytes and files under a folder (links not followed). Missing folders are empty."""
    total = files = 0
    stack = [path]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(Path(e.path))
                        elif e.is_file(follow_symlinks=False):
                            total += e.stat(follow_symlinks=False).st_size
                            files += 1
                    except OSError:
                        continue
        except OSError:
            continue
    return total, files


def _server(settings) -> dict:  # noqa: ANN001
    data = settings.data_dir
    media, _ = _size(settings.media_dir)
    folders = {"media": media}
    for name, path in (("streambox", settings.streambox_dir), ("backups", data / "backups"), ("work", data / "tmp"),
                       ("fonts", data / "fonts")):
        if path is not None and path.resolve() != data.resolve():
            folders[name] = _size(path)[0]
    data_total, _ = _size(data)
    if settings.streambox_dir is not None and data.resolve() not in settings.streambox_dir.resolve().parents:
        data_total += folders.get("streambox", 0)  # its own volume, on the same disk
    folders["database"] = sum(p.stat().st_size for p in data.glob("core.db*") if p.is_file())
    try:
        d = storagekeep.disk(settings)
    except OSError as e:
        return {"error": f"Couldn't read the disk: {e}", "folders": folders}
    known = sum(folders.values())
    return {**d, "folders": folders | {"other_data": max(0, data_total - known)},
            "outside": max(0, d["used"] - data_total)}


@router.get("")
def read(request: Request, auth: Auth = Depends(require("limits.read"))):
    s = request.app.state
    st, scope = s.settings, auth.scope
    rules = storagekeep.load(scope.db, st, scope.org_id)
    server = _server(st)
    full = bool(rules["offload_when_full"] and rules["full_pct"] > 0 and server.get("pct", 0) >= rules["full_pct"])
    wait = 0 if full else rules["offload_days"]
    nas = "offload" in addons.registered_kinds(scope)
    here, on_nas = [], {"count": 0, "bytes": 0}
    for m in scope.all(MediaItem, MediaItem.kind == "recording", MediaItem.removed_at.is_(None), order_by=MediaItem.id):
        if m.offloaded_at:
            on_nas["count"] += 1
            on_nas["bytes"] += m.size or 0
            continue
        aired = offload.aired_at(scope, m.id)
        why = offload.blocker(scope, st, m)
        moving = offload.moving(scope, m.id)
        here.append({"id": m.id, "title": m.title, "size": m.size, "made_from": m.parent_id, "keep": bool(m.keep),
                     "aired_at": aired.isoformat() if aired else None,
                     "moves_at": (aired + timedelta(days=wait)).isoformat() if aired and not m.keep else None,
                     "why": "Being moved to the NAS now" if moving else why if why else
                            ("Moves next" if nas else "Ready to move once a NAS add-on is connected"),
                     "ready": why is None and nas, "moving": moving})
    here.sort(key=lambda x: (not x["moving"], not x["ready"], x["aired_at"] is None, x["aired_at"] or "", x["id"]))
    r2_set = r2.client(st, scope.db, s.box, scope.org_id) is not None
    return {
        "rules": rules,
        "can_change": security.can(auth.role, "library.settings"),
        "server": server, "disk_full": full, "wait_days": wait,
        "nas": {"connected": nas, **on_nas},
        "here": here,
        "r2": {"set": r2_set, "usage": limits.r2_usage(scope.db, scope.org_id), "budget": rules["r2_budget_gb"],
               "free": rules["r2_free_gb"], "last_tidy": storagekeep.last_tidy(scope.db, scope.org_id)},
    }


class RulesIn(BaseModel):
    offload_days: int = Field(ge=0, le=storagekeep.MAX_DAYS)
    offload_when_full: bool = True
    r2_budget_gb: float = Field(ge=1, le=1000)


@router.put("")
def save(body: RulesIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    db = auth.scope.db
    storagekeep.save(db, auth.scope.org_id, body.model_dump())
    auth.scope.audit("storage.rules", "storage", offload_days=body.offload_days, offload_when_full=body.offload_when_full,
                     r2_budget_gb=body.r2_budget_gb)
    db.commit()
    return read(request, auth)


@router.post("/r2/tidy")
def tidy_now(request: Request, auth: Auth = Depends(require("library.settings"))):
    s = request.app.state
    got = storagekeep.tidy(s.settings, auth.scope.db, s.box, auth.scope.org_id, transport=getattr(s, "r2_transport", None))
    auth.scope.db.commit()
    if not got:
        return {"ok": False, "error": "R2 isn't set up. Add its login in Settings › Streambox."}
    return {"ok": not got.get("error"), **got}
