"""Church portability, isolated restore rehearsal and service readiness. No provider calls."""
from __future__ import annotations

import hashlib
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import backup, capacity, healthcheck, limits
from .broadcast.tools import find_tool
from .crypto import SecretBox
from .db import make_engine
from .models import (Approval, CalendarEntry, Channel, ContentItem, Delivery, MediaItem, Membership, Organization, Revision,
                     Series, Slot, WorkspaceNote, as_utc, now)
from .scope import Scope
from .storage import media_path



def isolated(db, org):
    ids = list(db.scalars(select(Organization.id).limit(2)))
    return ids == [org.id]


def _export(scope, model, fields):
    def fmt(x):
        return as_utc(x).isoformat() if isinstance(x, datetime) else x
    columns = [getattr(model, key) for key in fields]
    return [{name: fmt(v) for name, v in zip(fields, values)}
            for values in scope.columns(model, fields=tuple(columns), order_by=model.id)]


def portable(scope):
    """An allow-list of team work. Deliberately exclude logins, signed links, private notes and raw provider payloads."""
    org = scope.db.get(Organization, scope.org_id)
    return {"format": "urpost-editorial-1", "created_at": now().isoformat(),
            "organization": {"slug": org.slug, "name": org.name, "timezone": org.timezone, "church": org.church},
            "content": _export(scope, ContentItem, ["id", "kind", "title", "media_id", "series_id", "created_at", "archived_at"]),
            "revisions": _export(scope, Revision, ["id", "content_id", "rev", "title", "body", "media_id", "thumbnail_id", "created_at"]),
            "approvals": _export(scope, Approval, ["revision_id", "approved_at"]),
            "schedules": _export(scope, Series, ["id", "name", "weekday", "time", "destinations", "privacy", "kind",
                                                  "default_title", "default_description", "default_speaker", "active", "removed_at"]),
            "dates": _export(scope, Slot, ["id", "series_id", "scheduled_at", "status", "entry_id",
                                          "prefill_title", "prefill_description", "prefill_speaker"]),
            "channels": _export(scope, Channel, ["id", "provider", "name", "status"]),
            "entries": _export(scope, CalendarEntry, ["id", "content_id", "revision_id", "scheduled_at", "destinations",
                                                       "privacy", "status", "created_at"]),
            "deliveries": _export(scope, Delivery, ["entry_id", "revision_id", "channel_id", "status", "sent_at"]),
            "media_manifest": _export(scope, MediaItem, ["id", "parent_id", "title", "filename", "kind", "size", "sha256",
                                                        "created_at", "offloaded_at", "removed_at"])}


def status(auth, state):
    scope, settings = auth.scope, state.settings
    org = scope.db.get(Organization, scope.org_id)
    alone = isolated(scope.db, org)
    parts = limits.parts(settings, scope.db, state.box, org.id, getattr(state, "streambox", None))
    checks = {x["key"]: x["state"] for x in parts}
    operators = set(m.user_id for m in scope.all(Membership, Membership.active.is_(True),
                    Membership.role.in_(("owner", "admin", "producer"))))
    rehearsed = {n.user_id for n in scope.all(WorkspaceNote, WorkspaceNote.topic == "rehearsals") if n.value.get("receipts")}
    drill = scope.one(WorkspaceNote, WorkspaceNote.topic == "recovery_drill")
    live = scope.columns(Channel, Channel.provider.in_(["youtube","facebook"]), Channel.status == "connected", fields=(Channel.id,))
    workers = [{k: x[k] for k in ("key","label","state","last_at")} for x in parts if x.get("group") == "Add-ons"]
    result = drill.value if drill else {}
    actions = [
        ("Dedicated installation", alone, "health", "One organization in this database"),
        ("Church details", bool(org.church), "church", org.timezone),
        ("Backup operator", len(operators) > 1, "people", f"{len(operators)} active operators"),
        ("Practice with the team", len(operators & rehearsed) >= 2, "practice",
         f"{len(operators & rehearsed)} operators have a private receipt"),
        ("Connected live destination", bool(live), "channels", f"{len(live)} verified YouTube or Facebook logins"),
        ("Outside check", checks.get("heartbeat") == "ok", "alerts", "Check that the outside monitor is reporting"),
        ("Alerts", checks.get("alerts") == "ok", "alerts", "Confirm delivery to an operator"),
        ("Scheduled backup", checks.get("backup") == "ok", "health", "Check the last successful automatic copy"),
        ("Restore rehearsal", bool(result.get("database") and result.get("media")), "pilot", "Verify a disposable copy and play a file"),
    ]
    return {"plan": capacity.plan(scope, settings), "usage": capacity.usage(scope), "isolated": alone,
            "environment": settings.environment, "workers": workers, "drill": result, "clock": settings.publisher,
            "checks": [{"label": label, "ok": ok, "route": route, "detail": detail} for label, ok, route, detail in actions]}


def _copy_media(scope, settings, temp):
    ffmpeg = find_tool("ffmpeg", settings.ffmpeg)
    rows = scope.all(MediaItem, MediaItem.kind == "recording", MediaItem.removed_at.is_(None), MediaItem.offloaded_at.is_(None),
                     MediaItem.size > 0, order_by=MediaItem.size)
    if not rows:
        return {"media": False, "reason": "No local recording available. Add a short recording to rehearse playback."}
    if not ffmpeg:
        return {"media": False, "reason": "FFmpeg is required to verify playback."}
    for m in rows:
        source = media_path(settings.media_dir, m)
        if not source.is_file() or not m.sha256 or m.size > 512*capacity.MB:
            continue
        if shutil.disk_usage(temp).free - m.size < settings.disk_reserve_mb * capacity.MB:
            return {"media": False, "reason": "The disk reserve for broadcasts must stay free."}
        target = media_path(temp / "media", m)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        with target.open("rb") as f:
            actual = hashlib.file_digest(f, "sha256").hexdigest()
        if actual != m.sha256:
            return {"media": False, "reason": "The sample failed its checksum. Check the source file."}
        result = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-xerror", "-threads", "1",
                                 "-protocol_whitelist", "file", "-i", str(target), "-t", "2", "-f", "null", "-"],
                                timeout=20, capture_output=True)
        if result.returncode == 0:
            return {"media": True, "bytes": m.size, "title": m.title, "sha256": actual}
        return {"media": False, "reason": "The copied recording could not be decoded."}
    return {"media": False, "reason": "Choose a short local recording under 512 MB with a checksum for this rehearsal."}


def rehearse(auth, state):
    """Make a fresh copy without touching the normal backup rotation, active sessions or the publisher."""
    settings, db = state.settings, auth.scope.db
    org = db.get(Organization, auth.org_id)
    if not isolated(db, org) or not settings.db_path.is_file():
        raise HTTPException(409, "Recovery checks need a dedicated, disk-backed installation.")
    if healthcheck.busy(db, now(), 30):
        raise HTTPException(409, "Wait until the current recording or broadcast window ends.")
    if shutil.disk_usage(settings.data_dir).free < settings.disk_reserve_mb * capacity.MB + 4*settings.db_path.stat().st_size:
        raise HTTPException(409, "Free some space before restoring a temporary copy.")
    if not state.restore_lock.acquire(blocking=False):
        raise HTTPException(409, "Another restore rehearsal is in progress.")
    try:
        org_id, slug = org.id, org.slug
        challenge = {"nonce": secrets.token_hex(16)}
        sealed = state.box.seal(challenge)
        db.commit()
        with tempfile.TemporaryDirectory(dir=settings.data_dir, prefix=".drill-") as tmp:
            target = Path(tmp) / "restored"
            archive = backup.create_backup(settings, scratch=Path(tmp)/"snapshots")
            backup.restore(archive, target)
            cfg = settings.model_copy(update={"data_dir": target, "publisher": False})
            if not cfg.secret_key and not cfg.key_file.exists():
                raise HTTPException(409, "The backup is missing the file key.")
            recovered = SecretBox(cfg.key_file, cfg.secret_key)
            if recovered.open(sealed) != challenge:
                raise HTTPException(409, "The restore could not read sealed data. Check the recovery key.")
            engine = make_engine(cfg)
            try:
                if healthcheck.schema_problems(engine):
                    raise HTTPException(409, "The restored schema needs attention.")
                with Session(engine) as restored:
                    conn = restored.connection()
                    if conn.exec_driver_sql("PRAGMA integrity_check").scalar() != "ok" or conn.exec_driver_sql("PRAGMA foreign_key_check").first():
                        raise HTTPException(409, "The restored database failed an integrity check.")
                    copy = restored.get(Organization, org_id)
                    if not copy or copy.slug != slug or not isolated(restored, copy):
                        raise HTTPException(409, "The restored organization did not match this installation.")
                    sc = Scope(restored, org_id)
                    media = _copy_media(sc, settings, target)
                    return {"at": now().isoformat(), "database": True, "key": True, "entries": len(sc.columns(
                        CalendarEntry, fields=(CalendarEntry.id,))), **media}
            finally:
                engine.dispose()
    except (sqlite3.Error, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(409, "The temporary copy could not be verified. Check storage and the recovery configuration.") from exc
    finally:
        state.restore_lock.release()
