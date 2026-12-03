"""The brand voice (Add-ons › Brand voice).

    GET    /api/brand                  approved version, open draft, history, and what drafts receive
    POST   /api/brand/draft            start a draft (a copy of the approved version, or a starter)
    PATCH  /api/brand/draft            save the draft
    DELETE /api/brand/draft            discard the draft
    POST   /api/brand/draft/approve    a person approves the exact draft they saw
    GET    /api/brand/learn/{content}  what a person's edit of an AI draft suggests (batch 3)
    POST   /api/brand/learn/{content}  put the chosen suggestions in the draft; /dismiss says "not now"
    POST   /api/brand/not-like-us      a thumbs-down: keep the draft's words as "doesn't sound like us", in the draft
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import brand, learn, security, versions
from ..deps import Auth, current, require
from ..models import Organization, ProfileVersion, User

router = APIRouter(prefix="/api/brand", tags=["brand"])


class DraftIn(BaseModel):
    data: dict[str, Any] = Field(default_factory=dict)
    expected_edits: int | None = None


class ApproveIn(BaseModel):
    rev: int
    edits: int


def _guard(fn):
    try:
        return fn()
    except versions.VersionError as e:
        raise HTTPException(e.status, e.message) from e


def _out(auth: Auth, v: ProfileVersion | None) -> dict | None:
    if v is None:
        return None
    names = {u.id: u.name or u.email for u in (auth.scope.db.get(User, i) for i in {v.created_by, v.approved_by} if i) if u}
    return {"rev": v.rev, "status": v.status, "edits": v.edits, "based_on_rev": v.based_on_rev,
            "data": brand.clean(v.data).model_dump(),  # every field present, even on versions older than a field
            "created_by": names.get(v.created_by or 0), "approved_by": names.get(v.approved_by or 0),
            "approved_at": v.approved_at.isoformat() if v.approved_at else None, "updated_at": v.updated_at.isoformat()}


def _state(auth: Auth) -> dict:
    approved = versions.current(auth.scope, brand.SCOPE)
    open_draft = versions.draft(auth.scope, brand.SCOPE)
    shown = open_draft or approved
    data = brand.clean(shown.data) if shown else brand.BrandData()
    return {
        "approved": _out(auth, approved), "draft": _out(auth, open_draft),
        "history": [_out(auth, v) for v in versions.history(auth.scope, brand.SCOPE)],
        "preview": brand.prompt_block(data, ["youtube", "facebook", "instagram"]) if shown else "",
        "sample": brand.sample_post(data) if shown else "",
        "defaults": brand.BrandData().model_dump(),
        "can": {"edit": security.can(auth.role, "brand.write"), "approve": security.can(auth.role, "brand.approve")},
    }


def _draft(auth: Auth) -> ProfileVersion:
    v = versions.draft(auth.scope, brand.SCOPE)
    if v is None:
        raise HTTPException(404, "There's no draft. Start one first.")
    return v


@router.get("")
def get_brand(auth: Auth = Depends(current)):
    return _state(auth)


@router.post("/draft")
def start_draft(auth: Auth = Depends(require("brand.write"))):
    data = None
    if versions.current(auth.scope, brand.SCOPE) is None and versions.draft(auth.scope, brand.SCOPE) is None:
        org = auth.scope.db.get(Organization, auth.scope.org_id)
        data = brand.starter(org.name if org else "").model_dump()
    v = versions.start_draft(auth.scope, brand.SCOPE, auth.user.id, data)
    auth.scope.audit("brand.draft", str(v.rev))
    return _state(auth)


@router.patch("/draft")
def save_draft(body: DraftIn, auth: Auth = Depends(require("brand.write"))):
    v = _draft(auth)
    _guard(lambda: versions.edit_draft(v, brand.clean(body.data).model_dump(), body.expected_edits))
    return _state(auth)


@router.delete("/draft")
def discard_draft(auth: Auth = Depends(require("brand.write"))):
    v = _draft(auth)
    _guard(lambda: versions.discard(v))
    auth.scope.audit("brand.discard", str(v.rev))
    return _state(auth)


@router.post("/draft/approve")
def approve_draft(body: ApproveIn, auth: Auth = Depends(require("brand.approve"))):
    """A person approves exactly the draft they saw. Add-ons have no route to this."""
    v = _draft(auth)
    _guard(lambda: versions.approve(auth.scope, v, auth.user.id, body.rev, body.edits))
    auth.scope.audit("brand.approve", str(v.rev))
    return _state(auth)


class LearnIn(BaseModel):
    ids: list[str] = Field(default_factory=list)
    platform: str = ""


class MissIn(BaseModel):
    content_id: int
    reasons: list[str] = Field(default_factory=list)
    note: str = ""
    platform: str = ""


@router.get("/learn/{content_id}")
def learn_offer(content_id: int, auth: Auth = Depends(current)):
    """What a person's edit of an AI draft suggests. Plain rules, no AI call; nothing changes until a person picks."""
    done = learn.is_done(auth.scope, content_id)
    return {"suggestions": [] if done else learn.suggestions(auth.scope, content_id), "done": done,
            "can": security.can(auth.role, "brand.write")}


@router.post("/learn/{content_id}")
def learn_apply(content_id: int, body: LearnIn, auth: Auth = Depends(require("brand.write"))):
    changed = _guard(lambda: learn.apply(auth.scope, content_id, body.ids, auth.user.id, body.platform))
    if not changed:
        raise HTTPException(422, "Pick at least one thing to keep")
    auth.scope.audit("brand.learn", str(content_id), kept=len(changed))
    return {"changed": changed, **_state(auth)}


@router.post("/learn/{content_id}/dismiss")
def learn_dismiss(content_id: int, auth: Auth = Depends(require("content.write"))):
    if learn.pair(auth.scope, content_id) is None:
        raise HTTPException(404, "There's nothing to learn from on this post")
    learn.mark_done(auth.scope, content_id, "dismissed")
    return {"ok": True}


@router.post("/not-like-us")
def not_like_us(body: MissIn, auth: Auth = Depends(require("brand.write"))):
    """A thumbs-down on an AI draft. It goes in the brand voice draft, which an Admin approves."""
    try:
        rev = _guard(lambda: learn.not_like_us(auth.scope, body.content_id, body.reasons, body.note, auth.user.id, body.platform))
    except LookupError as e:
        raise HTTPException(422, str(e)) from None
    auth.scope.audit("brand.not_like_us", str(body.content_id), reasons=len(body.reasons))
    return {"rev": rev, **_state(auth)}
