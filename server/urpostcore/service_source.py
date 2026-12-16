"""Select the recording actually used, and omit protected speech before it leaves the app.

A cinematic recording uses its parent's clock. A replacement recording has its own clock and transcript.
Until a changed service is approved, use the stricter of the scheduled version and the draft. A segment
crossing a boundary is excluded in full. No transcript summary, alternate text or word arrays are forwarded.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from . import airs, approved_program, postplan, program, services
from .config import Settings
from .models import CalendarEntry, ContentItem, MediaItem, Revision
from .scope import Scope
from .storage import media_path


class Unavailable(ValueError):
    pass


@dataclass
class Restrictions:
    start: float = 0
    end: float | None = None
    hidden: set[tuple[float, float]] = field(default_factory=set)
    check_timing: bool = False

    @property
    def restricted(self) -> bool:
        return bool(self.hidden or self.start or self.end is not None or self.check_timing)

    def allows(self, start: float, end: float) -> bool:
        return (not self.check_timing and _time(start) and _time(end) and self.start <= start < end
                and (self.end is None or end <= self.end)
                and not any(start < b and end > a for a, b in self.hidden))

    def include(self, scope: Scope, c: ContentItem, rev: Revision, settings: Settings | None) -> None:
        snapshot = approved_program.saved(scope, rev)
        # This runs on every public range request. A draft's requested time is enough to protect it
        # without probing the recording or finding its nearest keyframe.
        ps = program.get_settings(scope.db, scope.org_id) if not snapshot else None
        v = airs.of(c, rev, snapshot["intro_default"] if snapshot else ps["intro_default"])
        wanted = snapshot.get("wanted") if snapshot else v["start_s"]
        if (ps and settings and wanted is None and ps["intro"]["media_id"]
                and program.choice(ps, v)["intro"] == "slot"):
            wanted = program.suggest(scope.db, settings, c, rev.data, media_id=rev.media_id or c.media_id)["at"]
        # Honour a person's desired start even if the encoded video snapped to an earlier keyframe.
        self.start = max(self.start, wanted or 0, (snapshot or {}).get("start") or 0, v["start_s"] or 0)
        end = (snapshot or {}).get("choice", v)["end_s"]
        if end is not None:
            self.end = end if self.end is None else min(self.end, end)
        windows = airs.on_air(scope.db, scope.org_id, c, rev, blackouts=(snapshot or {}).get("blackouts", v["blackouts"]))
        self.hidden.update((b["start_s"], b["end_s"]) for b in windows)


def for_recording(scope: Scope, media_id: int, settings: Settings | None = None, *, include: Revision | None = None) -> Restrictions:
    """Aggregate protections on a recording, even for a request by file id with no service id.

    Include the last approval using each recording, an actual calendar selection, any newer draft and an
    explicitly pinned version. An unrelated, rejected draft is not a permanent restriction on the service.
    """
    root = postplan.source_media(scope, media_id)
    same_clock = {root, *(m.id for m in scope.all(MediaItem, MediaItem.parent_id == root, MediaItem.kind == "recording"))}
    via_rev = scope.select(Revision).with_only_columns(Revision.content_id).where(Revision.media_id.in_(same_clock))
    items = scope.all(ContentItem, ContentItem.kind == "broadcast",
                      (ContentItem.media_id.in_(same_clock)) | ContentItem.id.in_(via_rev))
    policy = Restrictions()
    for c in items:
        revs, approved = services.revisions(scope, c)
        matching = [r for r in revs if (r.media_id or c.media_id) in same_clock]
        if not matching:
            continue
        selected = {e.revision_id for e in scope.all(CalendarEntry, CalendarEntry.content_id == c.id,
                                                     CalendarEntry.status != "cancelled")}
        prior = next((r for r in reversed(matching) if r.id in approved), None)
        if prior:
            selected.add(prior.id)
        if include and include.content_id == c.id:
            selected.add(include.id)
        if matching[-1].id == revs[-1].id:
            latest = revs[-1]
            selected.add(latest.id)
            if latest.id not in approved and approved_program.needs_timing_check(scope, c, latest):
                policy.check_timing = True
        for r in matching:
            if r.id in selected:
                policy.include(scope, c, r, settings)
    return policy


def _time(n) -> bool:
    return isinstance(n, (float, int)) and not isinstance(n, bool) and 0 <= n <= 1e9 and math.isfinite(n)


def read_segments(path: Path, policy: Restrictions) -> tuple[list[dict], int]:
    if policy.check_timing:
        raise Unavailable("Review the timing on the replacement recording before using its transcript.")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Unavailable("The transcript couldn't be read. Transcribe the recording again.") from e
    if not isinstance(doc, dict) or not isinstance(doc.get("segments"), list):
        raise Unavailable("This transcript needs timed lines. Transcribe the recording again.")
    segments = []
    for s in doc["segments"]:
        if not isinstance(s, dict) or not isinstance(s.get("text"), str) or not policy.allows(s.get("start"), s.get("end")):
            continue
        words = " ".join(s["text"].split())
        if words:
            segments.append({"start": s["start"], "end": s["end"], "text": words})
    return segments, len(doc["segments"]) - len(segments)


def for_description(scope: Scope, settings: Settings, c: ContentItem, rev: Revision, limit: int | None) -> tuple[str, dict, list[dict]]:
    """Build the exact model input, the source label and only the timed lines included in that input."""
    video_id = rev.media_id or c.media_id
    source_id = postplan.source_media(scope, video_id)
    source = scope.get(MediaItem, source_id)
    if not source or source.removed_at:
        raise Unavailable("That recording is unavailable. Check the video on the service.")
    doc = scope.db.scalars(scope.select(MediaItem).where(
        MediaItem.parent_id == source_id, MediaItem.removed_at.is_(None), MediaItem.filename == "transcript.json"
    ).order_by(MediaItem.id.desc()).limit(1)).first()
    if not doc:
        raise Unavailable("This recording has no transcript yet. Transcribe it first, then try again.")
    rules = for_recording(scope, source_id, settings, include=rev)
    segments, omitted = read_segments(media_path(settings.media_dir, doc), rules)
    lines = []
    remaining = limit if limit is not None else float("inf")
    for s in segments:
        sec = int(s["start"])
        line = f"[{sec // 60}:{sec % 60:02d}] {s['text']}"
        if len(line) > remaining:
            break
        lines.append(line)
        remaining -= len(line) + 1
    text = "\n".join(lines)
    if len(text) < 200:
        if rules.restricted:
            raise Unavailable("Too little speech remains outside the cuts and hidden sections. Write the description by hand.")
        raise Unavailable("The transcript has almost no speech in it, so there is nothing to write from.")
    info = {"rev": rev.rev, "video_id": video_id, "recording_id": source.id, "recording": source.title,
            "transcript_id": doc.id, "included": len(lines), "omitted": omitted, "truncated": len(segments) > len(lines),
            "fingerprint": hashlib.sha256(text.encode()).hexdigest()}
    return text, info, segments[:len(lines)]


def citations(raw: dict, lines: list[dict]) -> list[dict]:
    """Display only verbatim excerpts found in a permitted line. The server supplies the timestamp."""
    result = []
    asked = raw.get("evidence")
    for item in (asked[:6] if isinstance(asked, list) else []):
        if not isinstance(item, str):
            continue
        quote = " ".join(item.split())
        if not 12 <= len(quote) <= 240:
            continue
        row = next((s for s in lines if quote in s["text"]), None)
        if row is not None and all(r["start"] != row["start"] for r in result):
            result.append({"start": row["start"], "end": row["end"], "text": quote})
    return result[:3]


def root_recording(scope: Scope, m: MediaItem | None) -> int | None:
    """Find the parent clock of a transcript, clip, poster, captions file or recording."""
    seen = set()
    while m and m.id not in seen:
        if m.kind == "recording":
            return postplan.source_media(scope, m.id)
        seen.add(m.id)
        m = scope.get(MediaItem, m.parent_id) if m.parent_id else None
    return None


def raw_blocked(scope: Scope, m: MediaItem | None, settings: Settings, *, include: Revision | None = None) -> bool:
    """Recheck at release, even for an older URL or a draft made before a new hide.

    Only a clip returned by a completed cut request with a known source interval can be cleared separately.
    """
    root = root_recording(scope, m)
    if not root:
        return False
    rules = for_recording(scope, root, settings, include=include)
    if not rules.restricted:
        return False
    if m.kind == "clip":
        from .models import Job
        for r in scope.all(Revision, Revision.media_id == m.id, Revision.author_kind == "addon"):
            info = (r.data or {}).get("clip") or {}
            job = scope.get(Job, info.get("job_id")) if isinstance(info, dict) and info.get("job_id") else None
            if (job and job.kind == "clip" and job.status == "succeeded" and job.subject.get("recording_id") == m.parent_id
                    and job.subject.get("content_id") == r.content_id and rules.allows(job.payload.get("start"), job.payload.get("end"))):
                return False
    return True
