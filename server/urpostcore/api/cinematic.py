"""Cinematic Bible study: the church's settings, asking for one service, choosing which video it airs, and the add-on's
hand-back. See cinematic.py for the rules."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import addons, cinematic, security
from ..deps import Auth, current, require
from ..models import AddonSetting, ContentItem, MediaItem, Revision
from .addons import AddonAuth, _mine, addon
from .content import detail

router = APIRouter(tags=["cinematic"])


def _ai_ready(request: Request, auth_scope) -> bool:  # noqa: ANN001
    row = auth_scope.one(AddonSetting, AddonSetting.bundle == "ai-drafts")
    data = request.app.state.box.open(row.sealed) if row else {}
    return bool(data.get("provider") and data.get("model") and data.get("api_key"))


def _view(request: Request, auth: Auth) -> dict:
    s = cinematic.get_settings(auth.scope.db, auth.scope.org_id)
    kinds = addons.registered_kinds(auth.scope)
    return {**s, "types": list(cinematic.TYPES), "addon": cinematic.KIND in kinds, "transcribe_addon": "transcribe" in kinds,
            "proofread_addon": "proofread" in kinds, "ai": _ai_ready(request, auth.scope), "can_edit": security.can(auth.role, "library.settings")}


@router.get("/api/cinematic/settings")
def get_settings(request: Request, auth: Auth = Depends(current)):
    return _view(request, auth)


class SettingsIn(BaseModel):
    kinds: list[str] | None = None
    auto_transcribe: bool | None = None
    auto_recreate: bool | None = None
    check_transcript: bool | None = None
    intro: str | None = None            # auto | none | fixed
    intro_s: float | None = None        # with fixed
    title_after_intro: bool | None = None
    centre_label: str | None = None     # title | series


@router.put("/api/cinematic/settings")
def save_settings(body: SettingsIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    try:
        screen = {k: getattr(body, k) for k in cinematic.SCREEN if k in body.model_fields_set}
        s = cinematic.save_settings(auth.scope.db, auth.scope.org_id, body.kinds, body.auto_transcribe, body.auto_recreate, body.check_transcript, screen)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    auth.scope.audit("cinematic.settings", "", kinds=s["kinds"], auto_transcribe=s["auto_transcribe"], auto_recreate=s["auto_recreate"], check_transcript=s["check_transcript"],
                          **{k: s[k] for k in cinematic.SCREEN})
    return _view(request, auth)


def _content(auth: Auth, content_id: int) -> ContentItem:
    c = auth.scope.get(ContentItem, content_id)
    if not c:
        raise HTTPException(404, "Not found")
    return c


@router.get("/api/content/{content_id}/cinematic")
def state(content_id: int, request: Request, auth: Auth = Depends(current)):
    return cinematic.state(auth.scope, request.app.state.settings, _content(auth, content_id))


@router.post("/api/content/{content_id}/cinematic", status_code=201)
def make(content_id: int, request: Request, auth: Auth = Depends(require("jobs.create"))):
    """Asks for the cinematic version (after a transcript with word times, when there isn't one). Nothing airs from
    this: the video comes back as a draft revision for an Admin to approve."""
    auth.scope.lock_content(content_id)  # a double tap waits here, then finds the first one's job
    c = _content(auth, content_id)
    try:
        j = cinematic.request(auth.scope, request.app.state.settings, c)
    except cinematic.NotPossible as e:
        raise HTTPException(409, str(e)) from e
    auth.scope.audit("cinematic.request", str(c.id), job=j.id, first=j.kind)
    auth.scope.db.flush()
    return cinematic.state(auth.scope, request.app.state.settings, c)


class UseIn(BaseModel):
    media_id: int | None = None  # a cinematic version of this service's recording; None goes back to the recording itself


@router.put("/api/content/{content_id}/cinematic/use")
def use(content_id: int, body: UseIn, auth: Auth = Depends(require("content.write"))):
    """Which video the service airs. Changing it writes the next revision (same words and pictures), which needs
    approval again like any other change."""
    c = _content(auth, content_id)
    if c.archived_at is not None:
        raise HTTPException(409, "This service is archived")
    m = cinematic.recording_of(auth.scope, c)
    if m is None:
        raise HTTPException(409, "Only a service with a recording can have a cinematic version")
    if body.media_id is not None:
        v = auth.scope.get(MediaItem, body.media_id)
        if not cinematic.is_cinematic(v) or v.parent_id != m.id or v.removed_at is not None:
            raise HTTPException(422, "That isn't a cinematic version of this service's recording")
    prev = max(auth.scope.all(Revision, Revision.content_id == c.id), key=lambda r: r.rev)
    if (prev.media_id or None) == body.media_id:
        return detail(auth, c)
    auth.scope.add(Revision(content_id=c.id, rev=prev.rev + 1, body=prev.body, title=prev.title, data=prev.data, media_id=body.media_id,
                            thumbnail_id=prev.thumbnail_id, upcoming_thumbnail_mode=prev.upcoming_thumbnail_mode,
                            thumbnail_default_version=prev.thumbnail_default_version, replay_thumbnail_id=prev.replay_thumbnail_id,
                            replay_thumbnail_intent=prev.replay_thumbnail_intent, author_id=auth.user.id))
    auth.scope.audit("cinematic.use", str(c.id), rev=prev.rev + 1, media=body.media_id)
    addons.emit(auth.scope, "revision.created", content_id=c.id, rev=prev.rev + 1, by="user")
    return detail(auth, c)


# ---- The add-on hands back the video --------------------------------------------------------------------------
class VideoIn(BaseModel):
    media_id: int
    poster_id: int | None = None
    report: dict = Field(default_factory=dict)  # what it showed, what it left out and why, the sync check, the hashes


@router.post("/api/addon/jobs/{job_id}/cinematic-video", status_code=201)
def cinematic_video(job_id: int, body: VideoIn, a: AddonAuth = Depends(addon("jobs.work"))):
    """The service gets a new add-on draft revision with the latest words and this video as its own. Only for the
    cinematic job leased to this add-on, and never approved here."""
    if "drafts.create" not in (a.token.scopes or []):
        raise HTTPException(403, "This token lacks the drafts.create scope")
    j = _mine(a, job_id)
    m = a.scope.get(MediaItem, body.media_id)
    rec = j.subject.get("media_id")
    if j.kind != cinematic.KIND or not m or m.kind != "recording" or m.parent_id != rec or not cinematic.is_cinematic(m):
        raise HTTPException(422, "That isn't this job's cinematic video")
    c = a.scope.get(ContentItem, j.subject.get("content_id") or 0)
    if not c or c.archived_at is not None:
        raise HTTPException(404, "The service is gone")
    last = max(a.scope.all(Revision, Revision.content_id == c.id), key=lambda r: r.rev)
    poster = a.scope.get(MediaItem, body.poster_id) if body.poster_id else None
    keep = {k: body.report.get(k) for k in ("version", "shown", "dropped", "sync", "model", "plan_sha256", "seconds", "intro", "title") if k in body.report}
    info = {"job_id": j.id, "media_id": m.id, **keep}
    if poster and poster.kind == "image" and poster.parent_id == rec:
        info["poster_id"] = poster.id
    data = (dict(last.data) if isinstance(last.data, dict) else {}) | {"cinematic": info}
    a.scope.add(Revision(content_id=c.id, rev=last.rev + 1, body=last.body, title=last.title, data=data, media_id=m.id,
                         thumbnail_id=last.thumbnail_id, upcoming_thumbnail_mode=last.upcoming_thumbnail_mode,
                         thumbnail_default_version=last.thumbnail_default_version, replay_thumbnail_id=last.replay_thumbnail_id,
                         replay_thumbnail_intent=last.replay_thumbnail_intent, author_kind="addon", author_id=a.token.id))
    addons.emit(a.scope, "revision.created", content_id=c.id, rev=last.rev + 1, by="addon")
    a.scope.audit("addon.cinematic", str(c.id), addon=a.token.name, rev=last.rev + 1, media=m.id)
    return {"content_id": c.id, "rev": last.rev + 1, "approved": False}
