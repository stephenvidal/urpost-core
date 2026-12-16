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
from .models import Broadcast, CalendarEntry, Channel, ContentItem, ContentPlan, Job, MediaItem, Revision, Series, Slot, as_utc, now, title_of
from .scope import Scope

# The video's title and description, a clip caption, the study notes, a quote post, a midweek reminder.
PURPOSES = ("video", "clip", "notes", "quote", "reminder")
PART_OF = {"video": "video", "clip": "clips", "notes": "post", "quote": "quotes", "reminder": "reminder"}  # what the add-on is asked to write
AI_PART = {"video": "video", "clip": "clip", "notes": "article", "quote": "quote", "reminder": "reminder"}  # data.ai.part of each draft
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
            raise PlanError("Each line is for video, clip, notes, quote or reminder")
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


def next_service(scope: Scope, series_id: int | None = None) -> dict | None:
    """The next service a reminder invites people to, as facts the AI may use: the next date of this schedule (or of any
    active schedule), else the next live entry on the calendar. None when nothing is coming up, so the AI leaves a gap."""
    tz = series_svc.org_tz(scope.db, scope.org_id)
    t = now()
    best: tuple[datetime, str] | None = None
    for s in scope.all(Series, Series.removed_at.is_(None)):
        if not s.active or (series_id and s.id != series_id):
            continue
        for x in scope.all(Slot, Slot.series_id == s.id, Slot.status.in_(("open", "filled")), order_by=Slot.scheduled_at):
            at = as_utc(x.scheduled_at)
            if at > t:
                if best is None or at < best[0]:
                    name, _ = series_svc.slot_words(s, x, tz)
                    if x.status == "filled" and x.entry_id:
                        e = scope.get(CalendarEntry, x.entry_id)
                        if e and e.status == "scheduled":
                            name = title_of(scope.get(ContentItem, e.content_id), scope.get(Revision, e.revision_id)) or name
                    best = (at, name or s.name)
                break
    if best is None and series_id:
        return next_service(scope, None)
    if best is None:
        for e in scope.all(CalendarEntry, CalendarEntry.status == "scheduled", order_by=CalendarEntry.scheduled_at):
            c = scope.get(ContentItem, e.content_id)
            if as_utc(e.scheduled_at) > t and c is not None and c.kind == "broadcast" and c.media_id:
                best = (as_utc(e.scheduled_at), title_of(c, scope.get(Revision, e.revision_id)) or "Service")
                break
    if best is None:
        return None
    at = best[0].astimezone(tz)
    clock = at.strftime("%I:%M %p").lstrip("0")
    return {"name": best[1], "at": best[0].isoformat(), "words": f"{best[1]}, {at:%A}, {at:%B} {at.day} at {clock}"}


def _plan_for(scope: Scope, bc: Broadcast) -> tuple[Series, dict] | None:
    entry = scope.get(CalendarEntry, bc.entry_id)
    content = scope.get(ContentItem, entry.content_id) if entry else None
    s = scope.get(Series, content.series_id) if content and content.series_id else None
    plan = s.post_plan if s and s.removed_at is None else None
    if not plan or not plan.get("enabled") or not plan.get("lines"):
        return None
    return s, plan


def source_media(scope: Scope, media_id: int) -> int:
    """The recording a service's words come from. A cinematic version (or any recording an add-on made from another) is
    drawn over its original and keeps its timeline, so the transcript, the drafts and the clips all use the original."""
    m = scope.get(MediaItem, media_id)
    if m is not None and m.parent_id and m.kind == "recording":
        p = scope.get(MediaItem, m.parent_id)
        if p is not None and p.removed_at is None and p.kind == "recording":
            return p.id
    return media_id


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


def run_now(scope: Scope, bc: Broadcast, parts: list[str] | None = None, ai_ready: bool = True) -> str:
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
            raise PlanError("Choose what to write: video, clips, post, quotes or reminder")
    elif plan:
        chosen = parts_of(plan)
    else:
        raise PlanError("Choose what to write: video, clips, post, quotes or reminder")
    # Say what is missing now, not after an hour of transcribing: the drafts step needs an add-on and an AI key.
    kinds = addons.registered_kinds(scope)
    needs_transcript = _transcript_of(scope, source_media(scope, bc.media_id)) is None
    if needs_transcript and "transcribe" not in kinds:
        raise PlanError("Turn on the Transcripts add-on first (Settings › Add-ons)")
    if "draft" not in kinds:
        raise PlanError("Turn on the AI drafts add-on first (Settings › Add-ons)")
    if not ai_ready:
        raise PlanError("The AI drafts add-on has no AI key yet. Add one in Settings › Add-ons › AI drafts, or in Settings › AI providers › Writing")
    if not start(scope, bc, s, plan, chosen):
        raise PlanError("Turn on the Transcripts and AI drafts add-ons first")
    return "started"


def start(scope: Scope, bc: Broadcast, s: Series | None, plan: dict | None, parts: list[str]) -> bool:
    """Queues the transcript (when there is none) and then the drafts. False when no add-on can take the work."""
    media_id = source_media(scope, bc.media_id)
    name = s.name if s else "Service"
    tid = _transcript_of(scope, media_id)
    mark = {"plan_broadcast_id": bc.id, "plan_series_id": s.id if s else None, "parts": parts}
    if tid is not None:
        return _queue_drafts(scope, s, bc, tid, parts)
    job = _open_job(scope, "transcribe", media_id)
    if job is not None:  # already being transcribed (a person tapped Transcribe, or the cinematic study asked): follow it
        job.payload = {**(job.payload or {}), **mark}
    else:
        job = addons.queue_if_taken(scope, "transcribe", {"media_id": media_id}, mark)
    if job is None:
        scope.audit("postplan.waiting", str(bc.id), series=name, reason="No transcript add-on is turned on")
        return False
    scope.audit("postplan.started", str(bc.id), series=name, job_id=job.id)
    return True


def _open_job(scope: Scope, kind: str, media_id: int) -> Job | None:
    return next((j for j in scope.all(Job, Job.kind == kind, Job.status.in_(("queued", "leased")))
                 if (j.subject or {}).get("media_id") == media_id), None)


def _queue_drafts(scope: Scope, s: Series | None, bc: Broadcast, transcript_id: int, parts: list[str]) -> bool:
    tz = series_svc.org_tz(scope.db, scope.org_id)
    day = as_utc(bc.started_at or now()).astimezone(tz)
    payload = {"parts": parts, "transcript_media_id": transcript_id, "plan_broadcast_id": bc.id,
               "plan_series_id": s.id if s else None, "service_date": f"{day:%B} {day.day}, {day.year}"}
    if "reminder" in parts:
        payload["next_service"] = next_service(scope, s.id if s else None)
    media_id = source_media(scope, bc.media_id)
    job = addons.queue_if_taken(scope, "draft", {"media_id": media_id}, payload)
    if job is None and _open_job(scope, "draft", media_id) is not None:
        # Drafts for this recording are already being written (asked for from the Library): one at a time, so this one
        # waits behind it instead of being lost.
        job = addons.enqueue(scope, "draft", {"media_id": media_id}, payload)
    if job is None:
        scope.audit("postplan.waiting", str(bc.id), series=s.name if s else "Service", reason="No AI drafts add-on is turned on")
        return False
    scope.audit("postplan.drafting", str(bc.id), series=s.name if s else "Service", job_id=job.id, parts=parts)
    return True


# Local wall times. The calendar stays empty until a scheduler explicitly confirms.
DEFAULT_TIMES = {"clip": "18:00", "notes": "09:00", "quote": "08:00", "reminder": "12:00", "video": "19:00"}
STUDIO_PURPOSE = {"article": "notes", "study": "notes", "devotional": "notes", "newsletter": "notes",
                  "quote": "quote", "social": "reminder", "clip": "clip", "highlight": "clip", "thumbnail": "video"}


def availability(scope, after):
    busy = {as_utc(row.suggest_at) for row in scope.columns(
        ContentItem, ContentItem.archived_at.is_(None), ContentItem.suggest_at > after, fields=(ContentItem.suggest_at,))}
    busy.update(as_utc(row.scheduled_at) for row in scope.columns(
        CalendarEntry, CalendarEntry.status == "scheduled", CalendarEntry.scheduled_at > after,
        fields=(CalendarEntry.scheduled_at,)))
    services = [as_utc(row.scheduled_at) for row in scope.columns(
        Slot, Slot.status.in_(["open", "filled"]), Slot.scheduled_at > after - timedelta(hours=2),
        fields=(Slot.scheduled_at,))]

    def available(at):
        return at not in busy and all(not start - timedelta(hours=1) <= at < start + timedelta(hours=2) for start in services)

    return available


def prefill(scope: Scope, post: ContentItem, purpose: str, lines: list[dict] | None = None,
            window: ContentPlan | None = None) -> None:
    """Reserve no calendar space. Prefer a matching plan line, then stagger like drafts across days."""
    if post.suggest_at or post.kind != "post":
        return
    tz = series_svc.org_tz(scope.db, scope.org_id)
    after = now()
    local = after.astimezone(tz)
    available = availability(scope, after)
    post.plan_purpose = purpose
    for line in lines or []:
        if line["purpose"] == purpose:
            at = next_at(after, line["weekday"], line["time"], tz)
            if available(at):
                post.suggest_at, post.suggest_channels = at, line["channels"]
                return
    hour, minute = series_svc.parse_time(DEFAULT_TIMES.get(purpose, "10:00"))
    day = local.date() + timedelta(days=1)
    if window and window.starts_on:
        day = max(day, as_utc(window.starts_on).astimezone(tz).date())
    until = as_utc(window.ends_on).astimezone(tz).date() if window and window.ends_on else None
    if until == local.date():
        day = until
    while not until or day <= until:
        at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz).astimezone(timezone.utc)
        if at <= after:
            at = (after + timedelta(hours=1)).replace(second=0, microsecond=0)
            if until and at.astimezone(tz).date() > until:
                return
        if available(at):
            post.suggest_at = at
            return
        day += timedelta(days=1)


def pending_time(post: ContentItem, tz, current: datetime) -> datetime | None:
    """Move an expired proposal by whole local weeks without changing any scheduled entry."""
    if not post.suggest_at:
        return None
    at = as_utc(post.suggest_at)
    if at > current:
        return at
    local = at.astimezone(tz)
    return next_at(current, local.weekday(), local.strftime("%H:%M"), tz)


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
            if not _queue_drafts(scope, s, bc, tid, p.get("parts") or (parts_of(s.post_plan) if s and s.post_plan else [])):
                job.result = {**(job.result or {}), "plan_stopped": "The transcript is ready, but no AI drafts add-on is turned on"}
        else:
            job.result = {**(job.result or {}), "plan_stopped": "The recording has no speech to write from"}
            scope.audit("postplan.waiting", str(bc.id), series=s.name if s else "Service", reason="The recording has no speech to write from")
    elif job.kind == "draft" and s is not None and (s.post_plan or {}).get("lines"):
        suggest(scope, s, s.post_plan, bc, [int(i) for i in (result or {}).get("content_ids") or []])


def suggest(scope: Scope, s: Series, plan: dict, bc: Broadcast, content_ids: list[int]) -> int:
    """Gives each draft the day, time and channels of the next unused plan line of its kind. Returns how many."""
    tz = series_svc.org_tz(scope.db, scope.org_id)
    after = max(as_utc(bc.ended_at or now()), now())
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


# ---- Where a service's posts are, in words a person can act on ---------------------------------------------
STEP = {"transcribe": "transcript", "draft": "drafts"}
KIND_WORDS = {"video": "video title", "clip": "clip", "article": "study notes", "quote": "quote post", "reminder": "reminder"}


def plan_jobs(scope: Scope, bc_id: int) -> list[Job]:
    return [j for j in scope.all(Job, Job.kind.in_(("transcribe", "draft")), order_by=Job.id)
            if (j.payload or {}).get("plan_broadcast_id") == bc_id]


def _why_waiting(scope: Scope, j: Job, ai_ready: bool) -> str:
    return addons.why_waiting(scope, j, ai_ready)


def _made(scope: Scope, ids: list[int]) -> list[dict]:
    out = []
    for cid in ids:
        c = scope.get(ContentItem, int(cid))
        if c is None:
            continue
        revs = scope.all(Revision, Revision.content_id == c.id)
        last = max(revs, key=lambda r: r.rev) if revs else None
        part = (((last.data if last else None) or {}).get("ai") or {}).get("part")
        out.append({"id": c.id, "title": c.title, "kind": KIND_WORDS.get(part, "post"), "archived": c.archived_at is not None})
    return out


def status(scope: Scope, bc_id: int, ai_ready: bool = True) -> dict:
    """The latest attempt at this service's posts: which step it is on, how far along, why it waits or stopped, and
    what it made. `state` is none | working | done | failed."""
    jobs = plan_jobs(scope, bc_id)
    if not jobs:
        return {"state": "none"}
    j = jobs[-1]
    step = STEP[j.kind]
    base = {"step": step, "steps": 2 if any(x.kind == "transcribe" for x in jobs[-2:]) else 1, "job_id": j.id,
            "attempts": j.attempts, "max_attempts": j.max_attempts, "updated_at": as_utc(j.updated_at).isoformat()}
    if j.status == "queued":
        return {**base, "state": "working", "phase": "waiting", "progress": 0.0, "why": _why_waiting(scope, j, ai_ready),
                "error": j.error if j.attempts else None}
    if j.status == "leased":
        default = "Listening to the recording" if j.kind == "transcribe" else "Writing with the AI"
        return {**base, "state": "working", "phase": "running", "progress": j.progress or 0.0,
                "stage": j.stage or default, "worker": j.worker, "error": j.error if j.attempts > 1 else None}
    if j.status in ("failed", "canceled"):
        return {**base, "state": "failed", "error": j.error or ("Cancelled" if j.status == "canceled" else "It stopped without a reason")}
    r = j.result or {}
    if j.kind == "transcribe":  # the transcript is done but no drafts job followed it
        return {**base, "state": "failed", "error": r.get("plan_stopped") or "The transcript is ready, but the drafts weren't started"}
    made = _made(scope, r.get("content_ids") or [])
    notes = []
    if "clips" in (r.get("parts") or []) and not r.get("clips"):
        notes.append("No clip passed the checks (10 to 90 seconds, words really said in the recording)")
    if "quotes" in (r.get("parts") or []) and not r.get("quotes"):
        notes.append("No quote passed the checks (5 to 40 words, said word for word in the message)")
    art = str(r.get("article") or "")
    if art.startswith(("held:", "not written:")):
        notes.append("Study notes " + art.replace("held:", "held back:", 1))
    return {**base, "state": "done", "made": made, "notes": notes, "finished_at": as_utc(j.updated_at).isoformat()}
