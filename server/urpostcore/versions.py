"""Versioned profiles a person approves: the brand voice now, image styles later.

Rules (the same as for everything else a person approves):
  * Prompts only ever use the approved version. A draft, however good, changes nothing.
  * An approved version never changes. Editing starts a new draft version that copies it.
  * Approval names the exact draft it saw (its rev and its number of saves), so a save made
    while someone was reading can't slip through under their approval.
  * Only a person approves: the approve route takes a cookie sign-in, and no add-on route calls it.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select

from .addons import emit
from .models import ProfileVersion, now
from .scope import Scope


class VersionError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        self.message, self.status = message, status
        super().__init__(message)


def current(scope: Scope, kind: str) -> ProfileVersion | None:
    """The approved version in use, or None."""
    return scope.db.scalars(scope.select(ProfileVersion).where(ProfileVersion.scope == kind, ProfileVersion.status == "approved")
                            .order_by(ProfileVersion.rev.desc())).first()


def draft(scope: Scope, kind: str) -> ProfileVersion | None:
    return scope.db.scalars(scope.select(ProfileVersion).where(ProfileVersion.scope == kind, ProfileVersion.status == "draft")
                            .order_by(ProfileVersion.rev.desc())).first()


def history(scope: Scope, kind: str, limit: int = 10) -> list[ProfileVersion]:
    return list(scope.db.scalars(scope.select(ProfileVersion).where(ProfileVersion.scope == kind,
                                                                    ProfileVersion.status.in_(("approved", "superseded")))
                                 .order_by(ProfileVersion.rev.desc()).limit(limit)))


def start_draft(scope: Scope, kind: str, user_id: int, data: dict[str, Any] | None = None) -> ProfileVersion:
    """Opens the one draft, a copy of the approved version unless ``data`` is given. An open draft is returned as is."""
    open_draft = draft(scope, kind)
    if open_draft is not None:
        return open_draft
    approved = current(scope, kind)
    top = scope.db.scalar(select(func.max(ProfileVersion.rev)).where(ProfileVersion.org_id == scope.org_id, ProfileVersion.scope == kind)) or 0
    return scope.add(ProfileVersion(scope=kind, rev=top + 1, status="draft",
                                    data=dict(data if data is not None else (approved.data if approved else {})),
                                    based_on_rev=approved.rev if approved else None, created_by=user_id))


def edit_draft(v: ProfileVersion, data: dict[str, Any], expected_edits: int | None) -> ProfileVersion:
    if v.status != "draft":
        raise VersionError("Only a draft can be edited. Start a new draft to change the approved version.")
    if expected_edits is not None and expected_edits != v.edits:
        raise VersionError("This draft changed since you opened it. Reload to see the latest.")
    v.data = dict(data)  # reassign: JSON columns don't notice changes made in place
    v.edits += 1
    v.updated_at = now()
    return v


def approve(scope: Scope, v: ProfileVersion, user_id: int, expected_rev: int, expected_edits: int) -> ProfileVersion:
    """A person approves the exact draft they saw. The previous approved version is kept, superseded."""
    if v.status != "draft":
        raise VersionError("This version isn't waiting for approval")
    if v.rev != expected_rev or v.edits != expected_edits:
        raise VersionError("This draft changed since you opened it. Review the latest version.")
    previous = current(scope, v.scope)
    if previous is not None:
        previous.status = "superseded"
    v.status, v.approved_by, v.approved_at, v.updated_at = "approved", user_id, now(), now()
    emit(scope, f"{v.scope}.approved", rev=v.rev)
    return v


def discard(v: ProfileVersion) -> None:
    if v.status != "draft":
        raise VersionError("Only a draft can be discarded")
    v.status, v.updated_at = "discarded", now()
