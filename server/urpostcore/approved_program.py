"""Bind the effective running order to the approval. No private file paths or encoded cache files in the snapshot.

Drafts follow the current settings. Every subsequent read of an approved revision uses the values captured here.
An emergency hide is always applied separately and is never allowed to inherit an unmuted card.
"""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import airs, blackout, program
from .broadcast.tools import find_tool, probe_duration
from .config import Settings
from .models import Approval, CalendarEntry, ContentItem, MediaItem, Revision
from .scope import Scope
from .storage import media_path


def saved(scope: Scope, rev: Revision | None) -> dict | None:
    if not rev:
        return None
    a = scope.one(Approval, Approval.revision_id == rev.id)
    return a.air_snapshot if a else None


def resolve(scope: Scope, settings: Settings, c: ContentItem, rev: Revision, *, duration: float | None = None) -> dict:
    """Resolve only what this revision uses. A change to an unrelated preset cannot invalidate a review."""
    ps = program.get_settings(scope.db, scope.org_id)
    v = airs.of(c, rev, ps["intro_default"])
    choice = program.choice(ps, v)
    bs = blackout.get_settings(scope.db, scope.org_id)
    mid = rev.media_id or c.media_id
    media = scope.get(MediaItem, mid) if mid else None
    assets = {}
    for role in ("intro", "closing"):
        piece = ps[role]
        if (role == "intro" and choice["intro"] != "slot") or (role == "closing" and not choice["closing"]):
            continue
        if piece["media_id"]:
            assets[role] = piece
    # A deleted named preset must never silently pick up another preset's unmuted sound.
    cards = {}
    for row in v["blackouts"]:
        pid = row["preset"]
        cards[pid or ""] = next((p for p in bs["presets"] if p["id"] == (pid or bs["default"])), blackout.DEFAULT_PRESET)
    dependencies = {p["media_id"] for p in [*assets.values(), *cards.values()] if p["media_id"]}
    hashes = {str(m.id): m.sha256 for m in scope.all(MediaItem, MediaItem.id.in_(dependencies))} if dependencies else {}
    start = 0.0
    want = choice["start_s"]
    if "intro" in assets and want is None:
        want = program.suggest(scope.db, settings, c, rev.data, media_id=mid)["at"]
    if want and media and not media.offloaded_at:
        path = media_path(settings.media_dir, media)
        if duration is None:
            duration = probe_duration(find_tool("ffprobe", settings.ffprobe), path)
        stop = min(duration, choice["end_s"] or duration) if duration else 0
        if stop > 0:
            start = program.keyframe_before(settings, path, min(want, max(0.0, stop - 1)))
    return {"version": 1, "media_id": mid, "sha256": media.sha256 if media else None,
            "choice": choice, "assets": assets, "hashes": hashes, "presets": cards, "blackouts": v["blackouts"],
            "wanted": want, "start": start, "intro_default": ps["intro_default"] if v["intro"] is None else v["intro"]}


def changes(old: dict | None, new: dict | None) -> list[str]:
    """Settings changes a reviewer could otherwise miss on a words-only edit."""
    if not old or not new:
        return []
    result = []
    for role in ("intro", "closing"):
        if old["assets"].get(role) != new["assets"].get(role) or old["choice"][role] != new["choice"][role]:
            result.append(role)
    if old["start"] != new["start"]:
        result.append("where it starts")
    if old["presets"] != new["presets"]:
        result.append("blackouts")
    return result


def needs_timing_check(scope: Scope, c: ContentItem, rev: Revision) -> bool:
    """Time ranges copied to a different recording can hide the wrong moment even when durations match."""
    from .services import airing
    v = airs.of(c, rev)
    if not (v["start_s"] or v["end_s"] or v["blackouts"] or airs.hides(scope.db, scope.org_id, c.id)):
        return False
    previous = airing(scope, c)
    return (rev.media_id or c.media_id) != ((previous.media_id if previous else None) or c.media_id)


def review_key(scope: Scope, c: ContentItem, rev: Revision, snapshot: dict, placement: dict | None) -> str:
    """Re-check the effective program, hides, and calendar that a reviewer saw, under the content write lock."""
    hides = [airs.hide_row(h) for h in airs.hides(scope.db, scope.org_id, c.id)]
    state = [scope.org_id, c.id, rev.id, snapshot, hides, c.series_id, c.slot_id, placement]
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def asset_users(scope: Scope, media_id: int) -> list[ContentItem]:
    """Keep the selected intro, ending and cards available until the service finishes or is archived."""
    matches = {a.revision_id for a in scope.all(Approval,
               func.json_type(Approval.air_snapshot, f'$.hashes."{int(media_id)}"').is_not(None))}
    if not matches:
        return []
    result = []
    for rev in scope.all(Revision, Revision.id.in_(matches)):
        c = scope.get(ContentItem, rev.content_id)
        if not c or c.archived_at:
            continue
        entries = scope.all(CalendarEntry, CalendarEntry.content_id == c.id, CalendarEntry.status != "cancelled")
        if any(e.revision_id == rev.id and e.status in ("scheduled", "held", "publishing") for e in entries):
            result.append(c)
        elif not entries:
            latest = scope.db.scalars(scope.select(Revision).where(Revision.content_id == c.id,
                Revision.id.in_(scope.select(Approval).with_only_columns(Approval.revision_id))).order_by(Revision.rev.desc()).limit(1)).first()
            if latest and latest.id == rev.id:
                result.append(c)
    return result


def backfill(db: Session, settings: Settings) -> int:
    """For older approvals we only know the settings installed at upgrade. Preserve them once, before workers run."""
    rows = db.execute(select(Approval, Revision, ContentItem)
                      .join(Revision, Approval.revision_id == Revision.id)
                      .join(ContentItem, Revision.content_id == ContentItem.id)
                      .where(Approval.air_snapshot.is_(None), Approval.org_id == Revision.org_id,
                             Revision.org_id == ContentItem.org_id, ContentItem.kind == "broadcast",
                             ContentItem.media_id.is_not(None)))
    count = 0
    for approval, rev, c in rows:
        approval.air_snapshot = resolve(Scope(db, c.org_id), settings, c, rev)
        count += 1
    if count:
        db.commit()
    return count
