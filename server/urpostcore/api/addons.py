"""People manage add-on tokens and queue jobs (cookie sign-in). Add-ons themselves use /api/addon/* with a bearer token."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import addons, security
from ..deps import Auth, get_db, require
from ..models import AddonToken, ContentItem, Event, Job, MediaItem, Revision, now
from ..scope import Scope
from ..storage import media_path

router = APIRouter(tags=["addons"])

PREFIX = "upa_"


# ---- Managed by people -------------------------------------------------------------------------------
class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str]
    kinds: list[str] = Field(default_factory=list)


def _token_row(t: AddonToken) -> dict:
    return {"id": t.id, "name": t.name, "scopes": t.scopes, "kinds": t.kinds, "created_at": t.created_at.isoformat(),
            "last_used_at": t.last_used_at.isoformat() if t.last_used_at else None, "revoked": t.revoked_at is not None}


@router.get("/api/addons")
def list_tokens(auth: Auth = Depends(require("addons.manage"))):
    return [_token_row(t) for t in auth.scope.all(AddonToken, order_by=AddonToken.id)]


@router.post("/api/addons", status_code=201)
def create_token(body: TokenIn, auth: Auth = Depends(require("addons.manage"))):
    bad = [s for s in body.scopes if s not in security.ADDON_SCOPES]
    if bad:
        raise HTTPException(422, f"Unknown scope: {bad[0]}")
    token = PREFIX + secrets.token_urlsafe(32)
    t = auth.scope.add(AddonToken(name=body.name, token_hash=addons.token_hash(token), scopes=body.scopes, kinds=body.kinds, created_by=auth.user.id))
    auth.scope.audit("addon.create", str(t.id), name=t.name)
    return {**_token_row(t), "token": token}  # the only time it is shown


@router.delete("/api/addons/{token_id}")
def revoke_token(token_id: int, auth: Auth = Depends(require("addons.manage"))):
    t = auth.scope.get(AddonToken, token_id)
    if not t:
        raise HTTPException(404, "Not found")
    t.revoked_at = t.revoked_at or now()
    auth.scope.audit("addon.revoke", str(t.id))
    return _token_row(t)


class JobIn(BaseModel):
    kind: str
    subject: dict = Field(default_factory=dict)
    payload: dict = Field(default_factory=dict)


def _job_row(j: Job) -> dict:
    return {"id": j.id, "kind": j.kind, "subject": j.subject, "payload": j.payload, "status": j.status,
            "attempts": j.attempts, "progress": j.progress, "result": j.result, "error": j.error,
            "created_at": j.created_at.isoformat()}


@router.get("/api/jobs/kinds")
def job_kinds(auth: Auth = Depends(require("jobs.create"))):
    """Which kinds of work an add-on is turned on for, so the app only offers buttons that can do something."""
    return sorted(addons.registered_kinds(auth.scope))


@router.get("/api/jobs")
def list_jobs(auth: Auth = Depends(require("jobs.create"))):
    return [_job_row(j) for j in auth.scope.all(Job, order_by=Job.id.desc())][:200]


@router.post("/api/jobs", status_code=201)
def create_job(body: JobIn, auth: Auth = Depends(require("jobs.create"))):
    """Queues work only for a kind some enabled add-on takes, so nothing waits forever for a worker that isn't there."""
    if body.kind not in addons.registered_kinds(auth.scope):
        raise HTTPException(409, "No add-on is turned on for that kind of work")
    mid = body.subject.get("media_id")
    if mid is not None and not auth.scope.get(MediaItem, mid):
        raise HTTPException(422, "No such library item")
    j = addons.queue_if_taken(auth.scope, body.kind, body.subject, body.payload)
    if j is None:
        raise HTTPException(409, "That work is already queued")
    auth.scope.audit("job.create", str(j.id), kind=j.kind)
    return _job_row(j)


@router.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: int, auth: Auth = Depends(require("jobs.create"))):
    j = auth.scope.get(Job, job_id)
    if not j:
        raise HTTPException(404, "Not found")
    if j.status in ("queued", "leased"):
        j.status, j.lease_until = "canceled", None
    return _job_row(j)


# ---- Used by add-ons ---------------------------------------------------------------------------------
@dataclass
class AddonAuth:
    token: AddonToken
    scope: Scope


def addon(scope_needed: str):
    def dep(request: Request, db: Session = Depends(get_db)) -> AddonAuth:
        header = request.headers.get("authorization", "")
        raw = header[7:] if header.lower().startswith("bearer ") else ""
        t = addons.find_token(db, raw) if raw.startswith(PREFIX) else None
        if not t or t.revoked_at is not None:
            raise HTTPException(401, "Unknown or revoked add-on token")
        if scope_needed not in (t.scopes or []):
            raise HTTPException(403, f"This token lacks the {scope_needed} scope")
        t.last_used_at = now()
        return AddonAuth(t, Scope(db, t.org_id))

    return dep


class LeaseIn(BaseModel):
    kinds: list[str] = Field(default_factory=list)


@router.post("/api/addon/jobs/lease")
def lease(body: LeaseIn, a: AddonAuth = Depends(addon("jobs.work"))):
    j = addons.lease(a.scope, a.token, body.kinds)
    return {"job": _job_row(j) if j else None, "lease_s": addons.LEASE_S}


class BeatIn(BaseModel):
    progress: float | None = None


def _mine(a: AddonAuth, job_id: int) -> Job:
    j = addons.owned(a.scope, a.token, job_id)
    if not j:
        raise HTTPException(409, "This job isn't leased to you")
    return j


@router.post("/api/addon/jobs/{job_id}/heartbeat")
def heartbeat(job_id: int, body: BeatIn, a: AddonAuth = Depends(addon("jobs.work"))):
    addons.heartbeat(_mine(a, job_id), body.progress)
    return {"ok": True}


class DoneIn(BaseModel):
    result: dict = Field(default_factory=dict)


@router.post("/api/addon/jobs/{job_id}/complete")
def complete(job_id: int, body: DoneIn, a: AddonAuth = Depends(addon("jobs.work"))):
    addons.complete(a.scope, _mine(a, job_id), body.result)
    return {"ok": True}


class FailIn(BaseModel):
    error: str
    retry: bool = True


@router.post("/api/addon/jobs/{job_id}/fail")
def fail(job_id: int, body: FailIn, a: AddonAuth = Depends(addon("jobs.work"))):
    addons.fail(a.scope, _mine(a, job_id), body.error, body.retry)
    return {"ok": True}


def _media(a: AddonAuth, media_id: int) -> MediaItem:
    m = a.scope.get(MediaItem, media_id)
    if not m:
        raise HTTPException(404, "Not found")
    return m


@router.get("/api/addon/media/{media_id}")
def media_info(media_id: int, a: AddonAuth = Depends(addon("media.read"))):
    m = _media(a, media_id)
    return {"id": m.id, "kind": m.kind, "title": m.title, "filename": m.filename, "content_type": m.content_type,
            "size": m.size, "sha256": m.sha256, "parent_id": m.parent_id}


@router.get("/api/addon/media/{media_id}/file")
def media_file(media_id: int, request: Request, a: AddonAuth = Depends(addon("media.read"))):
    m = _media(a, media_id)
    path = media_path(request.app.state.settings.media_dir, m)
    if not path.exists():
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type=m.content_type, filename=m.filename)


@router.post("/api/addon/media/{media_id}/derived", status_code=201)
async def attach_derived(media_id: int, request: Request, filename: str, kind: str = "file", title: str = "",
                         a: AddonAuth = Depends(addon("media.attach"))):
    """A file made from this one (a transcript, a clip, a thumbnail). It lands in the library; the body is the raw file."""
    parent = _media(a, media_id)
    if kind not in ("recording", "image", "document", "file"):
        raise HTTPException(422, "Unknown kind")
    data = await request.body()
    m = a.scope.add(MediaItem(
        kind=kind, title=title or filename, filename=filename, parent_id=parent.id, size=len(data),
        content_type=request.headers.get("content-type") or "application/octet-stream",
        sha256=hashlib.sha256(data).hexdigest()))
    path = media_path(request.app.state.settings.media_dir, m)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    addons.emit(a.scope, "media.added", media_id=m.id, parent_id=parent.id, by="addon")
    a.scope.audit("addon.media", str(m.id), addon=a.token.name)
    return {"id": m.id, "parent_id": parent.id, "size": m.size}


class DraftIn(BaseModel):
    title: str = ""
    body: str
    data: dict = Field(default_factory=dict)
    media_id: int | None = None
    content_id: int | None = None  # add a new revision to an existing item instead of a new item


@router.post("/api/addon/drafts", status_code=201)
def draft(body: DraftIn, a: AddonAuth = Depends(addon("drafts.create"))):
    """Writes a draft revision marked as an add-on's. It is never approved; a person does that."""
    if body.content_id is not None:
        c = a.scope.get(ContentItem, body.content_id)
        if not c:
            raise HTTPException(404, "Not found")
        rev = max(r.rev for r in a.scope.all(Revision, Revision.content_id == c.id)) + 1
    else:
        if body.media_id is not None and not a.scope.get(MediaItem, body.media_id):
            raise HTTPException(422, "No such library item")
        c = a.scope.add(ContentItem(kind="post", title=body.title, media_id=body.media_id))
        rev = 1
    a.scope.add(Revision(content_id=c.id, rev=rev, body=body.body, data=body.data, author_kind="addon", author_id=a.token.id))
    addons.emit(a.scope, "revision.created", content_id=c.id, rev=rev, by="addon")
    a.scope.audit("addon.draft", str(c.id), addon=a.token.name, rev=rev)
    return {"content_id": c.id, "rev": rev, "approved": False}


@router.get("/api/addon/events")
def events(after: int = 0, limit: int = 100, a: AddonAuth = Depends(addon("events.read"))):
    rows = a.scope.all(Event, Event.id > after, order_by=Event.id)[: max(1, min(limit, 500))]
    return {"events": [{"id": e.id, "kind": e.kind, "subject": e.subject, "at": e.at.isoformat()} for e in rows],
            "next": rows[-1].id if rows else after}
