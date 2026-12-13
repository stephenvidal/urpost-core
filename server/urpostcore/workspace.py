"""Shared, version-checked storage for small pieces of work. Topics are fixed by each handler."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import update

from .deps import Auth
from .models import Organization, WorkspaceNote, as_utc, now


def lock(auth: Auth) -> None:
    # Even the first save must serialize on SQLite, before a note exists.
    auth.scope.db.execute(update(Organization).where(Organization.id == auth.org_id).values(id=Organization.id))


def read(auth: Auth, topic: str, subject: str = "", *, private: bool = False) -> WorkspaceNote | None:
    return auth.scope.one(WorkspaceNote, WorkspaceNote.topic == topic, WorkspaceNote.subject == subject,
                          WorkspaceNote.user_id == (auth.user.id if private else 0))


def describe(note: WorkspaceNote | None) -> dict:
    if note is None:
        return {"version": 0, "value": {}, "updated_at": None}
    return {"version": note.version, "value": note.value, "updated_at": as_utc(note.updated_at).isoformat()}


def write(auth: Auth, topic: str, value: dict, expected: int, subject: str = "", *, private: bool = False) -> WorkspaceNote:
    lock(auth)
    note = read(auth, topic, subject, private=private)
    if note:
        auth.scope.db.refresh(note)
    if expected != (note.version if note else 0):
        raise HTTPException(409, "Another session saved changes. Reload the latest version before continuing.")
    if not note:
        return auth.scope.add(WorkspaceNote(user_id=auth.user.id if private else 0, topic=topic, subject=subject,
                                            value=value, updated_by=auth.user.id))
    note.value, note.updated_by, note.updated_at = value, auth.user.id, now()
    note.version += 1
    auth.scope.db.flush()
    return note
