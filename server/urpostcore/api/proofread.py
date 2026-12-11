"""Checking a transcript (proofread.py): ask for a check, read it, save what a person decided.

    GET  /api/library/{recording}/review   the latest check of the recording's transcript, the work under way
    POST /api/library/{recording}/review   ask for a check (jobs.create)
    PUT  /api/reviews/{id}                 save the decisions (library.write); remembered fixes go into the brand
                                           voice draft when the person may edit it (brand.write)
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import addons, cinematic, proofread, security
from ..deps import Auth, current, require
from ..models import MediaItem, TranscriptReview
from .cinematic import _ai_ready

router = APIRouter(tags=["proofread"])


def _recording(auth: Auth, media_id: int) -> MediaItem:
    m = auth.scope.get(MediaItem, media_id)
    if not m or m.removed_at is not None or m.kind != "recording":
        raise HTTPException(404, "Not found")
    return m


def _state(request: Request, auth: Auth, m: MediaItem) -> dict:
    settings = request.app.state.settings
    tr = cinematic.transcript_of(auth.scope, m)
    rv = proofread.latest(auth.scope, tr) if tr else None
    jobs = proofread.jobs_for(auth.scope, tr.id) if tr else []
    job = jobs[-1] if jobs and (rv is None or (rv.job_id or 0) < jobs[-1].id) else None
    shown = rv if rv and rv.status != "stale" else None
    return {"transcript_id": tr.id if tr else None, "addon": proofread.KIND in addons.registered_kinds(auth.scope),
            "ai": _ai_ready(request, auth.scope),
            "review": proofread.view(shown, proofread.read_doc(settings, tr) if shown else None),
            "job": cinematic._job_view(job, auth.scope) if job else None,
            "can": {"ask": security.can(auth.role, "jobs.create"), "save": security.can(auth.role, "library.write"),
                    "teach": security.can(auth.role, "brand.write")}}


@router.get("/api/library/{media_id}/review")
def get_review(media_id: int, request: Request, auth: Auth = Depends(current)):
    return _state(request, auth, _recording(auth, media_id))


@router.post("/api/library/{media_id}/review", status_code=201)
def ask_review(media_id: int, request: Request, auth: Auth = Depends(require("jobs.create"))):
    m = _recording(auth, media_id)
    tr = cinematic.transcript_of(auth.scope, m)
    if tr is None:
        raise HTTPException(409, "Transcribe the recording first")
    if proofread.KIND not in addons.registered_kinds(auth.scope):
        raise HTTPException(409, "Turn on the Cinematic Bible study add-on first: it does the checking (Settings › Add-ons)")
    rv = proofread.latest(auth.scope, tr)
    if rv is not None and rv.status == "open":
        raise HTTPException(409, "This transcript's check is waiting for a person below")
    proofread.request(auth.scope, m, tr, context={"title": m.title})
    auth.scope.db.flush()
    return _state(request, auth, m)


class Decision(BaseModel):
    id: int
    action: str = Field(pattern="^(accept|keep)$")
    text: str | None = Field(None, max_length=200)
    remember: bool = False


class SaveIn(BaseModel):
    decisions: list[Decision] = Field(default_factory=list, max_length=200)


@router.put("/api/reviews/{review_id}")
def save_review(review_id: int, body: SaveIn, request: Request, auth: Auth = Depends(require("library.write"))):
    rv = auth.scope.get(TranscriptReview, review_id)
    if not rv:
        raise HTTPException(404, "Not found")
    try:
        proofread.save(auth.scope, request.app.state.settings, rv, [d.model_dump() for d in body.decisions], auth.user.id,
                       security.can(auth.role, "brand.write"))
    except proofread.ReviewError as e:
        raise HTTPException(e.status, str(e)) from e
    m = auth.scope.get(MediaItem, rv.recording_id)
    return _state(request, auth, m) if m else {"review": proofread.view(rv)}
