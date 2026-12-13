"""Approve, listen to and recall public teaching resources."""
from __future__ import annotations

import html
import secrets
from datetime import datetime
from email.utils import format_datetime
from typing import Literal
from xml.etree import ElementTree as ET

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import healthcheck, teaching, teaching_pages, transcript_fix, writing
from ..deps import Auth, get_db, require
from ..models import Organization, WorkspaceNote, now
from ..scope import Scope
from ..workspace import lock, read, write

router = APIRouter(tags=["teaching archive"])
HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}


class Pin(BaseModel):
    rev: int = Field(ge=1)
    fingerprint: str = Field(pattern="^[0-9a-f]{64}$")


class Release(Pin):
    publish_full: Literal[True]
    topics: list[str] = Field(default_factory=list, max_length=8)
    article: int | None = Field(None, gt=0)
    audio: bool = False


def _root(request):
    settings = request.app.state.settings
    url = (settings.public_url or "").rstrip("/")
    if settings.environment == "demo":
        return str(request.base_url).rstrip("/")
    return url if url.startswith("https://") else None


@router.get("/api/teaching")
def dashboard(request: Request, auth: Auth = Depends(require("content.approve"))):
    org = auth.scope.db.get(Organization, auth.org_id)
    rows = []
    for note in teaching.notes(auth.scope):
        row = note.value
        ok = bool(teaching.checked(auth.scope, request.app.state.settings, note))
        rows.append({**teaching.public_summary(row, org.slug), "rev": row["rev"], "id": row["id"], "available": ok})
    return {"path": f"/teaching/{org.slug}", "entries": rows, "feed_enabled": bool(_root(request))}


@router.get("/api/teaching/{cid}/preview")
def preview(cid: int, rev: int, request: Request, auth: Auth = Depends(require("content.approve"))):
    return teaching.preview(auth.scope, request.app.state.settings, cid, rev)


@router.post("/api/teaching/{cid}/audio", status_code=202)
def encode(cid: int, body: Pin, request: Request, background: BackgroundTasks, auth: Auth = Depends(require("content.approve"))):
    settings = request.app.state.settings
    row, _, path = teaching.review(auth.scope, settings, cid, body.rev, inspect_file=True)
    if row["fingerprint"] != body.fingerprint:
        raise HTTPException(409, "Reopen this version to verify the recording.")
    target = teaching.episode(settings, auth.org_id, body.fingerprint)
    if teaching.audio_state(target) in ("ready", "working"):
        return {"audio": teaching.audio_state(target)}
    if healthcheck.busy(auth.scope.db, now(), 20):
        raise HTTPException(409, "Wait until recording or broadcast work has finished.")
    if not request.app.state.audio_lock.acquire(blocking=False):
        raise HTTPException(409, "Another episode is being prepared.")
    teaching.AUDIO_STATE[target] = "working"
    background.add_task(teaching.encode, target, path, settings, request.app.state.session_factory, request.app.state.audio_lock)
    return {"audio": "working"}


@router.get("/api/teaching/{cid}/audio")
def listen(cid: int, rev: int, fingerprint: str, request: Request, auth: Auth = Depends(require("content.approve"))):
    settings = request.app.state.settings
    row, _, _ = teaching.review(auth.scope, settings, cid, rev)
    file = teaching.episode(settings, auth.org_id, fingerprint)
    if row["fingerprint"] != fingerprint or not file.is_file():
        raise HTTPException(404, teaching.UNAVAILABLE)
    return FileResponse(file, media_type="audio/mpeg", headers=HEADERS)


@router.post("/api/teaching/{cid}/release", status_code=201)
def publish(cid: int, body: Release, request: Request, auth: Auth = Depends(require("content.approve"))):
    settings = request.app.state.settings
    row = teaching.preview(auth.scope, settings, cid, body.rev)
    if row["fingerprint"] != body.fingerprint:
        raise HTTPException(409, "The source has changed. Review the new transcript first.")
    if body.audio and (not _root(request) or row["audio"] != "ready"):
        raise HTTPException(409, "Set a public HTTPS address and prepare the episode before releasing it.")
    lines = row.pop("lines")
    article = next((a for a in row.pop("articles") if a["id"] == body.article), None)
    if body.article and not article:
        raise HTTPException(409, "Select an approved article made from this exact version.")
    tags = list(dict.fromkeys(" ".join(t.split()) for t in body.topics if t.strip()))
    if any(len(t) > 64 for t in tags):
        raise HTTPException(422, "Keep each topic within 64 characters.")
    index = " ".join([*tags, *row["references"], row["title"], row["series"], *[s["text"] for s in lines],
                      article["body"] if article else ""]).casefold()
    org = auth.scope.db.get(Organization, auth.org_id)
    lock(auth)
    auth.scope.db.expire_all()
    if body.audio and not teaching.episode(settings, auth.org_id, row["fingerprint"]).is_file():
        raise HTTPException(409, "The audio preview is no longer available. Prepare it again.")
    key = secrets.token_hex(12)
    if any(note.value["id"] == cid for note in teaching.notes(auth.scope)):
        raise HTTPException(409, "Withdraw the existing release for this service first.")
    data = {**row, "audio": body.audio, "topics": tags, "article": body.article, "article_hash": writing.digest(article),
            "search": index, "key": key, "published": now().isoformat()}
    note = write(auth, teaching.TOPIC, data, 0, key)
    if not teaching.checked(auth.scope, settings, note):
        raise HTTPException(409, "The release changed while you were reviewing it. Reopen it first.")
    auth.scope.audit("teaching.release", key, content=cid, rev=body.rev, audio=body.audio, article=body.article)
    return teaching.public_summary(data, org.slug)


@router.delete("/api/teaching/releases/{key}")
def withdraw(key: str, request: Request, auth: Auth = Depends(require("content.approve"))):
    lock(auth)
    note = read(auth, teaching.TOPIC, key)
    if not note or not note.value.get("key"):
        raise HTTPException(404, teaching.UNAVAILABLE)
    row = note.value
    write(auth, teaching.TOPIC, {"withdrawn": now().isoformat()}, note.version, key)
    auth.scope.audit("teaching.withdraw", key, content=row["id"], rev=row["rev"])
    auth.scope.db.commit()
    if row["audio"]:
        # A prompt re-release can reuse this file. Check under the same lock as publication.
        lock(auth)
        if not any(n.value.get("audio") and n.value.get("fingerprint") == row["fingerprint"] for n in teaching.notes(auth.scope)):
            try:
                teaching.episode(request.app.state.settings, auth.org_id, row["fingerprint"]).unlink(missing_ok=True)
            except OSError:
                auth.scope.audit("teaching.audio_cleanup_failed", key)
    return {"withdrawn": True}


@router.get("/api/teaching/letters/{cid}/{rev}.eml")
def newsletter(cid: int, rev: int, request: Request, auth: Auth = Depends(require("content.write"))):
    raw = teaching.newsletter(auth.scope, request.app.state.settings, cid, rev)
    return Response(raw, media_type="message/rfc822",
                    headers={**HEADERS, "Content-Disposition": f'attachment; filename="newsletter-{cid}-v{rev}.eml"'})


def _public(slug, db):
    org = db.scalars(select(Organization).where(Organization.slug == slug)).first()
    if not org:
        raise HTTPException(404, teaching.UNAVAILABLE)
    return org, Scope(db, org.id)


def _get(scope, key, request):
    note = scope.one(WorkspaceNote, WorkspaceNote.topic == teaching.TOPIC, WorkspaceNote.user_id == 0, WorkspaceNote.subject == key)
    item = teaching.checked(scope, request.app.state.settings, note) if note and note.value.get("key") == key else None
    if not item:
        raise HTTPException(404, teaching.UNAVAILABLE)
    return item


@router.get("/teaching/{slug}")
def index(slug: str, request: Request, q: str = Query("", max_length=140), page: int = Query(0, ge=0, le=10000),
          db: Session = Depends(get_db)):
    org, scope = _public(slug, db)
    settings = request.app.state.settings
    hits = teaching.search(scope, settings, slug, q, page)
    if not hits and not teaching.search(scope, settings, slug, "", 0):
        raise HTTPException(404, teaching.UNAVAILABLE)
    return teaching_pages.index(org, hits, q, page, HEADERS)


@router.get("/teaching/{slug}/feed.xml")
def rss(slug: str, request: Request, db: Session = Depends(get_db)):
    org, scope = _public(slug, db)
    root = _root(request)
    if not root:
        raise HTTPException(404, teaching.UNAVAILABLE)
    base = f"{root}/teaching/{slug}"
    feed = ET.Element("rss", version="2.0")
    channel = ET.SubElement(feed, "channel")
    ET.SubElement(channel, "title").text = org.name
    ET.SubElement(channel, "description").text = f"Teaching from {org.name}"
    ET.SubElement(channel, "link").text = base
    settings = request.app.state.settings
    for note in teaching.notes(scope):
        row = note.value
        if not row["audio"] or not teaching.checked(scope, settings, note):
            continue
        file = teaching.episode(settings, scope.org_id, row["fingerprint"])
        if not file.is_file():
            continue
        url = base + "/" + row["key"]
        entry = ET.SubElement(channel, "item")
        ET.SubElement(entry, "title").text = row["title"]
        ET.SubElement(entry, "link").text = url
        ET.SubElement(entry, "guid", isPermaLink="true").text = url
        ET.SubElement(entry, "pubDate").text = format_datetime(datetime.fromisoformat(row["published"]), usegmt=True)
        ET.SubElement(entry, "description").text = " · ".join(row["topics"]) or row["title"]
        ET.SubElement(entry, "enclosure", type="audio/mpeg", length=str(file.stat().st_size), url=url + "/episode.mp3")
    if not channel.findall("item"):
        raise HTTPException(404, teaching.UNAVAILABLE)
    return Response(ET.tostring(feed, encoding="utf-8", xml_declaration=True), media_type="application/rss+xml", headers=HEADERS)


@router.get("/teaching/{slug}/{key}")
def show(slug: str, key: str, request: Request, t: float = Query(0, ge=0, le=1e7), db: Session = Depends(get_db)):
    org, scope = _public(slug, db)
    row, lines, _, article = _get(scope, key, request)
    return teaching_pages.detail(org, row, lines, article, min(t, row["duration"]), HEADERS)


@router.api_route("/teaching/{slug}/{key}/{part}", methods=["HEAD", "GET"])
def file(slug: str, key: str, part: str, request: Request, db: Session = Depends(get_db)):
    _, scope = _public(slug, db)
    row, lines, path, _ = _get(scope, key, request)
    if part == "recording":
        return FileResponse(path, media_type=row["type"], headers=HEADERS)
    if part == "episode.mp3" and row["audio"]:
        path = teaching.episode(request.app.state.settings, scope.org_id, row["fingerprint"])
        if path.is_file():
            return FileResponse(path, media_type="audio/mpeg", headers=HEADERS)
    if part in {"captions.vtt", "captions.srt"}:
        cues = [{**s, "text": html.escape(s["text"], quote=False)} for s in lines]
        if part.endswith(".vtt"):
            return Response(transcript_fix.to_vtt(cues), media_type="text/vtt", headers=HEADERS)
        return Response(transcript_fix.to_srt(cues), media_type="text/plain",
                        headers={**HEADERS, "Content-Disposition": 'attachment; filename="captions.srt"'})
    raise HTTPException(404, teaching.UNAVAILABLE)
