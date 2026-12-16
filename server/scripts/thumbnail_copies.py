"""One-time production library repair. Run with the instructions in task 019."""
import argparse
import hashlib
import json
import os
from collections import Counter
from io import BytesIO

from fastapi import HTTPException
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from urpostcore.config import Settings
from urpostcore.db import make_engine
from urpostcore.healthcheck import quiet_reason
from urpostcore.models import MediaItem, Organization, now
from urpostcore.scope import Scope
from urpostcore.storage import media_path
from urpostcore.thumbnail_fit import LIMIT, MAX_INPUT, convert
from urpostcore.uploads import check_size


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked_read(settings, item):
    path = media_path(settings.media_dir, item)
    if item.offloaded_at or path.is_symlink() or not path.is_file():
        raise ValueError("unavailable")
    if not 0 < item.size <= MAX_INPUT or path.stat().st_size != item.size:
        raise ValueError("size")
    data = path.read_bytes()
    if digest(data) != item.sha256:
        raise ValueError("checksum")
    return data


def verify(data, mime):
    if len(data) >= LIMIT:
        raise ValueError("size")
    with Image.open(BytesIO(data), formats=["JPEG", "PNG"]) as im:
        if im.get_format_mimetype() != mime:
            raise ValueError("type")
        im.load()


def quiet(db):
    if quiet_reason(db, now(), 120):
        raise SystemExit("Busy service window. Stop and resume later.")


def run(engine, settings, apply=False):
    counts = Counter(eligible=0, ready=0, created=0, existing=0, skipped=0, copy_bytes=0)
    with Session(engine) as db:
        orgs = list(db.scalars(select(Organization.id)))
        if len(orgs) != 1:
            raise SystemExit("Expected a single church installation.")
        org = orgs[0]
        quiet(db)
        ids = Scope(db, org).columns(MediaItem, MediaItem.removed_at.is_(None),
                                    MediaItem.size >= LIMIT,
                                    (MediaItem.kind == "image") | MediaItem.content_type.like("image/%"),
                                    fields=(MediaItem.id,), order_by=MediaItem.id)
    for (mid,) in ids:
        counts["eligible"] += 1
        with Session(engine) as db:
            scope = Scope(db, org)
            quiet(db)
            src = scope.get(MediaItem, mid)
            if not src or src.removed_at or src.size < LIMIT:
                counts["skipped"] += 1
                continue
            before = src.sha256
            try:
                original = checked_read(settings, src)
                data, mime = convert(original, src.content_type)
                verify(data, mime)
                del original
            except (OSError, ValueError, HTTPException, Image.DecompressionBombError):
                counts["skipped"] += 1
                continue
            sha = digest(data)
            db.rollback()
            if apply:
                scope.lock_media(mid)
                quiet(db)
            src = scope.get(MediaItem, mid)
            if not src or src.removed_at or src.offloaded_at or src.sha256 != before:
                raise SystemExit("Source changed. Repeat the dry run.")
            existing = scope.one(MediaItem, MediaItem.parent_id == mid, MediaItem.sha256 == sha,
                                 MediaItem.removed_at.is_(None), MediaItem.kind == "image")
            if existing:
                verify(checked_read(settings, existing), existing.content_type)
                counts["existing"] += 1
                continue
            counts["ready"] += 1
            counts["copy_bytes"] += len(data)
            if not apply:
                continue
            check_size(scope, settings, len(data))
            ext = "jpg" if mime == "image/jpeg" else "png"
            item = scope.add(MediaItem(kind="image", title=("Thumbnail · " + src.title)[:300],
                                       filename=f"thumbnail-{mid}.{ext}", content_type=mime,
                                       size=len(data), sha256=sha, parent_id=mid,
                                       generated=src.generated, alt=src.alt))
            path = media_path(settings.media_dir, item)
            with path.open("xb") as target:
                try:
                    target.write(data)
                    target.flush()
                    os.fsync(target.fileno())
                    verify(checked_read(settings, item), mime)
                    scope.audit("media.thumbnail_copy", str(item.id), source=mid, size=len(data))
                except Exception:
                    path.unlink(missing_ok=True)
                    raise
            db.commit()
            counts["created"] += 1
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    if settings.environment != "production" or not settings.db_path.is_file():
        raise SystemExit("Expected an existing production database.")
    os.nice(10)
    print(json.dumps(run(make_engine(settings), settings, args.apply), sort_keys=True))
