"""Post plans (M4). A schedule says what to write after each of its services airs: a title and description for the
video, clip captions, study notes, each with the day, time and channels it should go out on.

When a service of the schedule finishes airing, this module asks for a transcript (if there is none) and then for the
drafts the plan names. Everything it makes is an add-on draft, never approved; the plan's day, time and channels are
only a suggestion stored on the draft (`suggest_at`, `suggest_channels`), and an Admin still approves the exact words
and a person schedules the post. It runs once per broadcast, and nothing is queued when no add-on takes the work.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import addons, series as series_svc
from .models import Broadcast, CalendarEntry, Channel, ContentItem, Job, MediaItem, Revision, Series, as_utc, now
from .scope import Scope

PURPOSES = ("video", "clip", "notes")  # the video's title and description, a clip caption, the study notes
PART_OF = {"video": "video", "clip": "clips", "notes": "post"}  # what the AI drafts add-on is asked to write
AI_PART = {"video": "video", "clip": "clip", "notes": "article"}  # what it calls each draft in data.ai.part
MAX_LINES = 12


class PlanError(ValueError):
    pass


def clean(scope: Scope, raw: dict | None) -> dict | None:
    """The plan as it is stored, or an error naming what is wrong. None (or no lines) clears it."""
    if not raw:
        return None
    lines = raw.get("lines") or []
    if not isinstance(lines, list) or len(lines) > MAX_LINES:
        raise PlanError(f"A plan has at most {MAX_LINES} lines")
    out = []
    for ln in lines:
        purpose = ln.get("purpose")
        if purpose not in PURPOSES:
            raise PlanError("Each line is for video, clip or notes")
        weekday = ln.get("weekday")
        if not isinstance(weekday, int) or not 0 <= weekday <= 6:
            raise PlanError("Each line needs a weekday")
        t = str(ln.get("time") or "")
        try:
            series_svc.parse_time(t)
        except ValueError as err:
            raise PlanError("Each line needs a time like 12:00") from err
        chans = []
        for cid in ln.get("channels") or []:
            ch = scope.get(Channel, cid)
            if ch is None or ch.status == "removed":
                raise PlanError(f"No such channel: {cid}")
            chans.append(cid)
        out.append({"purpose": purpose, "weekday": weekday, "time": t, "channels": list(dict.fromkeys(chans))})
    if not out:
        return None
    return {"enabled": bool(raw.get("enabled", True)), "lines": out}


def parts_of(plan: dict) -> list[str]:
    want = {PART_OF[ln["purpose"]] for ln in plan["lines"]}
    return [p for p in addons.DRAFT_PARTS if p in want]


def next_at(after: datetime, weekday: int, hhmm: str, tz) -> datetime:  # noqa: ANN001
    """The first time on that weekday and clock time (organization zone) that is later than `after`, in UTC."""
    hour, minute = series_svc.parse_time(hhmm)
    local = after.astimezone(tz)
    for i in range(8):
        day = (local + timedelta(days=i)).date()
        if day.weekday() != weekday:
            continue
        at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz).astimezone(timezone.utc)
        if at > after:
            return at
    raise AssertionError("unreachable")


def _plan_for(scope: Scope, bc: Broadcast) -> tuple[Series, dict] | None:
    entry = scope.get(CalendarEntry, bc.entry_id)
    content = scope.get(ContentItem, entry.content_id) if entry else None
    s = scope.get(Series, content.series_id) if content and content.series_id else None
    plan = s.post_plan if s and s.removed_at is None else None
    if not plan or not plan.get("enabled") or not plan.get("lines"):
        return None
    return s, plan


def _transcript_of(scope: Scope, media_id: int) -> int | None:
    for m in scope.all(MediaItem, MediaItem.parent_id == media_id, MediaItem.removed_at.is_(None), order_by=MediaItem.id.desc()):
        if m.filename == "transcript.json":
            return m.id
    return None


def _already(scope: Scope, bc_id: int) -> bool:
    return any((j.payload or {}).get("plan_broadcast_id") == bc_id for j in scope.all(Job, Job.kind.in_(("transcribe", "draft"))))


def _open_work(scope: Scope, bc_id: int) -> bool:
    return any((j.payload or {}).get("plan_broadcast_id") == bc_id and j.status in ("queued", "leased")
               for j in scope.all(Job, Job.kind.in_(("transcribe", "draft"))))


def on_broadcast_ended(scope: Scope, bc: Broadcast) -> None:
    """A service finished: start its schedule's plan, once. Only a service that really aired counts."""
    if bc.status != "completed" or bc.started_at is None or _already(scope, bc.id):
        return
    hit = _plan_for(scope, bc)
    if hit is not None:
        start(scope, bc, hit[0], hit[1], parts_of(hit[1]))


def run_now(scope: Scope, bc: Broadcast, parts: list[str] | None = None) -> str:
    """A person asks for posts from a service that aired. The schedule's plan is used when it has one (its day, time
    and channels become suggestions); otherwise `parts` says what to write. Returns a short plain-words status."""
    if bc.status != "completed" or bc.started_at is None:
        raise PlanError("That service hasn't finished airing")
    if _open_work(scope, bc.id):
        raise PlanError("Posts for that service are already being written")
    entry = scope.get(CalendarEntry, bc.entry_id)
    content = scope.get(ContentItem, entry.content_id) if entry else None
    s = scope.get(Series, content.series_id) if content and content.series_id else None
    plan = s.post_plan if s is not None and s.removed_at is None and (s.post_plan or {}).get("lines") else None
    if parts:
        chosen = [p for p in addons.DRAFT_PARTS if p in parts]
        if not chosen:
            raise PlanError("Choose what to write: video, clips or post")
    elif plan:
        chosen = parts_of(plan)
    else:
        raise PlanError("Choose what to write: video, clips or post")
    if not start(scope, bc, s, plan, chosen):
        raise PlanError("Turn on the Transcripts and AI drafts add-ons first")
    return "started"


def start(scope: Scope, bc: Broadcast, s: Series | None, plan: dict | None, parts: list[str]) -> bool:
    """Queues the transcript (when there is none) and then the drafts. False when no add-on can take the work."""
    media_id = bc.media_id
    name = s.name if s else "Service"
    tid = _transcript_of(scope, media_id)
    mark = {"plan_broadcast_id": bc.id, "plan_series_id": s.id if s else None, "parts": parts}
    if tid is not None:
        return _queue_drafts(scope, s, bc, tid, parts)
    job = addons.queue_if_taken(scope, "transcribe", {"media_id": media_id}, mark)
    if job is None:
        scope.audit("postplan.waiting", str(bc.id), series=name, reason="No transcript add-on is turned on")
        return False
    scope.audit("postplan.started", str(bc.id), series=name, job_id=job.id)
    return True


def _queue_drafts(scope: Scope, s: Series | None, bc: Broadcast, transcript_id: int, parts: list[str]) -> bool:
    tz = series_svc.org_tz(scope.db, scope.org_id)
    day = as_utc(bc.started_at or now()).astimezone(tz)
    payload = {"parts": parts, "transcript_media_id": transcript_id, "plan_broadcast_id": bc.id,
               "plan_series_id": s.id if s else None, "service_date": f"{day:%B} {day.day}, {day.year}"}
    job = addons.queue_if_taken(scope, "draft", {"media_id": bc.media_id}, payload)
    if job is None:
        scope.audit("postplan.waiting", str(bc.id), series=s.name if s else "Service", reason="No AI drafts add-on is turned on")
        return False
    scope.audit("postplan.drafting", str(bc.id), series=s.name if s else "Service", job_id=job.id, parts=parts)
    return True


def after_job(scope: Scope, job: Job, result: dict) -> None:
    """Called when any add-on job succeeds: moves a plan from transcript to drafts, and from drafts to suggestions."""
    p = job.payload or {}
    bc = scope.get(Broadcast, p.get("plan_broadcast_id") or 0)
    if bc is None:
        return
    s = scope.get(Series, p.get("plan_series_id") or 0)
    if job.kind == "transcribe":
        tid = (result or {}).get("transcript_media_id")
        if tid and (result or {}).get("segments"):
            _queue_drafts(scope, s, bc, tid, p.get("parts") or (parts_of(s.post_plan) if s and s.post_plan else []))
        else:
            scope.audit("postplan.waiting", str(bc.id), series=s.name if s else "Service", reason="The recording has no speech to write from")
    elif job.kind == "draft" and s is not None and (s.post_plan or {}).get("lines"):
        suggest(scope, s, s.post_plan, bc, [int(i) for i in (result or {}).get("content_ids") or []])


def suggest(scope: Scope, s: Series, plan: dict, bc: Broadcast, content_ids: list[int]) -> int:
    """Gives each draft the day, time and channels of the next unused plan line of its kind. Returns how many."""
    tz = series_svc.org_tz(scope.db, scope.org_id)
    after = as_utc(bc.ended_at or now())
    by_purpose: dict[str, list[dict]] = {}
    for ln in plan["lines"]:
        by_purpose.setdefault(ln["purpose"], []).append(ln)
    given = 0
    for cid in content_ids:
        c = scope.get(ContentItem, cid)
        revs = scope.all(Revision, Revision.content_id == cid)
        if c is None or not revs:
            continue
        part = ((max(revs, key=lambda r: r.rev).data or {}).get("ai") or {}).get("part")
        purpose = next((k for k, v in AI_PART.items() if v == part), None)
        if purpose is None or not by_purpose.get(purpose):
            continue
        ln = by_purpose[purpose].pop(0)
        c.plan_purpose = purpose
        c.suggest_at = next_at(after, ln["weekday"], ln["time"], tz)
        c.suggest_channels = ln["channels"]
        given += 1
    scope.audit("postplan.drafted", str(bc.id), series=s.name, drafts=len(content_ids), suggested=given)
    return given
