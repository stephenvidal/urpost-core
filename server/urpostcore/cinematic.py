"""Cinematic Bible study: a recorded study (or any service type the church picks) re-made as a calm motion-graphics video.

The cinematic add-on (addons/cinematic) keeps the recording's sound and draws the picture itself: scripture appears the
moment it is read, a few key lines and study notes chosen by the church's own AI, the brand kit's colours. Core's part is
here: the church's settings, deciding when to ask for one, and the hand-back.

Settings (one per organization, ServerState `cinematic:<org>`, changed by owner/admin):
  kinds           which schedule types get it: service, study, special (default: study only)
  auto_transcribe a recording that arrives for one of those types is transcribed by itself
  auto_recreate   ...and then re-made by itself (needs the transcript, so it turns transcription on too)
  check_transcript  before the video is made, the church's AI checks the transcript for misheard names, books and words
                  and a person confirms or corrects them (proofread.py); on by default
Both switches are off until a person turns them on, and only recordings that arrive after that are picked up, so the
whole library is never queued at once. A person can always ask for one recording by hand.

The result never airs by itself. It comes back as a new add-on draft revision of the service whose own video
(`revisions.media_id`) is the cinematic file; an Admin approves it like any other revision, and approving it moves the
calendar entry to it (content.follow_approval). The original recording is kept and can be chosen again."""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from . import addons, brand, church, proofread
from .config import Settings
from .models import BrandKit, ContentItem, Job, MediaItem, Organization, Revision, Series, ServerState, as_utc, now, title_of
from .broadcast.engine import Broadcaster
from .scope import Scope
from .storage import media_path

log = logging.getLogger(__name__)

KIND = "cinematic"
TYPES = ("service", "study", "special")
DEFAULTS = {"kinds": ["study"], "auto_transcribe": False, "auto_recreate": False, "check_transcript": True, "since": None}
# How it looks (Nov 30, 2026, from a viewer of the first full study): keep each recording's own intro (found in the
# recording, never a saved copy), show the title when the teacher says it (and after the intro only if asked), and the
# lesson title in quiet stretches instead of the schedule name ("series" brings the old look back).
INTRO_MODES = ("auto", "none", "fixed")
LABELS = ("title", "series")
SCREEN = {"intro": "auto", "intro_s": None, "title_after_intro": False, "centre_label": "title"}
TICK_S = 60
COLOURS = {"primary": "#0e6b73", "accent": "#e2b45c", "light": "#f6f1e7", "dark": "#0d1630"}  # = Studio's brand kit defaults


# ---- Settings ---------------------------------------------------------------------------------------------
def _key(org_id: int) -> str:
    return f"cinematic:{org_id}"


def get_settings(db: Session, org_id: int) -> dict:
    row = db.get(ServerState, _key(org_id))
    v = (row.value if row else None) or {}
    kinds = [k for k in TYPES if k in (v.get("kinds") if isinstance(v.get("kinds"), list) else DEFAULTS["kinds"])]
    recreate = bool(v.get("auto_recreate"))
    intro_s = v.get("intro_s")
    return {"kinds": kinds, "auto_transcribe": bool(v.get("auto_transcribe")) or recreate, "auto_recreate": recreate,
            "check_transcript": v.get("check_transcript") is not False, "since": v.get("since"),
            "intro": v.get("intro") if v.get("intro") in INTRO_MODES else SCREEN["intro"],
            "intro_s": float(intro_s) if isinstance(intro_s, (int, float)) and intro_s > 0 else None,
            "title_after_intro": bool(v.get("title_after_intro")),
            "centre_label": v.get("centre_label") if v.get("centre_label") in LABELS else SCREEN["centre_label"]}


def save_settings(db: Session, org_id: int, kinds: list[str] | None = None, auto_transcribe: bool | None = None,
                  auto_recreate: bool | None = None, check_transcript: bool | None = None, screen: dict | None = None) -> dict:
    cur = get_settings(db, org_id)
    was_auto = cur["auto_transcribe"] or cur["auto_recreate"]
    if kinds is not None:
        bad = [k for k in kinds if k not in TYPES]
        if bad:
            raise ValueError(f"Unknown service type: {bad[0]}")
        cur["kinds"] = [k for k in TYPES if k in kinds]
    if auto_transcribe is not None:
        cur["auto_transcribe"] = auto_transcribe
    if auto_recreate is not None:
        cur["auto_recreate"] = auto_recreate
    if check_transcript is not None:
        cur["check_transcript"] = check_transcript
    for k, v in (screen or {}).items():
        if v is None and k != "intro_s":
            continue
        if k == "intro" and v not in INTRO_MODES:
            raise ValueError("The intro is found, left out or a fixed length")
        if k == "centre_label" and v not in LABELS:
            raise ValueError("The centre shows the lesson title or the schedule name")
        if k == "intro_s" and v is not None and not (0 < float(v) <= 600):
            raise ValueError("A fixed intro is between 1 second and 10 minutes")
        cur[k] = (float(v) if v is not None else None) if k == "intro_s" else bool(v) if k == "title_after_intro" else v
    if cur["intro"] == "fixed" and not cur["intro_s"]:
        raise ValueError("Give the intro's length in seconds")
    if cur["auto_recreate"]:
        cur["auto_transcribe"] = True  # a cinematic version is made from the transcript
    if (cur["auto_transcribe"] or cur["auto_recreate"]) and not was_auto:
        cur["since"] = now().isoformat()  # only what arrives from now on; the library isn't queued all at once
    row = db.get(ServerState, _key(org_id))
    if row is None:
        db.add(ServerState(key=_key(org_id), value=cur))
    else:
        row.value = cur
    return cur


# ---- What a recording has ---------------------------------------------------------------------------------
def recording_of(scope: Scope, c: ContentItem) -> MediaItem | None:
    """The service's original recording (the item's own file, never a cinematic version of it)."""
    if c.kind != "broadcast" or not c.media_id:
        return None
    m = scope.get(MediaItem, c.media_id)
    return m if m is not None and m.kind == "recording" and m.removed_at is None else None


def transcript_of(scope: Scope, m: MediaItem) -> MediaItem | None:
    kids = scope.all(MediaItem, MediaItem.parent_id == m.id, MediaItem.filename == "transcript.json", MediaItem.removed_at.is_(None),
                     order_by=MediaItem.id)
    return kids[-1] if kids else None


def has_words(settings: Settings, tr: MediaItem) -> bool:
    """Whether the transcript carries word times (transcripts made before Nov 29, 2026 don't). Without them a verse
    could only be shown when its sentence began, which is the drift Stephen saw in the first demos."""
    try:
        doc = json.loads(media_path(settings.media_dir, tr).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    segs = [s for s in doc.get("segments") or [] if s.get("text")]
    return bool(segs) and sum(1 for s in segs if s.get("words")) >= 0.8 * len(segs)


def versions_of(scope: Scope, m: MediaItem) -> list[MediaItem]:
    return scope.all(MediaItem, MediaItem.parent_id == m.id, MediaItem.kind == "recording", MediaItem.removed_at.is_(None),
                     order_by=MediaItem.id)


def is_cinematic(m: MediaItem | None) -> bool:
    return bool(m and m.kind == "recording" and m.parent_id and m.filename.startswith("cinematic"))


def applies(scope: Scope, c: ContentItem, kinds: list[str]) -> bool:
    s = scope.get(Series, c.series_id) if c.series_id else None
    return s is not None and (s.kind or "service") in kinds


def _jobs(scope: Scope, kind: str, **subject) -> list[Job]:
    return [j for j in scope.all(Job, Job.kind == kind, order_by=Job.id) if all((j.subject or {}).get(k) == v for k, v in subject.items())]


# ---- What the add-on is given --------------------------------------------------------------------------------
def _clock(hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    return f"{(h % 12) or 12}{f':{m:02d}' if m else ''} {'AM' if h < 12 else 'PM'}"


DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def look(scope: Scope, c: ContentItem) -> dict:
    """Everything the picture is drawn from, decided here so the add-on needs no other reads: the words of the approved
    (or latest) revision, the schedule, the church details and the brand kit. Fixed at queue time, so a re-render of the
    same job draws the same frames."""
    org = scope.db.get(Organization, scope.org_id)
    revs = sorted(scope.all(Revision, Revision.content_id == c.id), key=lambda r: r.rev)
    last = revs[-1] if revs else None
    series = scope.get(Series, c.series_id) if c.series_id else None
    ch = church.view(org)
    found = brand.approved(scope)
    data = found[1] if found else None
    kit = scope.one(BrandKit)
    colours = {**COLOURS, **((kit.colors if kit else None) or {})}
    speaker = ((last.data or {}).get("speaker") if last and isinstance(last.data, dict) else None) or (series.default_speaker if series else None) \
        or ch.get("speaker") or ""
    kind = (series.kind if series else None) or "service"
    def when(name: str, day: int, at: str) -> str:  # "Saturday worship 11 AM", "Bible study Tuesday 7:30 PM"
        d = DAYS[day]
        return f"{name} {_clock(at)}" if d.lower() in name.lower() else f"{name} {d} {_clock(at)}"

    times = [when(ch["service_name"], ch["service_day"], ch["service_time"]),
             when(ch["study_name"], ch["study_day"], ch["study_time"])] if ch.get("saved") else []
    return {
        "title": title_of(c, last) or c.title,
        "series": ch["broadcast_name"] or (series.name if series else ""),
        "kind": kind,
        "speaker": speaker,
        "org": org.name if org else "",
        "outro_lines": ["  ·  ".join(times)] if times else [],
        "theme": {"hero": colours["primary"], "brand": colours["accent"], "bg": colours["dark"], "ink": colours["light"]},
        "logo_media_id": kit.logo_media_id if kit else None,
        "misheard": {f.heard: f.correct for f in (data.misheard if data else []) if f.heard and f.correct},
        "opening_s": round(data.service.opening_min * 60) if data else 0,
        "screen": {k: v for k, v in get_settings(scope.db, scope.org_id).items() if k in SCREEN},
        "brand_rev": found[0] if found else None,
    }


# ---- Asking for one ----------------------------------------------------------------------------------------
class NotPossible(Exception):
    """Why a cinematic version can't be asked for now, in words for a person (409)."""


def state(scope: Scope, settings: Settings, c: ContentItem) -> dict:
    """What the service sheet shows: the work under way, the versions made, which one the latest revision uses."""
    m = recording_of(scope, c)
    if m is None:
        return {"possible": False, "why": "Only a service with a recording can have a cinematic version"}
    tr = transcript_of(scope, m)
    kinds = addons.registered_kinds(scope)
    jobs = _jobs(scope, KIND, content_id=c.id)
    tjobs = [j for j in _jobs(scope, "transcribe", media_id=m.id) if (j.payload or {}).get("cinematic_content_id") == c.id]
    revs = sorted(scope.all(Revision, Revision.content_id == c.id), key=lambda r: r.rev)
    # Only a cinematic version counts: a replaced recording (Replace the recording) is the revision's own file too.
    own = scope.get(MediaItem, revs[-1].media_id) if revs and revs[-1].media_id and revs[-1].media_id != m.id else None
    using = own.id if is_cinematic(own) else None
    s = get_settings(scope.db, scope.org_id)
    rv = proofread.latest(scope, tr) if tr else None
    pjobs = proofread.jobs_for(scope, tr.id) if tr else []
    pjob = pjobs[-1] if pjobs and (rv is None or (rv.job_id or 0) < pjobs[-1].id) else None
    return {
        "possible": True,
        "recording_id": m.id,
        "sound_only": Broadcaster.sound_only(m),
        "transcript": None if tr is None else {"id": tr.id, "words": has_words(settings, tr)},
        "addon": KIND in kinds, "transcribe_addon": "transcribe" in kinds,
        "job": _job_view(jobs[-1], scope) if jobs else None,
        "transcribe_job": _job_view(tjobs[-1], scope) if tjobs and (not jobs or tjobs[-1].id > jobs[-1].id) else None,
        "versions": [{"id": v.id, "title": v.title, "size": v.size, "created_at": as_utc(v.created_at).isoformat()}
                     for v in versions_of(scope, m) if is_cinematic(v)],
        "using": using,
        "auto": applies(scope, c, s["kinds"]) and s["auto_recreate"],
        "check": s["check_transcript"], "proofread_addon": proofread.KIND in kinds,
        "review": proofread.view(rv, proofread.read_doc(settings, tr) if rv and rv.status == "open" else None) if rv and rv.status != "stale" else None,
        "proofread_job": _job_view(pjob, scope) if pjob else None,
    }


def _job_view(j: Job, scope: Scope | None = None) -> dict:
    """A job as the app shows it; with the scope, a queued one also says why it hasn't started (addons.why_waiting)."""
    waiting = addons.why_waiting(scope, j) if scope is not None and j.status == "queued" else None
    held = addons.held(scope, j) if scope is not None else False
    return {"waiting": waiting, "held": held, "forced": j.forced_at is not None, "id": j.id, "kind": j.kind, "subject": j.subject, "status": j.status, "progress": j.progress, "stage": j.stage, "worker": j.worker,
            "error": j.error, "attempts": j.attempts, "max_attempts": j.max_attempts, "result": j.result, "created_at": as_utc(j.created_at).isoformat()}


def request(scope: Scope, settings: Settings, c: ContentItem, by: str = "person") -> Job:
    """Queues the cinematic version, or first a transcript with word times when there isn't one. Raises NotPossible."""
    m = recording_of(scope, c)
    if m is None:
        raise NotPossible("Only a service with a recording can have a cinematic version")
    if c.archived_at is not None:
        raise NotPossible("This service is archived")
    kinds = addons.registered_kinds(scope)
    if KIND not in kinds:
        raise NotPossible("Turn on the Cinematic add-on first (Settings › Add-ons)")
    open_ = [j for j in _jobs(scope, KIND, content_id=c.id) if j.status in ("queued", "leased")]
    if open_:
        raise NotPossible("A cinematic version of this service is already being made")
    tr = transcript_of(scope, m)
    if tr is not None and has_words(settings, tr):
        j = _next(scope, c, m, tr, by)
        if j is None:
            n = sum(1 for i in (proofread.latest(scope, tr).items or []) if not i.get("decision"))
            raise NotPossible(f"Check the transcript first: {n} place{'s' if n != 1 else ''} to confirm or correct")
        return j
    if "transcribe" not in kinds:
        raise NotPossible("It needs a transcript with word timings first: turn on the Transcripts add-on")
    for j in _jobs(scope, "transcribe", media_id=m.id):
        if j.status in ("queued", "leased"):  # already listening: the cinematic version follows when it is done
            j.payload = {**(j.payload or {}), "cinematic_content_id": c.id, "cinematic_by": by}
            return j
    j = addons.enqueue(scope, "transcribe", {"media_id": m.id}, {"cinematic_content_id": c.id, "cinematic_by": by})
    return j


def _queue(scope: Scope, c: ContentItem, m: MediaItem, tr: MediaItem, by: str) -> Job:
    j = addons.enqueue(scope, KIND, {"content_id": c.id, "media_id": m.id}, {"transcript_id": tr.id, "look": look(scope, c), "by": by},
                       max_attempts=2)
    scope.audit("cinematic.queued", str(c.id), job=j.id, by=by)
    return j


def _context(scope: Scope, c: ContentItem) -> dict:
    lk = look(scope, c)
    return {k: lk[k] for k in ("title", "series", "speaker", "org", "kind")}


def _next(scope: Scope, c: ContentItem, m: MediaItem, tr: MediaItem, by: str) -> Job | None:
    """The step after a transcript with word times: the transcript check when the church wants one (and an add-on can
    do it), else the video. None while a person still has places in the check to decide."""
    if get_settings(scope.db, scope.org_id)["check_transcript"] and proofread.KIND in addons.registered_kinds(scope):
        rv = proofread.latest(scope, tr)
        if rv is None or rv.status == "stale":
            if by == "auto" and any(j.status == "failed" for j in proofread.jobs_for(scope, tr.id)):
                return None  # asked once; a person can ask again
            return proofread.request(scope, m, tr, c.id, by, _context(scope, c))
        if rv.status == "open":
            if rv.then_content_id != c.id:
                rv.then_content_id, rv.then_by = c.id, by  # saving the check goes on to the video
            return None
    return _queue(scope, c, m, tr, by)


def after_review(scope: Scope, rv) -> None:  # noqa: ANN001
    """The transcript check a cinematic version waited for was saved (or found nothing): make the video."""
    c = scope.get(ContentItem, rv.then_content_id or 0)
    if c is None or c.archived_at is not None or KIND not in addons.registered_kinds(scope):
        return
    m = recording_of(scope, c)
    tr = scope.get(MediaItem, rv.transcript_id)
    if m is None or tr is None or tr.parent_id != m.id:
        return
    if any(j.status in ("queued", "leased") for j in _jobs(scope, KIND, content_id=c.id)):
        return
    _queue(scope, c, m, tr, rv.then_by or "person")


def after_transcript(scope: Scope, job: Job, result: dict) -> None:
    """A transcript asked for on the way to a cinematic version is done: queue the version (the add-on wrote word times)."""
    c = scope.get(ContentItem, (job.payload or {}).get("cinematic_content_id") or 0)
    if c is None or c.archived_at is not None or KIND not in addons.registered_kinds(scope):
        return
    m = recording_of(scope, c)
    tr = scope.get(MediaItem, (result or {}).get("transcript_media_id") or 0) if m else None
    if m is None or tr is None or tr.parent_id != m.id:
        return
    if any(j.status in ("queued", "leased") for j in _jobs(scope, KIND, content_id=c.id)):
        return
    _next(scope, c, m, tr, (job.payload or {}).get("cinematic_by") or "auto")


# ---- By itself ---------------------------------------------------------------------------------------------
def auto(scope: Scope, settings: Settings) -> int:
    """Picks up recordings that arrived for a chosen service type since the switches were turned on. Each is asked
    for once: a failed transcript or render is never queued again by this loop (a person can try again)."""
    s = get_settings(scope.db, scope.org_id)
    if not (s["auto_transcribe"] or s["auto_recreate"]) or not s["kinds"] or not s["since"]:
        return 0
    since = as_utc(datetime.fromisoformat(s["since"]))
    kinds = addons.registered_kinds(scope)
    n = 0
    for c in scope.all(ContentItem, ContentItem.kind == "broadcast", ContentItem.archived_at.is_(None), ContentItem.series_id.is_not(None)):
        if as_utc(c.created_at) < since or not applies(scope, c, s["kinds"]):
            continue
        m = recording_of(scope, c)
        if m is None or m.offloaded_at:
            continue
        tr = transcript_of(scope, m)
        tjobs = _jobs(scope, "transcribe", media_id=m.id)
        if s["auto_recreate"] and KIND in kinds:
            if _jobs(scope, KIND, content_id=c.id):
                continue  # asked for once already
            if tr is not None and has_words(settings, tr):
                ids = {x.id for x in proofread.jobs_for(scope, tr.id)}
                j = _next(scope, c, m, tr, "auto")
                if j is not None and j.id not in ids:
                    n += 1
            elif "transcribe" in kinds and not [j for j in tjobs if tr is None or as_utc(j.created_at) >= as_utc(tr.created_at)]:
                addons.enqueue(scope, "transcribe", {"media_id": m.id}, {"cinematic_content_id": c.id, "cinematic_by": "auto"})
                n += 1
            elif any(j.status in ("queued", "leased") for j in tjobs):
                for j in tjobs:
                    if j.status in ("queued", "leased") and not (j.payload or {}).get("cinematic_content_id"):
                        j.payload = {**(j.payload or {}), "cinematic_content_id": c.id, "cinematic_by": "auto"}
        elif s["auto_transcribe"] and "transcribe" in kinds and tr is None and not tjobs:
            addons.enqueue(scope, "transcribe", {"media_id": m.id})
            n += 1
    if n:
        scope.audit("cinematic.auto", "", queued=n)
    return n


class CinematicRunner:
    """Every minute, for organizations with a switch on, asks for what arrived (see auto)."""

    def __init__(self, settings: Settings, factory: sessionmaker[Session]) -> None:
        self.settings, self.factory = settings, factory
        self._stop = threading.Event()

    def tick(self) -> int:
        with self.factory() as db:
            orgs = [int(k.split(":", 1)[1]) for k in db.scalars(select(ServerState.key).where(ServerState.key.like("cinematic:%")))]
        n = 0
        for org_id in orgs:
            with self.factory() as db:
                try:
                    n += auto(Scope(db, org_id), self.settings)
                    db.commit()
                except Exception:  # noqa: BLE001 - one organization's trouble never stops the others
                    db.rollback()
                    log.exception("cinematic tick failed for org %s", org_id)
        return n

    def run_forever(self) -> None:
        while not self._stop.wait(TICK_S):
            self.tick()

    def stop(self) -> None:
        self._stop.set()

