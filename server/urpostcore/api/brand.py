"""The brand voice (Add-ons › Brand voice).

    GET    /api/brand                  approved version, open draft, history, and what drafts receive
    POST   /api/brand/draft            start a draft (a copy of the approved version, or a starter)
    PATCH  /api/brand/draft            save the draft
    DELETE /api/brand/draft            discard the draft
    POST   /api/brand/draft/approve    a person approves the exact draft they saw
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import brand, security, versions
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
