"""Streambox: what the church box pushes to, where each recording will go, and the missed-week actions."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import streambox as sb
from ..deps import Auth, current, get_db, require
from ..models import ContentItem, MediaItem, Revision, ServerState, Series, Slot, StreamboxFeed, StreamboxKey, as_utc, now
from ..series import org_tz, slot_words

router = APIRouter(prefix="/api/streambox", tags=["streambox"])

RECENT = 12


def _mtx_ok(request: Request, token: str | None) -> bool:
    """MediaMTX calls core straight over the compose network. With URPOST_STREAMBOX_TOKEN set (optional hardening) it
    must present it; without one, anything that came through a proxy (the tunnel or `front` adds these headers) is
    refused. Either way a push still needs a live key's secret, so nothing has to be put in a file to use this."""
    import hmac

    want = request.app.state.settings.streambox_token
    if want:
        return bool(token and hmac.compare_digest(want, token))
    return not any(h in request.headers for h in ("x-forwarded-for", "cf-connecting-ip", "x-real-ip", "forwarded"))


@router.post("/mtx/auth", include_in_schema=False)
def mtx_auth(body: dict, request: Request, t: str | None = None, db: Session = Depends(get_db)):
    """MediaMTX asks this before it lets a push start. Reads and playback are never allowed; only a live key may publish."""
    if not request.app.state.streambox.enabled or not _mtx_ok(request, t):
        raise HTTPException(401, "No")
    if body.get("action") != "publish" or sb.check_push(db, body.get("path") or "") is None:
        raise HTTPException(401, "No")
    return {}


def _host_row(db: Session, org_id: int) -> ServerState | None:
    return db.get(ServerState, f"streambox_host:{org_id}")


def address(request: Request, db: Session, org_id: int) -> str | None:
    """The RTMP address the box is given. A name saved in the app wins over URPOST_STREAMBOX_HOST."""
    settings = request.app.state.settings
    row = _host_row(db, org_id)
    host = (row.value or {}).get("host") if row else None
    host = host or settings.streambox_host or (urlparse(settings.public_url).hostname if settings.public_url else None)
    return f"rtmp://{host}:1935/in" if host else None


def _slot_info(auth: Auth, x: Slot | None, tz) -> dict | None:  # noqa: ANN001
    if x is None:
        return None
    s = auth.scope.get(Series, x.series_id)
    return {"id": x.id, "series_id": x.series_id, "series": s.name if s else "", "status": x.status,
            "scheduled_at": as_utc(x.scheduled_at).isoformat()}


def _waiting(auth: Auth, f: StreamboxFeed, p: dict) -> bool:
    """A filed recording still needs a date: no rule or choice placed it, and its recording and post still exist."""
    if f.status != "done" or p["where"] != "ask" or not f.media_id or auth.scope.get(MediaItem, f.media_id) is None:
        return False
    c = auth.scope.get(ContentItem, f.content_id) if f.content_id else None
    return c is None or c.archived_at is None


def _feed_row(auth: Auth, f: StreamboxFeed, tz, grace_s: int = 60) -> dict:  # noqa: ANN001
    p = sb.planned(auth.scope, f)
    drops, missing_s = sb.missing(f, grace_s)
    s = auth.scope.get(Series, f.series_id) if f.series_id else None
    return {
        "id": f.id, "status": f.status, "started_at": as_utc(f.started_at).isoformat(),
        "ended_at": as_utc(f.ended_at).isoformat() if f.ended_at else None, "bytes": f.bytes,
        "series": s.name if s else None, "matched": _slot_info(auth, auth.scope.get(Slot, f.matched_slot_id) if f.matched_slot_id else None, tz),
        "goes_to": {"where": p["where"], "why": p["why"], "slot": _slot_info(auth, p.get("slot"), tz)},
        "waiting": _waiting(auth, f, p), "chosen": bool(f.override_library or f.override_slot_id), "media_id": f.media_id, "content_id": f.content_id,
        "note": f.note, "duration_s": (f.detail or {}).get("duration_s"),
        # the push broke and the box connected again: each break is missing from the recording (Dec 7, 2026)
        "drops": drops, "missing_s": missing_s,
        "gaps": (f.detail or {}).get("gaps", []),
        "r2": "copying" if (f.detail or {}).get("r2_working") else "copied" if (f.detail or {}).get("r2") else ("failed" if (f.detail or {}).get("r2_error") else None),
        "r2_error": (f.detail or {}).get("r2_error"),
    }


def _key_row(k: StreamboxKey) -> dict:
    return {"id": k.id, "label": k.label, "slot_id": k.slot_id, "created_at": as_utc(k.created_at).isoformat(),
            "last_used_at": as_utc(k.last_used_at).isoformat() if k.last_used_at else None}


def _missed(auth: Auth, tz) -> list[dict]:  # noqa: ANN001
    """Occurrences nobody recorded, whose week stays empty, while there is still something to do about it."""
    out = []
    at = now()
    for x in auth.scope.all(Slot, Slot.feed_alerted.is_(True), order_by=Slot.scheduled_at):
        s = auth.scope.get(Series, x.series_id)
        if s is None or s.removed_at or s.recording_cadence == "off":
            continue
        if any(f.matched_slot_id == x.id for f in auth.scope.all(StreamboxFeed)):
            continue
        t = sb._by_cadence(auth.scope, s, x).get("slot")
        if t is None or t.status != "open" or as_utc(t.scheduled_at) <= at:
            continue
        out.append({"slot": _slot_info(auth, x, tz), "empty": _slot_info(auth, t, tz)})
    return out


@router.get("")
def status(request: Request, auth: Auth = Depends(current)):
    settings = request.app.state.settings
    tz = org_tz(auth.scope.db, auth.org_id)
    feeds = sorted(auth.scope.all(StreamboxFeed), key=lambda f: f.id, reverse=True)
    nxt = sb.next_destination(auth.scope, datetime.now(timezone.utc), settings.streambox_match_h)
    return {
        "enabled": request.app.state.streambox.enabled,
        "address": address(request, auth.scope.db, auth.org_id),
        "host": (_host_row(auth.scope.db, auth.org_id).value or {}).get("host") if _host_row(auth.scope.db, auth.org_id) else None,
        "host_from_env": bool(settings.streambox_host),
        "keys": [_key_row(k) for k in auth.scope.all(StreamboxKey, StreamboxKey.revoked_at.is_(None), order_by=StreamboxKey.id)],
        "feeds": [_feed_row(auth, f, tz, settings.streambox_grace_s) for f in feeds[:RECENT]],
        "receiving": [f.id for f in feeds if f.status == "receiving"],
        "next": None if nxt is None else {
            "series": nxt["series"].name, "recorded": _slot_info(auth, nxt["recorded"], tz),
            "where": nxt["where"], "why": nxt["why"], "slot": _slot_info(auth, nxt.get("slot"), tz)},
        "missed": _missed(auth, tz),
        "schedules": [{"id": s.id, "name": s.name, "kind": s.kind, "recording_cadence": s.recording_cadence or "off"}
                      for s in auth.scope.all(Series, Series.removed_at.is_(None), order_by=Series.id)],
        "can_manage": auth.role in {"owner", "admin"},
    }


class KeyIn(BaseModel):
    label: str = ""
    slot_id: int | None = None  # a key for one occurrence; none: the standing weekly key


@router.post("/keys", status_code=201)
def new_key(body: KeyIn, request: Request, auth: Auth = Depends(require("streambox.manage"))):
    if body.slot_id is not None and auth.scope.get(Slot, body.slot_id) is None:
        raise HTTPException(422, "No such date")
    k, secret = sb.make_key(auth.scope, body.label or ("Standing key" if body.slot_id is None else "One date"), body.slot_id)
    auth.scope.audit("streambox.key", str(k.id), slot_id=body.slot_id)
    addr = address(request, auth.scope.db, auth.org_id)
    return {**_key_row(k), "secret": secret, "stream_key": sb.stream_key_text(k.id, secret), "address": addr,
            "url": f"{addr}/{sb.stream_key_text(k.id, secret)}" if addr else None}  # shown this once


@router.delete("/keys/{key_id}")
def revoke_key(key_id: int, auth: Auth = Depends(require("streambox.manage"))):
    k = auth.scope.get(StreamboxKey, key_id)
    if k is None or k.revoked_at is not None:
        raise HTTPException(404, "Not found")
    if any(f.key_id == k.id and f.status in ("receiving", "finishing") for f in auth.scope.all(StreamboxFeed)):
        raise HTTPException(409, "A recording is coming in on this key right now")
    k.revoked_at = now()
    auth.scope.audit("streambox.key.revoke", str(k.id))
    return {"ok": True}


class TargetIn(BaseModel):
    slot_id: int | None = None  # air in this date
    library: bool = False  # keep it in the library
    # both empty: back to the schedule's cadence


@router.put("/feeds/{feed_id}/target")
def retarget(feed_id: int, body: TargetIn, auth: Auth = Depends(require("schedule.edit"))):
    f = auth.scope.get(StreamboxFeed, feed_id)
    if f is None:
        raise HTTPException(404, "Not found")
    if f.status == "failed":
        raise HTTPException(409, "That recording was not filed")
    if body.slot_id is not None:
        x = auth.scope.get(Slot, body.slot_id)
        if x is None or x.status not in ("open", "filled") or as_utc(x.scheduled_at) <= now():
            raise HTTPException(422, "Choose a coming date that is still waiting for a recording")
    f.override_slot_id, f.override_library = (body.slot_id if not body.library else None), body.library
    f.asked = False
    auth.scope.audit("streambox.target", str(f.id), slot_id=body.slot_id, library=body.library)
    if f.status == "done":
        sb.place(auth.scope, f, org_tz(auth.scope.db, auth.org_id))
    return _feed_row(auth, f, org_tz(auth.scope.db, auth.org_id))


@router.delete("/feeds/{feed_id}")
def remove_feed(feed_id: int, auth: Auth = Depends(require("schedule.edit"))):
    """Takes a recording that was never filed (failed) off the list. Filed recordings stay: they are in the library."""
    f = auth.scope.get(StreamboxFeed, feed_id)
    if f is None:
        raise HTTPException(404, "Not found")
    if f.status != "failed":
        raise HTTPException(409, "Only a recording that failed can be removed from this list")
    auth.scope.db.delete(f)
    auth.scope.audit("streambox.feed_remove", str(feed_id))
    return {"ok": True}


class EarlierIn(BaseModel):
    content_id: int


@router.post("/slots/{slot_id}/earlier", status_code=201)
def use_earlier(slot_id: int, body: EarlierIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """A missed week: air an earlier recording instead. It becomes a new draft (same video) that an admin approves."""
    auth.scope.lock_slot(slot_id)
    x = auth.scope.get(Slot, slot_id)
    s = auth.scope.get(Series, x.series_id) if x else None
    if x is None or s is None or s.removed_at or not s.active or x.status != "open" or as_utc(x.scheduled_at) <= now():
        raise HTTPException(409, "Only a coming date that is still waiting for a recording can take one")
    old = auth.scope.get(ContentItem, body.content_id)
    if old is None or old.kind != "broadcast" or old.media_id is None or old.archived_at:
        raise HTTPException(422, "Choose an earlier live recording")
    tz = org_tz(auth.scope.db, auth.org_id)
    if auth.scope.one(ContentItem, ContentItem.slot_id == x.id, ContentItem.archived_at.is_(None)):
        raise HTTPException(409, "A recording is already chosen for this date")
    _, description = slot_words(s, x, tz)
    c = auth.scope.add(ContentItem(kind="broadcast", title=x.prefill_title or old.title, media_id=old.media_id,
                                   series_id=s.id, slot_id=x.id, not_before=as_utc(x.scheduled_at) - timedelta(minutes=1),
                                   created_by=auth.user.id))
    auth.scope.add(Revision(content_id=c.id, rev=1, body=description or "",
                            data={"speaker": s.default_speaker} if s.default_speaker else {}, author_id=auth.user.id))
    auth.scope.audit("streambox.earlier", str(c.id), slot_id=x.id, from_content=old.id)
    return {"content_id": c.id}


class HostIn(BaseModel):
    host: str = ""  # a DNS name that points straight at the VPS (not the tunnel's name); empty goes back to the env value


@router.put("/host")
def set_host(body: HostIn, request: Request, auth: Auth = Depends(require("streambox.manage"))):
    host = body.host.strip().lower()
    if host and not re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?", host):
        raise HTTPException(422, "Enter just the name, like ingest.example.org")
    db = auth.scope.db
    row = _host_row(db, auth.org_id)
    if host:
        if row is None:
            db.add(ServerState(key=f"streambox_host:{auth.org_id}", value={"host": host}))
        else:
            row.value = {"host": host}
    elif row is not None:
        db.delete(row)
    auth.scope.audit("streambox.host", "", host=host or None)
    db.flush()
    return {"address": address(request, db, auth.org_id), "host": host or None}


# ---- the R2 copy -----------------------------------------------------------------------------------------

def _r2_view(request: Request, db: Session, org_id: int) -> dict:
    from .. import r2

    v = r2.load(request.app.state.settings, db, request.app.state.box, org_id)
    return {"account_id": v["account_id"], "bucket": v["bucket"], "prefix": v["prefix"],
            "key_id_tail": v["key_id"][-4:] if v["key_id"] else "", "secret_set": bool(v["secret"]),
            "configured": bool(v["account_id"] and v["bucket"] and v["key_id"] and v["secret"])}


@router.get("/r2")
def r2_status(request: Request, auth: Auth = Depends(current)):
    return _r2_view(request, auth.scope.db, auth.org_id)


class R2In(BaseModel):
    account_id: str = ""
    bucket: str = ""
    prefix: str = ""
    key_id: str | None = None  # left out or empty: keep the saved one
    secret: str | None = None  # same: never shown, so blank keeps it


@router.put("/r2")
def r2_save(body: R2In, request: Request, auth: Auth = Depends(require("streambox.manage"))):
    from .. import r2

    db = auth.scope.db
    old = r2.load(request.app.state.settings, db, request.app.state.box, auth.org_id)
    new = {"account_id": body.account_id.strip(), "bucket": body.bucket.strip(), "prefix": body.prefix.strip().strip("/"),
           "key_id": (body.key_id or "").strip() or old["key_id"], "secret": (body.secret or "").strip() or old["secret"]}
    if not re.fullmatch(r"[a-zA-Z0-9]{8,64}", new["account_id"]):
        raise HTTPException(422, "The Cloudflare account id is the 32-character id from the R2 page")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,62}", new["bucket"]):
        raise HTTPException(422, "A bucket name uses lower-case letters, numbers and dashes")
    r2.save(db, request.app.state.box, auth.org_id, new)
    auth.scope.audit("streambox.r2.save", "", bucket=new["bucket"])
    db.flush()
    return _r2_view(request, db, auth.org_id)


@router.delete("/r2")
def r2_forget(request: Request, auth: Auth = Depends(require("streambox.manage"))):
    from .. import r2

    r2.forget(auth.scope.db, auth.org_id)
    auth.scope.audit("streambox.r2.remove", "")
    auth.scope.db.flush()
    return _r2_view(request, auth.scope.db, auth.org_id)


@router.post("/r2/test")
def r2_test(request: Request, auth: Auth = Depends(require("streambox.manage"))):
    from .. import r2

    c = r2.client(request.app.state.settings, auth.scope.db, request.app.state.box, auth.org_id,
                  transport=getattr(request.app.state, "r2_transport", None))
    if c is None:
        raise HTTPException(409, "Save the account id, bucket and access key first")
    try:
        c.check()
    except r2.R2Error as e:
        raise HTTPException(502, str(e))
    return {"ok": True}


@router.post("/feeds/{feed_id}/r2")
def r2_retry(feed_id: int, request: Request, auth: Auth = Depends(require("streambox.manage"))):
    from .. import r2
    from ..models import MediaItem

    f = auth.scope.get(StreamboxFeed, feed_id)
    m = auth.scope.get(MediaItem, f.media_id) if f and f.media_id else None
    if f is None or m is None or f.status != "done":
        raise HTTPException(409, "That recording is not filed yet")
    if m.offloaded_at:
        raise HTTPException(409, "That file is on the NAS; bring it back first")
    if r2.client(request.app.state.settings, auth.scope.db, request.app.state.box, auth.org_id) is None:
        raise HTTPException(409, "Save the R2 login first")
    if (f.detail or {}).get("r2_working"):
        raise HTTPException(409, "A copy is already running")
    f.detail = {**f.detail, "r2_working": True, "r2_error": None}
    auth.scope.db.commit()  # the worker reads it from its own session
    request.app.state.streambox.copy_later(f.id)
    return _feed_row(auth, f, org_tz(auth.scope.db, auth.org_id))
