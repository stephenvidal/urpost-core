"""The public archive is an explicit, revocable release of a recording and exact timed transcript."""
from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
from email.message import EmailMessage
from email.policy import SMTP

from fastapi import HTTPException

from . import creative, healthcheck, service_source, writing
from .broadcast.tools import find_tool, probe_codecs, probe_duration
from .models import (Approval, ContentItem, MediaItem, Revision, Series, StudioOrigin, TranscriptReview,
                     WorkspaceNote, as_utc, now, title_of)
from .storage import media_path

TOPIC = "public_teaching"
AUDIO_STATE = {}
SOURCE_TYPES = {"video/mp4", "video/webm", "audio/mpeg", "audio/mp4"}
UNAVAILABLE = "This release is unavailable."


def approved(scope, r):
    return r and scope.one(Approval, Approval.revision_id == r.id)


def review(scope, settings, cid, rev, *, inspect_file=False):
    c, r, info, lines = creative.source(scope, settings, cid, rev)
    if not approved(scope, r):
        raise HTTPException(409, "Approve this exact version first.")
    m = scope.get(MediaItem, info["video_id"])
    if not m or m.removed_at or m.offloaded_at or m.content_type not in SOURCE_TYPES or m.kind != "recording":
        raise HTTPException(409, "Choose a local MP4, WebM, MP3 or M4A service recording.")
    if (info["omitted"] or info["truncated"] or info["recording_id"] != m.id
            or service_source.raw_blocked(scope, m, settings, include=r)):
        raise HTTPException(409, "This archive requires a complete transcript and an unrestricted original. Upload a cleared recording first.")
    if scope.one(TranscriptReview, TranscriptReview.transcript_id == info["transcript_id"], TranscriptReview.status == "open"):
        raise HTTPException(409, "Finish the transcript review first.")
    file = media_path(settings.media_dir, m)
    if not file.is_file() or file.stat().st_size != m.size:
        raise HTTPException(409, "Restore the original recording first.")
    duration = None
    if inspect_file:
        ffprobe = find_tool("ffprobe", settings.ffprobe)
        duration = probe_duration(ffprobe, file)
        # The archive serves the entire original file. Never expose a second language,
        # private audio track, attachment or embedded subtitle the player did not show.
        tracks = ("audio", "video") if m.content_type.startswith("video/") else ("audio",)
        codecs = probe_codecs(ffprobe, file, expected_tracks=tracks)
        if (not duration or not codecs or not codecs.get("audio") or
                (m.content_type.startswith("video/") and not codecs.get("video"))):
            raise HTTPException(409, "Use a cleared recording with one audio track and no additional tracks or attachments.")
        if max(x["end"] for x in lines) > duration + 1 or any(a["start"] > b["start"] for a, b in zip(lines, lines[1:])):
            raise HTTPException(409, "Check the transcript timing against this recording.")
    series = scope.get(Series, c.series_id) if c.series_id else None
    title = title_of(c, r)
    pin = writing.digest(info["fingerprint"], info["transcript_id"], m.id, m.sha256, title)
    return ({"id": c.id, "rev": r.rev, "title": title, "fingerprint": pin, "media_id": m.id,
             "series": series.name if series else "", "type": m.content_type, "duration": duration},
            lines, file)


def articles(scope, settings, cid, rev):
    for origin in scope.all(StudioOrigin, StudioOrigin.kind == "article", StudioOrigin.source_id == cid, StudioOrigin.source_rev == rev):
        post = scope.get(ContentItem, origin.content_id)
        if not post or post.archived_at or creative.blocked(scope, settings, post.id):
            continue
        for r in scope.all(Revision, Revision.content_id == post.id, order_by=Revision.rev.desc()):
            if approved(scope, r):
                yield {"id": r.id, "title": title_of(post, r), "body": r.body, "rev": r.rev}


def notes(scope):
    return [n for n in scope.all(WorkspaceNote, WorkspaceNote.topic == TOPIC, WorkspaceNote.user_id == 0,
                                 order_by=WorkspaceNote.updated_at.desc()) if n.value.get("key")]


def checked(scope, settings, note):
    """Recheck every route including byte ranges, direct episode URLs, captions and the feed."""
    saved = note.value
    try:
        row, lines, path = review(scope, settings, saved["id"], saved["rev"])
        if row["fingerprint"] != saved["fingerprint"]:
            return None
        article = None
        if saved.get("article"):
            article = next((a for a in articles(scope, settings, saved["id"], saved["rev"]) if a["id"] == saved["article"]), None)
            if not article or writing.digest(article) != saved["article_hash"]:
                return None
        return saved, lines, path, article
    except (HTTPException, OSError, KeyError, ValueError, TypeError):
        return None


def episode(settings, org_id, pin):
    if not re.fullmatch("[a-f0-9]{64}", pin):
        raise HTTPException(404, UNAVAILABLE)
    return settings.data_dir / "episodes" / str(org_id) / (pin + ".mp3")


def audio_state(target):
    if target.is_file():
        return "ready"
    return AUDIO_STATE.get(target, "none")


def encode(target, path, settings, sf, audio_lock):
    """One low-priority encoder. Abandon incomplete files if playout needs the machine."""
    tmp = target.with_suffix(".partial")
    process = None
    try:
        ffmpeg = find_tool("ffmpeg", settings.ffmpeg)
        if not ffmpeg:
            raise OSError("Missing encoder")
        target.parent.mkdir(parents=True, exist_ok=True)
        args = [ffmpeg, "-v", "error", "-nostdin", "-y", "-threads", "1", "-protocol_whitelist", "file",
                "-i", str(path), "-map", "0:a:0", "-map_metadata", "-1", "-vn", "-ac", "2", "-ar", "44100",
                "-codec:a", "libmp3lame", "-b:a", "96k", "-threads", "1", "-f", "mp3", str(tmp)]
        if shutil.which("nice"):
            args = ["nice", "-n", "15", *args]
        process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(600):
            try:
                if process.wait(timeout=3) == 0 and tmp.stat().st_size > 0:
                    os.replace(tmp, target)
                    AUDIO_STATE.pop(target, None)
                    return
                break
            except subprocess.TimeoutExpired:
                with sf() as db:
                    if healthcheck.busy(db, now(), 20):
                        break
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        if process and process.poll() is None:
            process.kill()
            process.wait()
        if AUDIO_STATE.get(target) == "working":
            AUDIO_STATE[target] = "failed"
        try:
            tmp.unlink(missing_ok=True)
        finally:
            audio_lock.release()


def preview(scope, settings, cid, rev):
    row, lines, _ = review(scope, settings, cid, rev, inspect_file=True)
    refs, _ = creative.references(settings, " ".join(x["text"] for x in lines))
    return {**row, "lines": lines, "references": list(dict.fromkeys(r["name"] for r in refs if r["valid"])),
            "audio": audio_state(episode(settings, scope.org_id, row["fingerprint"])),
            "articles": list(articles(scope, settings, cid, rev))}


def newsletter(scope, settings, cid, rev):
    origin = scope.one(StudioOrigin, StudioOrigin.content_id == cid, StudioOrigin.kind == "newsletter")
    c = scope.get(ContentItem, cid)
    r = scope.one(Revision, Revision.content_id == cid, Revision.rev == rev)
    if not c or c.archived_at or not approved(scope, r) or not origin or creative.blocked(scope, settings, cid, r):
        raise HTTPException(409, "Select an approved newsletter with a current source.")
    letter = EmailMessage(policy=SMTP)
    letter["Subject"] = " ".join(title_of(c, r).split())
    letter["X-Unsent"] = "1"
    letter.set_content(r.body)
    body = "<br>".join(html.escape(s) for s in r.body.splitlines())
    letter.add_alternative('<main style="max-width:600px;margin:auto;font:18px/1.6 Georgia">' + body + "</main>", subtype="html")
    return letter.as_bytes()


def public_summary(row, slug):
    return {**{k: row[k] for k in ("key", "title", "topics", "series", "references", "audio", "published", "duration")},
            "path": f"/teaching/{slug}/{row['key']}"}


def search(scope, settings, slug, query, page):
    words = query.casefold().split()
    hits, skipped = [], 0
    for n in notes(scope):
        if any(w not in n.value.get("search", "") for w in words):
            continue
        item = checked(scope, settings, n)
        if not item:
            continue
        if skipped < page * 12:
            skipped += 1
            continue
        row, lines, _, article = item
        matches = [s for s in lines if words and all(w in s["text"].casefold() for w in words)]
        if not matches and words:
            matches = [s for s in lines if any(w in s["text"].casefold() for w in words)]
        hits.append({**public_summary(row, slug), "cue": (matches or lines)[0], "article": bool(article)})
        if len(hits) == 13:
            break
    return hits
