"""People manage add-on tokens and queue jobs (cookie sign-in). Add-ons themselves use /api/addon/* with a bearer token."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import addons, brand, offload, proofread, security, service_source, uploads
from ..deps import Auth, get_db, require
from ..models import Upload, AddonSetting, AddonToken, ContentItem, Event, Job, MediaItem, Organization, Revision, as_utc, now
from ..scope import Scope
from ..storage import media_path
from .library import _piece as library_piece

router = APIRouter(tags=["addons"])

PREFIX = addons.TOKEN_PREFIX
LAST_HEARD_EVERY_S = 10


# ---- Managed by people -------------------------------------------------------------------------------
class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str]
    kinds: list[str] = Field(default_factory=list)


def _token_row(t: AddonToken) -> dict:
    return {"id": t.id, "name": t.name, "scopes": t.scopes, "kinds": t.kinds, "created_at": t.created_at.isoformat(),
            "last_used_at": t.last_used_at.isoformat() if t.last_used_at else None, "revoked": t.revoked_at is not None,
            "bundle": t.bundle}


@router.get("/api/addons")
def list_tokens(auth: Auth = Depends(require("addons.read"))):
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
def revoke_token(token_id: int, request: Request, auth: Auth = Depends(require("addons.manage"))):
    t = auth.scope.get(AddonToken, token_id)
    if not t:
        raise HTTPException(404, "Not found")
    t.revoked_at = t.revoked_at or now()
    addons.forget_key(request.app.state.settings.addon_keys_dir, t.bundle)
    auth.scope.audit("addon.revoke", str(t.id))
    return _token_row(t)


# ---- Included with this server ---------------------------------------------------------------------------
PROVIDERS = ("anthropic", "openai", "compatible")
DEFAULT_MODEL = {"anthropic": "claude-opus-5-5", "openai": "gpt-5-mini", "compatible": ""}


def _settings_of(scope: Scope, slug: str) -> AddonSetting | None:
    return scope.one(AddonSetting, AddonSetting.bundle == slug)


def _public_settings(request: Request, scope: Scope, slug: str) -> dict | None:
    """What a person may see of an add-on's settings: never the key itself, only whether one is set."""
    if not addons.BUNDLED[slug].settings:
        return None
    row = _settings_of(scope, slug)
    data = request.app.state.box.open(row.sealed) if row else {}
    own = bool(data.get("provider") and data.get("model") and data.get("api_key"))
    shared = not own and slug == addons.AI_BUNDLE and addons.ai_ready(scope, request.app.state.box, request.app.state.settings)
    return {"provider": data.get("provider") or None, "model": data.get("model") or "", "base_url": data.get("base_url") or "",
            "has_key": bool(data.get("api_key")), "ready": own or shared, "uses_ask_key": shared}


def _bundled_row(request: Request, scope: Scope, slug: str) -> dict:
    b = addons.BUNDLED[slug]
    t = addons.bundle_token(scope, slug)
    return {"slug": slug, "name": b.name, "blurb": b.blurb, "kinds": list(b.kinds), "scopes": list(b.scopes),
            "installed": addons.key_file(request.app.state.settings.addon_keys_dir, slug) is not None,
            "on": t is not None, "token_id": t.id if t else None,
            "last_used_at": t.last_used_at.isoformat() if t and t.last_used_at else None,
            "settings": _public_settings(request, scope, slug)}


def _bundle(slug: str) -> addons.Bundled:
    if slug not in addons.BUNDLED:
        raise HTTPException(404, "Not found")
    return addons.BUNDLED[slug]


@router.get("/api/addons/bundled")
def list_bundled(request: Request, auth: Auth = Depends(require("addons.manage"))):
    return [_bundled_row(request, auth.scope, s) for s in addons.BUNDLED]


@router.post("/api/addons/bundled/{slug}")
def turn_on_bundled(slug: str, request: Request, auth: Auth = Depends(require("addons.manage"))):
    """Turns an included add-on on (or gives it a fresh key). Nobody sees the key: it goes straight to the add-on."""
    _bundle(slug)
    keys_dir = request.app.state.settings.addon_keys_dir
    if addons.key_file(keys_dir, slug) is None:
        raise HTTPException(409, "This add-on isn't installed on this server")
    if addons.used_elsewhere(auth.scope.db, auth.scope.org_id, slug):
        raise HTTPException(409, "Another organization on this server uses this add-on; connect your own by hand")
    t = addons.turn_on(auth.scope, keys_dir, slug, auth.user.id)
    auth.scope.audit("addon.bundled.on", str(t.id), bundle=slug)
    return _bundled_row(request, auth.scope, slug)


@router.delete("/api/addons/bundled/{slug}")
def turn_off_bundled(slug: str, request: Request, auth: Auth = Depends(require("addons.manage"))):
    _bundle(slug)
    t = addons.bundle_token(auth.scope, slug)
    if t:
        t.revoked_at = now()
        auth.scope.audit("addon.bundled.off", str(t.id), bundle=slug)
    addons.forget_key(request.app.state.settings.addon_keys_dir, slug)
    return _bundled_row(request, auth.scope, slug)


class BundledSettingsIn(BaseModel):
    provider: str
    model: str = Field(default="", max_length=200)
    base_url: str = Field(default="", max_length=500)
    api_key: str | None = Field(default=None, max_length=1000)  # None keeps the saved key; "" removes it


@router.put("/api/addons/bundled/{slug}/settings")
def save_bundled_settings(slug: str, body: BundledSettingsIn, request: Request, auth: Auth = Depends(require("addons.manage"))):
    if not _bundle(slug).settings:
        raise HTTPException(404, "This add-on has no settings")
    if body.provider not in PROVIDERS:
        raise HTTPException(422, "Unknown AI provider")
    base = body.base_url.strip().rstrip("/")
    if body.provider == "compatible" and not base.startswith(("https://", "http://")):
        raise HTTPException(422, "Give the server's address, starting with https://")
    box = request.app.state.box
    row = _settings_of(auth.scope, slug) or auth.scope.add(AddonSetting(bundle=slug))
    data = box.open(row.sealed)
    if data.get("provider") != body.provider and body.api_key is None:
        data.pop("api_key", None)  # a key belongs to its provider
    data.update(provider=body.provider, model=body.model.strip() or DEFAULT_MODEL[body.provider],
                base_url=base if body.provider == "compatible" else "")
    if body.api_key is not None:
        data["api_key"] = body.api_key.strip()
    row.sealed, row.updated_by, row.updated_at = box.seal(data), auth.user.id, now()
    auth.scope.audit("addon.settings", slug, provider=body.provider, key="set" if data.get("api_key") else "not set")
    return _bundled_row(request, auth.scope, slug)


class JobIn(BaseModel):
    kind: str
    subject: dict = Field(default_factory=dict)
    payload: dict = Field(default_factory=dict)


def _job_row(j: Job) -> dict:
    return {"id": j.id, "kind": j.kind, "subject": j.subject, "payload": j.payload, "status": j.status,
            "attempts": j.attempts, "max_attempts": j.max_attempts, "progress": j.progress, "stage": j.stage,
            "worker": j.worker, "result": j.result, "error": j.error, "created_at": j.created_at.isoformat(),
            "updated_at": j.updated_at.isoformat(), "not_before": j.not_before.isoformat() if j.not_before else None}


@router.get("/api/jobs/kinds")
def job_kinds(auth: Auth = Depends(require("jobs.read"))):
    """Which kinds of work an add-on is turned on for, so the app only offers buttons that can do something."""
    return sorted(addons.registered_kinds(auth.scope))


def _job_for_people(scope: Scope, j: Job) -> dict:
    """A job as the app shows it: a queued one also says, in plain words, why it hasn't started."""
    row = _job_row(j)
    if j.status == "queued":
        row["waiting"] = addons.why_waiting(scope, j)
        row["held"] = addons.held(scope, j)  # held by the app's own rules: an owner or admin may "Start now"
    row["forced"] = j.forced_at is not None
    return row


@router.get("/api/jobs")
def list_jobs(auth: Auth = Depends(require("jobs.read"))):
    return [_job_for_people(auth.scope, j) for j in auth.scope.all(Job, order_by=Job.id.desc())[:200]]


@router.post("/api/jobs", status_code=201)
def create_job(body: JobIn, auth: Auth = Depends(require("jobs.create"))):
    """Queues work only for a kind some enabled add-on takes, so nothing waits forever for a worker that isn't there."""
    if body.kind not in addons.registered_kinds(auth.scope):
        raise HTTPException(409, "No add-on is turned on for that kind of work")
    mid = body.subject.get("media_id")
    if mid is not None and not auth.scope.get(MediaItem, mid):
        raise HTTPException(422, "No such library item")
    if body.kind == "clip":
        recording = auth.scope.get(MediaItem, body.subject.get("recording_id") or 0)
        if not recording or not service_source.for_recording(auth.scope, recording.id).allows(body.payload.get("start"), body.payload.get("end")):
            raise HTTPException(409, "Choose a clip inside the available part of the recording.")
    if body.kind == "draft":  # which drafts to write is part of the request, so nothing is written that wasn't asked for
        parts = body.payload.get("parts")
        if not isinstance(parts, list) or not parts or any(p not in addons.DRAFT_PARTS for p in parts):
            raise HTTPException(422, f"Choose what to draft: {', '.join(addons.DRAFT_PARTS)}")
        body.payload["parts"] = [p for p in addons.DRAFT_PARTS if p in parts]
        if "reminder" in parts and "next_service" not in body.payload:  # the facts the reminder may name; never made up
            from .. import postplan

            body.payload["next_service"] = postplan.next_service(auth.scope)
    j = addons.queue_if_taken(auth.scope, body.kind, body.subject, body.payload)
    if j is None:
        raise HTTPException(409, "That work is already queued")
    auth.scope.audit("job.create", str(j.id), kind=j.kind)
    return _job_for_people(auth.scope, j)


@router.post("/api/jobs/{job_id}/force")
def force_job(job_id: int, auth: Auth = Depends(require("jobs.force"))):
    """Start held work now: past the pause for a service and the wait before a retry. Owners and admins only, and
    recorded, because heavy work during a service shares the server's one CPU with the live push."""
    j = auth.scope.get(Job, job_id)
    if not j:
        raise HTTPException(404, "Not found")
    if j.status != "queued":
        raise HTTPException(409, "Only work that is waiting can be started now")
    if not addons.held(auth.scope, j):
        raise HTTPException(409, addons.why_waiting(auth.scope, j) + ". Starting it now wouldn't change that")
    why = addons.why_waiting(auth.scope, j)
    addons.force(auth.scope, j)
    auth.scope.audit("job.force", str(j.id), kind=j.kind, was=why)
    return _job_for_people(auth.scope, j)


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
        # "Last heard from" is written at most every 10 s and committed at once. Left open, this write kept SQLite's single
        # write lock for the whole request, so a download streaming to an add-on made its own heartbeat fail with
        # "database is locked" and aborted the job.
        if t.last_used_at is None or (now() - as_utc(t.last_used_at)).total_seconds() >= LAST_HEARD_EVERY_S:
            t.last_used_at = now()
            db.commit()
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
    stage: str | None = None
    worker: str | None = None


def _mine(a: AddonAuth, job_id: int) -> Job:
    j = addons.owned(a.scope, a.token, job_id)
    if not j:
        raise HTTPException(409, "This job isn't leased to you")
    return j


@router.post("/api/addon/jobs/{job_id}/heartbeat")
def heartbeat(job_id: int, body: BeatIn, a: AddonAuth = Depends(addon("jobs.work"))):
    addons.heartbeat(_mine(a, job_id), body.progress, body.stage, body.worker)
    return {"ok": True}


class DoneIn(BaseModel):
    result: dict = Field(default_factory=dict)


@router.post("/api/addon/jobs/{job_id}/complete")
def complete(job_id: int, body: DoneIn, request: Request, a: AddonAuth = Depends(addon("jobs.work"))):
    j = _mine(a, job_id)
    addons.complete(a.scope, j, body.result)
    if j.kind == proofread.KIND:  # the transcript check: core keeps only what it can find in the transcript
        proofread.after_job(a.scope, request.app.state.settings, j, body.result)
    return {"ok": True}


class ClipVideoIn(BaseModel):
    media_id: int
    poster_id: int | None = None  # a frame of it, so the app can show the clip before it plays


@router.post("/api/addon/jobs/{job_id}/clip-video", status_code=201)
def clip_video(job_id: int, body: ClipVideoIn, a: AddonAuth = Depends(addon("jobs.work"))):
    """Hands back a rendered clip: the post gets a new draft revision with the latest words and this video.
    Only for the clip job leased to this add-on (a newer cut cancels an older one), and never approved here."""
    if "drafts.create" not in (a.token.scopes or []):
        raise HTTPException(403, "This token lacks the drafts.create scope")
    j = _mine(a, job_id)
    m = a.scope.get(MediaItem, body.media_id)
    if j.kind != "clip" or not m or m.kind != "clip" or m.parent_id != j.subject.get("recording_id"):
        raise HTTPException(422, "That isn't this job's clip")
    c = a.scope.get(ContentItem, j.subject.get("content_id") or 0)
    if not c:
        raise HTTPException(404, "The post is gone")
    last = max(a.scope.all(Revision, Revision.content_id == c.id), key=lambda r: r.rev)
    p = j.payload or {}
    if not service_source.for_recording(a.scope, m.parent_id).allows(p.get("start"), p.get("end")):
        raise HTTPException(409, "The recording changed. Check the clip against the current hidden sections.")
    clip = {k: p.get(k) for k in ("start", "end", "format", "captions")} | {"job_id": j.id}
    clip.update({k: p[k] for k in ("style", "pan") if k in p})
    cover = a.scope.get(MediaItem, body.poster_id) if body.poster_id else None
    thumb = last.thumbnail_id
    if cover and cover.kind == "image" and cover.parent_id == m.parent_id:
        clip["poster_id"] = cover.id
        if last.upcoming_thumbnail_mode is None:
            thumb = thumb or cover.id  # legacy drafts take a frame unless a person already chose one
    data = (dict(last.data) if isinstance(last.data, dict) else {}) | {"clip": clip}
    a.scope.add(Revision(content_id=c.id, rev=last.rev + 1, body=last.body, title=last.title, data=data, media_id=m.id,
                         thumbnail_id=thumb, upcoming_thumbnail_mode=last.upcoming_thumbnail_mode,
                         thumbnail_default_version=last.thumbnail_default_version, replay_thumbnail_id=last.replay_thumbnail_id,
                         replay_thumbnail_intent=last.replay_thumbnail_intent, author_kind="addon", author_id=a.token.id))
    addons.emit(a.scope, "revision.created", content_id=c.id, rev=last.rev + 1, by="addon")
    a.scope.audit("addon.clip", str(c.id), addon=a.token.name, rev=last.rev + 1, media=m.id)
    return {"content_id": c.id, "rev": last.rev + 1, "approved": False}


class OffloadedIn(BaseModel):
    sha256: str = Field(min_length=64, max_length=64)  # of the NAS copy, read back after it was written
    size: int = Field(gt=0)
    where: str = Field(min_length=1, max_length=500)  # the add-on's own name for the place; it is handed back for a restore


def _job_media(a: AddonAuth, job: Job, kind: str) -> MediaItem:
    m = a.scope.get(MediaItem, job.subject.get("media_id") or 0) if job.kind == kind else None
    if not m:
        raise HTTPException(422, f"This isn't a {kind} job for a library file")
    return m


@router.post("/api/addon/jobs/{job_id}/offloaded")
def offloaded(job_id: int, body: OffloadedIn, request: Request, a: AddonAuth = Depends(addon("media.offload"))):
    """The NAS has the file. Core re-hashes its own copy and deletes it only when the two checksums match and nothing
    started needing the file in the meantime; otherwise it stays here and the job fails with the reason."""
    j = _mine(a, job_id)
    m = _job_media(a, j, "offload")
    try:
        offload.offloaded_to_nas(a.scope, request.app.state.settings, m, body.sha256, body.size, body.where)
    except HTTPException as e:
        addons.fail(a.scope, j, str(e.detail), retry=False)
        a.scope.db.commit()  # the refusal is recorded even though this request answers with an error
        raise
    addons.complete(a.scope, j, {"where": body.where})
    return {"ok": True}


@router.put("/api/addon/jobs/{job_id}/restore")
def restore_piece(job_id: int, offset: int, request: Request, data: bytes = Depends(library_piece),
                  a: AddonAuth = Depends(addon("media.offload"))):
    m = _job_media(a, _mine(a, job_id), "restore")
    return {"received": offload.restore_piece(request.app.state.settings, m, offset, data), "size": m.size,
            "chunk_bytes": uploads.CHUNK}


@router.post("/api/addon/jobs/{job_id}/restore/finish")
def restore_finish(job_id: int, request: Request, a: AddonAuth = Depends(addon("media.offload"))):
    j = _mine(a, job_id)
    m = _job_media(a, j, "restore")
    offload.restore_finish(a.scope, request.app.state.settings, m)
    addons.complete(a.scope, j, {})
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


@router.get("/api/addon/media/{media_id}/derived")
def media_derived(media_id: int, a: AddonAuth = Depends(addon("media.read"))):
    """Files other add-ons made from this one, such as its transcript."""
    _media(a, media_id)
    return [{"id": m.id, "kind": m.kind, "title": m.title, "filename": m.filename, "content_type": m.content_type, "size": m.size}
            for m in a.scope.all(MediaItem, MediaItem.parent_id == media_id, MediaItem.removed_at.is_(None), order_by=MediaItem.id)]


@router.get("/api/addon/settings")
def addon_settings(request: Request, a: AddonAuth = Depends(addon("jobs.work"))):
    """An add-on reads what a person set for it (its AI key, say): an included one, or one made by hand for the same job
    on another computer. Any other key gets nothing."""
    org = a.scope.db.get(Organization, a.scope.org_id)
    slug = addons.settings_slug(a.token)
    if slug == addons.AI_BUNDLE:  # its own key, else the Ask urPost key (or URPOST_AI_* in private.env)
        found = addons.ai_settings(a.scope, request.app.state.box, request.app.state.settings)
        settings = {k: v for k, v in found.items() if k != "source"}
    else:
        row = _settings_of(a.scope, slug) if slug else None
        settings = request.app.state.box.open(row.sealed) if row else {}
    return {"org": {"name": org.name if org else "", "timezone": org.timezone if org else "UTC"}, "settings": settings}


@router.get("/api/addon/brand")
def addon_brand(a: AddonAuth = Depends(addon("drafts.create"))):
    """The approved brand voice, as drafts receive it. Without one, only the organization's name."""
    found = brand.approved(a.scope)
    org = a.scope.db.get(Organization, a.scope.org_id)
    data = found[1] if found else brand.BrandData()
    data.name = data.name or (org.name if org else "")
    return {"rev": found[0] if found else None,
            "block": brand.prompt_block(data, ["youtube", "facebook", "instagram"], approved=found is not None),
            "structure": brand.structure_text(data) if found else "",
            "opening_s": round(data.service.opening_min * 60) if found else 0,
            "avoid_words": data.avoid_words if found else [],
            "speaker": next((sp.refer_as or " ".join(x for x in (sp.title, sp.name) if x) for sp in data.speakers if sp.usual and (sp.refer_as or sp.name)), "") if found else ""}


@router.get("/api/addon/dictionary")
def addon_dictionary(a: AddonAuth = Depends(addon("media.read"))):
    """The church's transcript fixes and the names to listen for, from the approved brand voice. The transcripts add-on
    corrects new transcripts with it; media.read is enough, because it holds no words a person wrote for posts."""
    d = proofread.dictionary(a.scope)
    return {"fixes": [{"heard": h, "correct": c} for h, c in d["fixes"].items()], "names": d["names"], "rev": d["brand_rev"]}


@router.get("/api/addon/media/{media_id}/file")
def media_file(media_id: int, request: Request, a: AddonAuth = Depends(addon("media.read"))):
    m = _media(a, media_id)
    path = media_path(request.app.state.settings.media_dir, m)
    if not path.exists():
        if m.offloaded_at:  # the add-on asked for a file that lives on the NAS: start bringing it back
            offload.request_restore(a.scope, m)
            a.scope.db.commit()
            raise HTTPException(409, "This recording is on the NAS and is being brought back; try again when it is")
        raise HTTPException(404, "Not found")
    # The drafts worker fetches by id, including for jobs queued before a restriction was added.
    # A raw transcript can also carry text, words and unreviewed alternate segments outside the timed lines.
    if "draft" in (a.token.kinds or []):
        settings = request.app.state.settings
        root = service_source.root_recording(a.scope, m)
        if root:
            rules = service_source.for_recording(a.scope, root, settings)
            if rules.restricted:
                if m.filename != "transcript.json" or not m.parent_id:
                    raise HTTPException(409, "This source contains protected material. Only cleared transcript lines can be used for drafts.")
                try:
                    segments, missing = service_source.read_segments(path, rules)
                except service_source.Unavailable as e:
                    raise HTTPException(409, str(e)) from e
                return {"segments": segments, "omitted": missing,
                        "limits": {"start": rules.start, "end": rules.end, "hidden": sorted(rules.hidden)}}
    return FileResponse(path, media_type=m.content_type, filename=m.filename)


@router.post("/api/addon/media/{media_id}/derived", status_code=201)
async def attach_derived(media_id: int, request: Request, filename: str, kind: str = "file", title: str = "",
                         a: AddonAuth = Depends(addon("media.attach"))):
    """A file made from this one (a transcript, a clip, a thumbnail). It lands in the library; the body is the raw file."""
    parent = _media(a, media_id)
    if kind not in ("recording", "clip", "image", "document", "file"):
        raise HTTPException(422, "Unknown kind")
    data = await request.body()
    from ..capacity import check_space
    from io import BytesIO
    from starlette.concurrency import run_in_threadpool
    from ..thumbnail_fit import prepare
    mime = request.headers.get("content-type") or "application/octet-stream"
    replacement, filename, mime = await run_in_threadpool(prepare, BytesIO(data), len(data), kind, filename, mime)
    if replacement is not None:
        data = replacement
    check_space(a.scope, request.app.state.settings, len(data))
    m = a.scope.add(MediaItem(
        kind=kind, title=title or filename, filename=filename, parent_id=parent.id, size=len(data),
        content_type=mime,
        sha256=hashlib.sha256(data).hexdigest()))
    path = media_path(request.app.state.settings.media_dir, m)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    addons.emit(a.scope, "media.added", media_id=m.id, parent_id=parent.id, by="addon")
    a.scope.audit("addon.media", str(m.id), addon=a.token.name)
    return {"id": m.id, "parent_id": parent.id, "size": m.size}


# A big result (a rendered clip) goes up in pieces, the same ones the Library uses, so no single request has to
# carry it past a tunnel's size cap and a dropped connection resumes where the server says it stopped.
class DerivedUploadIn(BaseModel):
    filename: str = Field(min_length=1, max_length=300)
    size: int = Field(gt=0)
    kind: str = "file"
    title: str = Field("", max_length=300)
    content_type: str = Field("", max_length=100)


def _up_row(u: Upload) -> dict:
    return {"id": u.id, "size": u.size, "received": u.received, "chunk_bytes": uploads.CHUNK}


def _my_upload(a: AddonAuth, upload_id: int) -> Upload:
    u = a.scope.get(Upload, upload_id)
    if not u or u.token_id != a.token.id:
        raise HTTPException(404, "Not found")
    return u


@router.post("/api/addon/media/{media_id}/derived/uploads", status_code=201)
def start_derived_upload(media_id: int, body: DerivedUploadIn, request: Request, a: AddonAuth = Depends(addon("media.attach"))):
    parent = _media(a, media_id)
    if body.kind not in ("recording", "clip", "image", "document", "file"):
        raise HTTPException(422, "Unknown kind")
    u = uploads.start(a.scope, request.app.state.settings, filename=body.filename, size=body.size, title=body.title or body.filename,
                      kind=body.kind, content_type=body.content_type, parent_id=parent.id, token_id=a.token.id, created_by=a.token.created_by)
    return _up_row(u)


@router.get("/api/addon/uploads/{upload_id}")
def derived_upload_status(upload_id: int, a: AddonAuth = Depends(addon("media.attach"))):
    return _up_row(_my_upload(a, upload_id))


@router.put("/api/addon/uploads/{upload_id}")
def derived_upload_piece(upload_id: int, offset: int, request: Request, data: bytes = Depends(library_piece),
                         a: AddonAuth = Depends(addon("media.attach"))):
    return _up_row(uploads.append(a.scope, request.app.state.settings, _my_upload(a, upload_id), offset, data))


@router.post("/api/addon/uploads/{upload_id}/finish", status_code=201)
def finish_derived_upload(upload_id: int, request: Request, a: AddonAuth = Depends(addon("media.attach"))):
    u = _my_upload(a, upload_id)
    parent_id = u.parent_id
    m = uploads.finish(a.scope, request.app.state.settings, u)
    a.scope.db.flush()
    addons.emit(a.scope, "media.added", media_id=m.id, parent_id=parent_id, by="addon")
    a.scope.audit("addon.media", str(m.id), addon=a.token.name)
    out = {"id": m.id, "parent_id": parent_id, "size": m.size}
    a.scope.db.commit()  # before the answer: the add-on hands this id back in its very next request
    return out


@router.delete("/api/addon/uploads/{upload_id}")
def cancel_derived_upload(upload_id: int, request: Request, a: AddonAuth = Depends(addon("media.attach"))):
    uploads.cancel(a.scope, request.app.state.settings, _my_upload(a, upload_id))
    return {"ok": True}


class DraftIn(BaseModel):
    title: str = ""
    body: str
    data: dict = Field(default_factory=dict)
    media_id: int | None = None
    content_id: int | None = None  # add a new revision to an existing item instead of a new item


@router.post("/api/addon/drafts", status_code=201)
def draft(body: DraftIn, a: AddonAuth = Depends(addon("drafts.create"))):
    """Writes a draft revision marked as an add-on's. It is never approved; a person does that."""
    ai = body.data.get("ai")
    if isinstance(ai, dict) and isinstance(ai.get("recording_id"), int):
        rules = service_source.for_recording(a.scope, ai["recording_id"])
        if rules.check_timing or (ai.get("part") == "clip" and rules.restricted and not rules.allows(ai.get("start"), ai.get("end"))):
            raise HTTPException(409, "Review the recording and its hidden sections before drafting this clip.")
        if rules.restricted and ai.get("part") == "video":
            body.media_id = None  # a description may be useful without attaching the entire uncut recording
    if body.content_id is not None:
        c = a.scope.get(ContentItem, body.content_id)
        if not c:
            raise HTTPException(404, "Not found")
        prev = max(a.scope.all(Revision, Revision.content_id == c.id), key=lambda r: r.rev)
        rev, thumb = prev.rev + 1, prev.thumbnail_id
    else:
        if body.media_id is not None and not a.scope.get(MediaItem, body.media_id):
            raise HTTPException(422, "No such library item")
        c = a.scope.add(ContentItem(kind="post", title=body.title, media_id=body.media_id))
        rev, thumb, prev = 1, None, None
        if isinstance(ai, dict):
            from .. import postplan
            purpose = next((k for k, part in postplan.AI_PART.items() if part == ai.get("part")), None)
            if purpose:
                postplan.prefill(a.scope, c, purpose)
    a.scope.add(Revision(content_id=c.id, rev=rev, body=body.body, title=prev.title if prev else None, data=body.data, thumbnail_id=thumb,
                         upcoming_thumbnail_mode=prev.upcoming_thumbnail_mode if prev else None,
                         thumbnail_default_version=prev.thumbnail_default_version if prev else None,
                         replay_thumbnail_id=prev.replay_thumbnail_id if prev else None,
                         replay_thumbnail_intent=prev.replay_thumbnail_intent if prev else None,
                         author_kind="addon", author_id=a.token.id))
    addons.emit(a.scope, "revision.created", content_id=c.id, rev=rev, by="addon")
    a.scope.audit("addon.draft", str(c.id), addon=a.token.name, rev=rev)
    return {"content_id": c.id, "rev": rev, "approved": False}


@router.get("/api/addon/events")
def events(after: int = 0, limit: int = 100, a: AddonAuth = Depends(addon("events.read"))):
    rows = a.scope.all(Event, Event.id > after, order_by=Event.id)[: max(1, min(limit, 500))]
    return {"events": [{"id": e.id, "kind": e.kind, "subject": e.subject, "at": e.at.isoformat()} for e in rows],
            "next": rows[-1].id if rows else after}
