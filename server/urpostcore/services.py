"""The Service aggregate (Phase 2, Dec 9, 2026): one place that answers "what is this service and where does it stand".

A live service is still stored as before (a broadcast content item, its revisions and approvals, a calendar entry, a
weekly-schedule slot, a broadcast), so nothing that airs moved. What is new:

  * a `services` row per live service: a stable anchor for the Service page and later phases (made for every
    broadcast item with a recording, backfilled at start-up; nothing is stored twice);
  * one answer for its stage and its approval (`view`), used by the Service page, Home and Ready to air;
  * one approval rule: everything viewers see (title, description, thumbnail, the video and what airs) is part of
    a revision and needs approval (`changes` says what differs from the one that airs). The single exception is an
    emergency hide (airs.py), which can only take picture and sound away.
"""

from __future__ import annotations

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from . import airs as airs_mod
from .models import Approval, Broadcast, CalendarEntry, ContentItem, Revision, Service, title_of
from .scope import Scope

OPEN_ENTRY = ("scheduled", "held", "publishing")
ON_AIR = ("starting", "live", "finalizing")


def is_service(c: ContentItem | None) -> bool:
    return c is not None and c.kind == "broadcast" and bool(c.media_id)


def backfill(db: Session) -> int:
    """A `services` row for every live service that has none. Safe to run at every start; returns how many it made."""
    have = set(db.scalars(select(Service.content_id)))
    made = 0
    for c in db.scalars(select(ContentItem).where(ContentItem.kind == "broadcast", ContentItem.media_id.is_not(None))):
        if c.id not in have:
            db.add(Service(org_id=c.org_id, content_id=c.id))
            made += 1
    if made:
        db.commit()
    return made


def ensure(scope: Scope, c: ContentItem) -> Service | None:
    if not is_service(c):
        return None
    s = scope.one(Service, Service.content_id == c.id)
    if s is not None:
        return s
    # Newly created items may be opened simultaneously before the next startup backfill.
    # Serialize only the first creation, then read again under the same write lock as approval.
    scope.lock_content(c.id)
    return scope.one(Service, Service.content_id == c.id) or scope.add(Service(content_id=c.id))


def working_revisions(scope: Scope) -> list[Revision]:
    """Keep the original (source attribution), latest, every approval and any version named on the calendar.

    Older unapproved intermediate edits are still returned by the full list and individual history endpoints.
    """
    latest = scope.select(Revision).with_only_columns(Revision.content_id, func.max(Revision.rev)).group_by(Revision.content_id)
    approved = scope.select(Approval).with_only_columns(Approval.revision_id)
    calendar = scope.select(CalendarEntry).with_only_columns(CalendarEntry.revision_id)
    return scope.all(Revision, (Revision.rev == 1) | tuple_(Revision.content_id, Revision.rev).in_(latest) |
                     Revision.id.in_(approved) | Revision.id.in_(calendar), order_by=Revision.rev)


def revisions(scope: Scope, c: ContentItem) -> tuple[list[Revision], set[int]]:
    revs = scope.all(Revision, Revision.content_id == c.id, order_by=Revision.rev)
    ids = [r.id for r in revs]
    approved = {a.revision_id for a in scope.all(Approval, Approval.revision_id.in_(ids))} if ids else set()
    return revs, approved


def open_entry(scope: Scope, c: ContentItem) -> CalendarEntry | None:
    return next((e for e in scope.all(CalendarEntry, CalendarEntry.content_id == c.id, order_by=CalendarEntry.scheduled_at)
                 if e.status in OPEN_ENTRY), None)


def airing(scope: Scope, c: ContentItem, revs: list[Revision] | None = None, approved: set[int] | None = None) -> Revision | None:
    """The revision that airs (or would): the open calendar entry's, else the newest approved one, else None."""
    e = open_entry(scope, c)
    if e is not None and e.revision_id:
        r = scope.get(Revision, e.revision_id)
        if r is not None:
            return r
    if revs is None or approved is None:
        revs, approved = revisions(scope, c)
    ok = [r for r in revs if r.id in approved]
    return ok[-1] if ok else None


def changes(c: ContentItem, a: Revision | None, b: Revision | None, intro_default: str = "own") -> list[str]:
    """What a viewer would see differently in `b` than in `a`, in words. [] when they air the same."""
    if a is None or b is None or a.id == b.id:
        return []
    out = []
    if title_of(c, a) != title_of(c, b):
        out.append("title")
    if (a.body or "") != (b.body or "") or ((a.data or {}).get("versions") or {}) != ((b.data or {}).get("versions") or {}):
        out.append("description")
    if (a.thumbnail_id, a.upcoming_thumbnail_mode, a.thumbnail_default_version) != \
            (b.thumbnail_id, b.upcoming_thumbnail_mode, b.thumbnail_default_version):
        out.append("thumbnail")
    if (a.replay_thumbnail_id, a.replay_thumbnail_intent) != (b.replay_thumbnail_id, b.replay_thumbnail_intent):
        out.append("replay thumbnail")
    if (a.media_id or None) != (b.media_id or None):
        out.append("video")
    out += airs_mod.changes(airs_mod.of(c, a, intro_default), airs_mod.of(c, b, intro_default))
    return out


RULE = ("Approving covers everything viewers see in this exact revision: the title, description, thumbnail, the video "
        "and what airs (intro, start and end, closing, blackouts). Any change makes a new revision that needs approval "
        "again; until then the approved one airs. The only exception is an emergency hide, which can only hide.")


def stage(scope: Scope, c: ContentItem, latest: Revision | None, approved: set[int]) -> str:
    """archived | on_air | aired | scheduled | needs_approval | ready (approved, no date yet)."""
    if c.archived_at is not None:
        return "archived"
    entries = scope.all(CalendarEntry, CalendarEntry.content_id == c.id, order_by=CalendarEntry.scheduled_at)
    for e in entries:
        bc = scope.one(Broadcast, Broadcast.entry_id == e.id)
        if bc is not None and bc.status in ON_AIR:
            return "on_air"
    if latest is not None and latest.id not in approved:
        return "needs_approval"
    if any(e.status in ("scheduled", "held") for e in entries):
        return "scheduled"
    if any(e.status not in ("cancelled", "scheduled", "held") for e in entries):
        return "aired"
    return "ready"


def review_changes(scope: Scope, c: ContentItem, on: Revision | None, latest: Revision | None,
                   intro_default: str, snapshot: dict | None) -> list[str]:
    from . import approved_program
    labels = changes(c, on, latest, intro_default)
    if on and latest and on.id != latest.id:
        labels.extend(approved_program.changes(approved_program.saved(scope, on), snapshot))
    return list(dict.fromkeys(labels))


def view(scope: Scope, c: ContentItem, intro_default: str = "own", *, settings=None) -> dict:
    """The service in one answer: stage, approval (with what changed), the revision that airs, emergency hides."""
    svc = ensure(scope, c)
    revs, approved = revisions(scope, c)
    latest = revs[-1] if revs else None
    on = airing(scope, c, revs, approved)
    entry = open_entry(scope, c)
    bc = scope.one(Broadcast, Broadcast.entry_id == entry.id) if entry is not None else None
    from . import approved_program
    snapshot = None
    if settings and latest and on and on.id != latest.id:
        snapshot = approved_program.saved(scope, latest) or approved_program.resolve(scope, settings, c, latest)
    diff = review_changes(scope, c, on, latest, intro_default, snapshot)
    hides = [airs_mod.hide_row(h) for h in airs_mod.hides(scope.db, scope.org_id, c.id)]
    return {
        "id": svc.id if svc else None, "content_id": c.id, "title": title_of(c, latest),
        "stage": stage(scope, c, latest, approved),
        "approval": {"rev": latest.rev if latest else None, "approved": bool(latest and latest.id in approved),
                     "airing_rev": on.rev if on else None, "changes": diff,
                     "legacy": airs_mod.is_legacy(latest), "rule": RULE},
        "entry": {"id": entry.id, "status": entry.status, "at": entry.scheduled_at.isoformat()} if entry else None,
        "broadcast": {"id": bc.id, "status": bc.status} if bc else None,
        "hides": hides,
    }
