"""Offloading aired recordings to the NAS. Core decides what may leave and when, and never trusts the add-on's word:
the add-on copies the file to the NAS and reads it back; core deletes its own copy only after it has hashed that copy
again and the hashes match. A person's Keep tag, any upcoming use of the file, and anything still on air stop it.
A file wanted again (scheduling it, a person asking) is brought back by the same add-on, checked, and put in place.

Nothing here runs without an add-on that takes the `offload` kind: with none connected no job is ever queued.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import threading
from datetime import timedelta
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from . import addons, storagekeep
from .config import Settings
from .models import Broadcast, CalendarEntry, ContentItem, Job, MediaItem, Revision, as_utc, now
from .scope import Scope
from .storage import media_path

log = logging.getLogger("urpost.offload")

TICK_S = 600
RETRY_AFTER = timedelta(days=1)
OPEN_ENTRY = ("scheduled", "publishing", "held")  # a held entry is waiting for a person and may still go out
OPEN_BROADCAST = ("scheduled", "priming", "primed", "starting", "live", "finalizing", "recovery_required")
MB = 2**20


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(MB), b""):
            h.update(block)
    return h.hexdigest()


def in_use_soon(scope: Scope, media_id: int) -> str | None:
    """Why this file may not leave now: something that is going to play it. None when nothing is waiting on it."""
    from .approved_program import asset_users
    if asset_users(scope, media_id):
        return "An approved service needs it on this server"
    via_rev = {r.content_id for r in scope.all(Revision, Revision.media_id == media_id)}
    items = [c for c in scope.all(ContentItem, ContentItem.archived_at.is_(None))
             if c.media_id == media_id or c.id in via_rev]
    # Tagged for a weekly service and not yet put on the calendar: the next open week will take it. Once it has been
    # (and not cancelled), the calendar entry decides below; a service that already aired keeps its tag but is done.
    if any(c.series_id and not any(e.status != "cancelled" for e in scope.all(CalendarEntry, CalendarEntry.content_id == c.id))
           for c in items):
        return "It is meant for a weekly service"
    content_ids = {c.id for c in items}
    revs = [r.id for r in scope.all(Revision, Revision.media_id == media_id)]
    for e in scope.all(CalendarEntry, CalendarEntry.status.in_(OPEN_ENTRY)):
        if e.content_id in content_ids or e.revision_id in revs:
            return "It is scheduled"
    if scope.all(Broadcast, Broadcast.media_id == media_id, Broadcast.status.in_(OPEN_BROADCAST)):
        return "A broadcast with it hasn't finished"
    return None


def family(scope: Scope, media_id: int) -> set[int]:
    """This recording and the recordings made from it or it was made from (a cinematic version, a copy with a part
    blacked out): a service that aired any of them has aired."""
    m = scope.get(MediaItem, media_id)
    root = m.parent_id if m is not None and m.parent_id and m.kind == "recording" else media_id
    ids = {root} | {c.id for c in scope.all(MediaItem, MediaItem.parent_id == root, MediaItem.kind == "recording")}
    # A service whose recording was replaced (a whole copy from the box's SD card swapped in for a feed with gaps):
    # the original and the replacement are versions of the same service too.
    items = scope.all(ContentItem, ContentItem.kind == "broadcast", ContentItem.media_id.in_(ids))
    ids |= {r.media_id for c in items for r in scope.all(Revision, Revision.content_id == c.id) if r.media_id}
    ids |= {c.media_id for c in scope.all(ContentItem, ContentItem.kind == "broadcast", ContentItem.id.in_(
        {r.content_id for r in scope.all(Revision, Revision.media_id == media_id)})) if c.media_id}
    return ids


def aired_at(scope: Scope, media_id: int):
    """When the most recent broadcast of this recording (or another version of it) finished, or None if none completed."""
    ends = [as_utc(b.ended_at) for b in scope.all(Broadcast, Broadcast.media_id.in_(family(scope, media_id)),
                                                  Broadcast.status == "completed") if b.ended_at]
    return max(ends) if ends else None


def blocker(scope: Scope, settings: Settings, m: MediaItem, *, check_age: bool = True) -> str | None:
    """Why this item may not be offloaded right now, or None."""
    if m.kind != "recording":
        return "Only recordings are moved"
    if m.keep:
        return "It is tagged Keep"
    if m.offloaded_at:
        return "It is already on the NAS"
    if not media_path(settings.media_dir, m).is_file():
        return "The file isn't here"
    if why := in_use_soon(scope, m.id):
        return why
    if check_age:
        ended = aired_at(scope, m.id)
        if ended is None:
            return "It hasn't aired"
        days = storagekeep.wait_days(scope.db, settings, scope.org_id)
        if now() - ended < timedelta(days=days):
            return f"It aired less than {days} day{'s' if days != 1 else ''} ago"
    return None


def due(scope: Scope, settings: Settings) -> list[MediaItem]:
    """Recordings that may move now, the ones that aired longest ago first."""
    ready = [m for m in scope.all(MediaItem, MediaItem.kind == "recording", MediaItem.removed_at.is_(None),
                                  MediaItem.offloaded_at.is_(None), MediaItem.keep.is_(False), order_by=MediaItem.id)
             if blocker(scope, settings, m) is None]
    return sorted(ready, key=lambda m: (aired_at(scope, m.id), m.id))


def queue_due(scope: Scope, settings: Settings) -> int:
    """Offers aired recordings to the NAS add-on, one at a time (a second waits until the first is done)."""
    if "offload" not in addons.registered_kinds(scope):
        return 0
    if scope.all(Job, Job.kind == "offload", Job.status.in_(("queued", "leased"))):
        return 0
    # A file whose last try failed waits a day: a checksum that doesn't match is not fixed by copying it again at once.
    recent = {j.subject.get("media_id") for j in scope.all(Job, Job.kind == "offload", Job.status == "failed")
              if now() - as_utc(j.updated_at) < RETRY_AFTER}
    for m in due(scope, settings):
        if m.id in recent:
            continue
        if addons.queue_if_taken(scope, "offload", {"media_id": m.id}, {"size": m.size, "sha256": m.sha256}):
            scope.audit("offload.queued", str(m.id), title=m.title)
            return 1
    return 0


def request_move(scope: Scope, settings: Settings, m: MediaItem) -> Job | None:
    """A person wants this recording on the NAS now, before the usual wait (or though it never aired). Everything else
    that keeps a file here still applies. Returns the job, or None when one is already open or no add-on takes it."""
    if why := blocker(scope, settings, m, check_age=False):
        raise HTTPException(409, why)
    return addons.queue_if_taken(scope, "offload", {"media_id": m.id}, {"size": m.size, "sha256": m.sha256, "manual": True})


def moving(scope: Scope, media_id: int) -> bool:
    return any(j.subject.get("media_id") == media_id
               for j in scope.all(Job, Job.kind == "offload", Job.status.in_(("queued", "leased"))))


def request_restore(scope: Scope, m: MediaItem) -> Job | None:
    """Asks the add-on to bring a file back. None when one is already coming or no add-on takes restores."""
    return addons.queue_if_taken(scope, "restore", {"media_id": m.id},
                                 {"where": m.offload_where, "size": m.size, "sha256": m.sha256})


def restoring(scope: Scope, media_id: int) -> bool:
    return any(j.subject.get("media_id") == media_id
               for j in scope.all(Job, Job.kind == "restore", Job.status.in_(("queued", "leased"))))


def need_here(scope: Scope, m: MediaItem | None) -> None:
    """Before something is scheduled with this file: if it is on the NAS, start bringing it back and refuse until it is."""
    if m is None or not m.offloaded_at:
        return
    started = request_restore(scope, m)
    scope.db.commit()  # the restore request must survive this call's refusal, which would otherwise roll it back
    if started or restoring(scope, m.id):
        raise HTTPException(409, f"“{m.title}” is on the NAS. It is being brought back; try again when it is.")
    raise HTTPException(409, f"“{m.title}” is on the NAS and no NAS add-on is connected to bring it back.")


def offloaded_to_nas(scope: Scope, settings: Settings, m: MediaItem, sha256: str, size: int, where: str) -> None:
    """The add-on says the file is on the NAS and read back as `sha256`. Core re-hashes its own copy; only a match, and
    only while nothing has started needing the file, lets it go."""
    path = media_path(settings.media_dir, m)
    if why := blocker(scope, settings, m, check_age=False):
        raise HTTPException(409, f"Kept here: {why}")
    if not path.is_file() or path.stat().st_size != size or size != m.size:
        raise HTTPException(409, "The NAS copy is not the same size as the file here; kept here")
    local = file_sha256(path)
    if m.sha256 and m.sha256 != local:
        raise HTTPException(409, "This server's copy no longer matches its recorded checksum; kept here and left for a person")
    if local != sha256:
        raise HTTPException(409, "The NAS copy's checksum does not match; kept here")
    if not m.sha256:
        m.sha256 = local
    path.unlink()
    m.offloaded_at, m.offload_where = now(), where[:500]
    scope.audit("offload.done", str(m.id), title=m.title, size=size)
    addons.emit(scope, "media.offloaded", media_id=m.id)


def restore_part(settings: Settings, m: MediaItem) -> Path:
    return settings.media_dir / ".restore" / str(m.org_id) / f"{m.id}.part"


def restore_piece(settings: Settings, m: MediaItem, offset: int, data: bytes) -> int:
    """Appends one piece of a file coming back. Like library uploads: only the place where it stopped is accepted."""
    part = restore_part(settings, m)
    have = part.stat().st_size if part.exists() else 0
    if offset == 0 and have:  # a fresh try from the start
        part.unlink()
        have = 0
    if offset != have:
        raise HTTPException(409, {"message": "The server has a different amount of this file", "received": have})
    if not data or have + len(data) > m.size:
        raise HTTPException(422, "Empty piece, or more data than the file's size")
    if offset == 0:
        free = shutil.disk_usage(settings.media_dir if settings.media_dir.exists() else settings.data_dir).free
        if free - m.size < settings.disk_reserve_mb * MB:
            raise HTTPException(507, "Not enough space on the server to bring this file back")
    part.parent.mkdir(parents=True, exist_ok=True)
    with part.open("ab") as f:
        f.write(data)
    return have + len(data)


def restore_finish(scope: Scope, settings: Settings, m: MediaItem) -> None:
    part = restore_part(settings, m)
    if not part.is_file() or part.stat().st_size != m.size:
        raise HTTPException(409, {"message": "The file isn't all here yet", "received": part.stat().st_size if part.is_file() else 0})
    if not m.sha256 or file_sha256(part) != m.sha256:
        part.unlink(missing_ok=True)
        raise HTTPException(409, "The file that came back doesn't match its checksum; it was thrown away")
    dest = media_path(settings.media_dir, m)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part.replace(dest)
    m.offloaded_at, m.offload_where = None, ""
    scope.audit("offload.restored", str(m.id), title=m.title)
    addons.emit(scope, "media.restored", media_id=m.id)


class OffloadRunner:
    """Every ten minutes offers one aired recording to the NAS add-on, if one is connected."""

    def __init__(self, settings: Settings, factory: sessionmaker[Session]) -> None:
        self.settings, self.factory = settings, factory
        self._stop = threading.Event()

    def tick(self) -> None:
        with self.factory() as db:
            org_ids = sorted(set(db.scalars(select(MediaItem.org_id))))
        for org_id in org_ids:
            with self.factory() as db:
                try:
                    queue_due(Scope(db, org_id), self.settings)
                    db.commit()
                except Exception:  # noqa: BLE001 - one organization's trouble never stops the others
                    db.rollback()
                    log.exception("offload tick failed for org %s", org_id)

    def run_forever(self) -> None:
        while not self._stop.wait(TICK_S):
            self.tick()

    def stop(self) -> None:
        self._stop.set()
