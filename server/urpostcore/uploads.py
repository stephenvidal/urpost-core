"""Library files arrive in pieces. A big recording goes up as a row in `uploads` plus a part file that grows one
piece at a time; the client asks where the server stopped instead of guessing, and the finished file is moved
into the library in one step. The same pieces work for anything else that sends big files to core."""

from __future__ import annotations

import hashlib
import os
import shutil
from datetime import timedelta
from pathlib import Path

from fastapi import HTTPException

from .config import Settings
from .models import MediaItem, Organization, Upload, as_utc, now
from .scope import Scope
from .storage import media_path

MB = 2**20
CHUNK = 8 * MB  # well under Cloudflare's 100 MB request cap, small enough that a retry costs little
MAX_LIMIT_MB = 100 * 1024
STALE = timedelta(hours=24)


def limit_mb(scope: Scope, settings: Settings) -> int:
    org = scope.db.get(Organization, scope.org_id)
    return (org.upload_limit_mb if org and org.upload_limit_mb else None) or settings.upload_limit_mb


def free_bytes(settings: Settings) -> int:
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(settings.media_dir).free


def size_words(n: float) -> str:
    return f"{n / 2**30:.1f} GB".replace(".0 GB", " GB") if n >= 2**30 else f"{round(n / MB)} MB"


def check_size(scope: Scope, settings: Settings, size: int) -> None:
    """Refuses, in words a person can act on, a file over the organization's limit or one the disk can't hold."""
    limit = limit_mb(scope, settings)
    if size > limit * MB:
        raise HTTPException(413, f"This file is {size_words(size)}; the largest file allowed is {size_words(limit * MB)}. "
                                 "An owner or admin can raise the limit in Library.")
    from .capacity import check_space
    check_space(scope, settings, size)
    free = free_bytes(settings)
    if free - size < settings.disk_reserve_mb * MB:
        raise HTTPException(507, f"Not enough space on the server for this file: {size_words(free)} free, and "
                                 f"{size_words(settings.disk_reserve_mb * MB)} is kept free for broadcasts.")


def part_path(settings: Settings, u: Upload) -> Path:
    return settings.media_dir / ".uploads" / str(u.org_id) / f"{u.id}.part"


def sweep(scope: Scope, settings: Settings) -> None:
    """Uploads nobody has added to for a day are given up: their part files are deleted."""
    for u in scope.all(Upload):
        if as_utc(u.updated_at) < now() - STALE:
            part_path(settings, u).unlink(missing_ok=True)
            scope.db.delete(u)


def start(scope: Scope, settings: Settings, *, filename: str, size: int, title: str, kind: str, content_type: str,
          parent_id: int | None = None, token_id: int | None = None, created_by: int | None = None) -> Upload:
    sweep(scope, settings)
    scope.db.commit()  # what was given up stays given up (and its disk freed) even if this file is refused
    check_size(scope, settings, size)
    u = scope.add(Upload(kind=kind, title=title or filename or "Untitled", filename=filename or "file",
                         content_type=content_type or "application/octet-stream", size=size, created_by=created_by or scope.actor_id,
                         parent_id=parent_id, token_id=token_id))
    path = part_path(settings, u)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return u


def append(scope: Scope, settings: Settings, u: Upload, offset: int, data: bytes) -> Upload:
    """Writes one piece where it belongs. A piece for any other place than where the server stopped is refused
    with that place (409), so a client that lost an answer resumes exactly, never twice and never with a gap."""
    if offset != u.received:
        raise HTTPException(409, {"message": "The server has a different amount of this file", "received": u.received})
    if not data:
        raise HTTPException(422, "Empty piece")
    if offset + len(data) > u.size:
        raise HTTPException(422, "More data than the file's size")
    path = part_path(settings, u)
    if not path.exists():
        raise HTTPException(410, "This upload was given up; start it again")
    with path.open("r+b") as f:
        f.seek(offset)
        f.write(data)
    # Only the request that found the upload at this offset moves it on; a twin of the same piece wrote the same
    # bytes to the same place and changes nothing.
    moved = scope.db.query(Upload).filter(Upload.id == u.id, Upload.org_id == scope.org_id, Upload.received == offset).update(
        {Upload.received: offset + len(data), Upload.updated_at: now()}, synchronize_session=False)
    # Committed here, before the answer: a request's own commit runs after the answer has gone out, so a client that
    # heard "all here" could ask to finish before the last piece counted (Dec 10, 2026: an hour's render lost to 409).
    scope.db.commit()
    scope.db.refresh(u)
    if not moved and u.received != offset + len(data):
        raise HTTPException(409, {"message": "The server has a different amount of this file", "received": u.received})
    return u


def finish(scope: Scope, settings: Settings, u: Upload) -> MediaItem:
    if u.received != u.size:
        raise HTTPException(409, {"message": "The file isn't all here yet", "received": u.received})
    path = part_path(settings, u)
    from .thumbnail_fit import prepare
    h = hashlib.sha256()
    with path.open("rb") as source:
        data, filename, mime = prepare(source, u.size, u.kind, u.filename, u.content_type)
        if data is not None:
            if len(data) > u.size:
                from .capacity import check_space
                check_space(scope, settings, len(data) - u.size)
            h.update(data)
        else:
            for block in iter(lambda: source.read(MB), b""):
                h.update(block)
    m = scope.add(MediaItem(kind=u.kind, title=u.title, filename=filename, content_type=mime,
                            size=len(data) if data is not None else u.size, sha256=h.hexdigest(),
                            created_by=u.created_by, parent_id=u.parent_id))
    dest = media_path(settings.media_dir, m)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if data is not None:
        dest.write_bytes(data)
    else:
        os.replace(path, dest)
    scope.db.delete(u)
    try:
        scope.db.commit()
    except Exception:
        if data is None:
            os.replace(dest, path)
        else:
            dest.unlink(missing_ok=True)
        raise
    if data is not None:
        path.unlink(missing_ok=True)
    return m


def cancel(scope: Scope, settings: Settings, u: Upload) -> None:
    part_path(settings, u).unlink(missing_ok=True)
    scope.db.delete(u)
