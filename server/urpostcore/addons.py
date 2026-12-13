"""The add-on contract: typed jobs, an event log, and tokens that can read and draft but never approve.

An add-on is a separate process. It never opens the core database or files; it asks this API for jobs and
media and hands back derived files and draft revisions. Turning one off (revoking its token) cannot touch
a broadcast: jobs are only queued work, and nothing in the publisher or the broadcaster waits on them.
"""

from __future__ import annotations

import hashlib
import os
import secrets
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .models import AddonSetting, AddonToken, Event, Job, MediaItem, as_utc, now
from .scope import Scope

LEASE_S = 120  # a worker must heartbeat inside this, or the job goes back to the queue
TOKEN_PREFIX = "upa_"

# Work that needs little CPU. Everything else waits while a broadcast is on air or about to start, because the
# VPS has one CPU and a live push must never be starved. (A job already running keeps going at low priority.)
LIGHT_KINDS = frozenset({"draft", "proofread"})  # never "clip": rendering video is the heaviest work there is
YIELD_MIN = 20

# When a job of the first kind succeeds, the second is queued for the same subject (only if an add-on takes it).
# Empty on purpose: add-ons only work when a person asks (a transcript, then drafts for the items they choose).
FOLLOW_UPS: dict[str, str] = {}

# What the AI drafts job can write: the video's title and description, clip captions, the website post, quote posts (a line
# said in the message; the app makes its picture) and a midweek reminder for the next service.
DRAFT_PARTS = ("video", "clips", "post", "quotes", "reminder")


@dataclass(frozen=True)
class Bundled:
    """An add-on that ships with this server, in its own container (compose.yaml)."""

    slug: str
    name: str
    blurb: str
    kinds: tuple[str, ...]
    scopes: tuple[str, ...]
    settings: tuple[str, ...] = field(default=())
    settings_from: str | None = None  # reads another included add-on's settings (the same AI key, entered once)


BUNDLED = {
    b.slug: b for b in (
        Bundled("transcripts", "Transcripts", "Writes a transcript and captions for every recording.",
                ("transcribe",), ("jobs.work", "media.read", "media.attach")),
        Bundled("ai-drafts", "AI drafts", "When a transcript is ready, drafts titles, a description and clip captions for you to approve.",
                ("draft",), ("jobs.work", "media.read", "drafts.create"), settings=("provider", "model", "base_url", "api_key")),
        Bundled("clips", "Clips", "Cuts a clip draft's moment from the recording as a vertical or square video, with captions.",
                ("clip",), ("jobs.work", "media.read", "media.attach", "drafts.create")),
        Bundled("cinematic", "Cinematic Bible study",
                "Re-makes a recorded study as a calm motion-graphics video: scripture on screen as it is read, key lines and "
                "study notes picked by your AI (the AI drafts key), your colours. Comes back as a draft for you to approve.",
                ("cinematic", "proofread"), ("jobs.work", "media.read", "media.attach", "drafts.create"), settings_from="ai-drafts"),
    )
}


AI_BUNDLE = "ai-drafts"


def _ai_complete(d: dict) -> bool:
    return bool(d.get("provider") and d.get("model") and d.get("api_key"))


def ai_settings(scope: Scope, box, cfg) -> dict:
    """The AI the drafts (and the cinematic add-on) write with: the key saved in Add-ons › AI drafts, else the one saved
    for Ask urPost (Settings › AI providers › Writing, which itself falls back to URPOST_AI_* in private.env), so one key entered
    anywhere is enough. `source` says which: "addon", "ask" or "none" (nothing usable yet)."""
    row = scope.one(AddonSetting, AddonSetting.bundle == AI_BUNDLE)
    own = box.open(row.sealed) if row else {}
    if _ai_complete(own):
        return {**own, "source": "addon"}
    from . import askai

    ask = askai.load(cfg, scope.db, box, scope.org_id)
    provider = ask.get("provider") or "anthropic"
    model = ask.get("model") or askai.DEFAULTS.get(provider, {}).get("model") or ""
    base = (ask.get("base_url") or "") if provider == "compatible" else ""
    if ask.get("api_key") and model and (provider != "compatible" or base):
        return {"provider": provider, "model": model, "base_url": base, "api_key": ask["api_key"], "source": "ask"}
    return {**own, "source": "none"}


def ai_ready(scope: Scope, box, cfg) -> bool:
    return ai_settings(scope, box, cfg)["source"] != "none"


def settings_slug(token: AddonToken) -> str | None:
    """Whose saved settings (its AI key, say) this key may read: the included add-on it belongs to, or, for a key made
    by hand for the same job (AI drafts running on another computer), the included add-on that takes those kinds."""
    if token.bundle:
        b = BUNDLED.get(token.bundle)
        return (b.settings_from or b.slug) if b else token.bundle
    kinds = set(token.kinds or [])
    return next(((b.settings_from or b.slug) for b in BUNDLED.values() if (b.settings or b.settings_from) and kinds & set(b.kinds)), None)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def find_token(db: Session, raw: str) -> AddonToken | None:
    """The one place a token is looked up without an organization: it is how the organization is learned."""
    return db.query(AddonToken).filter_by(token_hash=token_hash(raw)).first()


def emit(scope: Scope, name: str, /, **subject) -> None:
    scope.add(Event(kind=name, subject=subject))


def enqueue(scope: Scope, kind: str, subject: dict, payload: dict | None = None, max_attempts: int = 3) -> Job:
    return scope.add(Job(kind=kind, subject=subject, payload=payload or {}, max_attempts=max_attempts, created_by=scope.actor_id))


def registered_kinds(scope: Scope) -> set[str]:
    """Job kinds some live (not revoked) add-on has said it takes."""
    return {k for t in scope.all(AddonToken, AddonToken.revoked_at.is_(None)) for k in (t.kinds or [])}


QUIET_JOB_MIN = 30    # work has been waiting this long...
QUIET_TOKEN_MIN = 10  # ...and nothing that takes it has asked for a job in this long: it is probably off


def quiet_kinds(scope: Scope) -> dict[str, int]:
    """Job kinds with work waiting that no add-on is collecting: {kind: minutes the oldest job has waited}.
    An add-on that is merely busy, or sitting out a broadcast, still asks for jobs, so it is not quiet."""
    t = now()
    waiting: dict[str, int] = {}
    for j in scope.all(Job, Job.status == "queued"):
        if (j.not_before is None or as_utc(j.not_before) <= t) and t - as_utc(j.created_at) >= timedelta(minutes=QUIET_JOB_MIN):
            waiting[j.kind] = max(waiting.get(j.kind, 0), int((t - as_utc(j.created_at)).total_seconds() // 60))
    tokens = scope.all(AddonToken, AddonToken.revoked_at.is_(None))
    out = {}
    for kind, minutes in waiting.items():
        takers = [x for x in tokens if kind in (x.kinds or [])]
        if takers and not any(x.last_used_at and t - as_utc(x.last_used_at) < timedelta(minutes=QUIET_TOKEN_MIN) for x in takers):
            out[kind] = minutes
    return out


def _backoff(attempts: int) -> int:
    return min(600, 30 * 2 ** max(0, attempts - 1))


def _silent(j: Job) -> str:
    """Why an expired lease ended, in words a person can use (what the add-on last said it was doing, and for how long it was quiet)."""
    where = f" while it was {j.stage[:1].lower() + j.stage[1:]}" if j.stage else ""
    who = f"{j.worker} " if j.worker else "The add-on "
    return f"{who}stopped answering{where} (no sign of life for {LEASE_S} seconds)."


def requeue_expired(scope: Scope) -> int:
    n = 0
    for j in scope.all(Job, Job.status == "leased"):
        if j.lease_until is None or as_utc(j.lease_until) >= now():
            continue
        if j.attempts >= j.max_attempts:
            j.status, j.error = "failed", f"{_silent(j)} The last of {j.max_attempts} tries."
            emit(scope, "job.failed", job_id=j.id, job_kind=j.kind, **j.subject)
        else:
            j.status, j.lease_owner, j.lease_until = "queued", None, None
            j.error = _silent(j)
            j.not_before = now() + timedelta(seconds=_backoff(j.attempts))
        j.stage = None
        j.updated_at = now()
        n += 1
    return n


def broadcast_near(db: Session) -> str | None:
    """Why heavy work should wait, or None. Asked of the whole server: the CPU is shared by every organization."""
    from .healthcheck import quiet_reason

    return quiet_reason(db, now(), YIELD_MIN)


SEEN_RECENTLY_S = 180  # an add-on that is running asks for work every few seconds


def _local(scope: Scope, at) -> str:  # noqa: ANN001
    from .series import org_tz

    tz = org_tz(scope.db, scope.org_id)
    here, today = at.astimezone(tz), now().astimezone(tz).date()
    clock = here.strftime("%I:%M %p").lstrip("0")
    if here.date() == today:
        return clock
    return f"{here.strftime('%a')} {clock}"


def yield_words(scope: Scope) -> str | None:
    """Why heavy work is held right now, in words a person can use, or None when it isn't."""
    from .healthcheck import busy

    if not broadcast_near(scope.db):  # the same question lease() asks
        return None
    found = busy(scope.db, now(), YIELD_MIN)
    _, what, at = found or ("", "on_air", None)
    if what == "feed":
        return "Waiting while a feed comes in from the streambox, so its recording gets the computer to itself"
    if what == "starts" and at is not None and at > now():
        return (f"Waiting for the service at {_local(scope, at)} to finish: heavy work pauses from {YIELD_MIN} minutes "
                "before a service until it is over, so the broadcast keeps the computer to itself")
    return "Waiting until the live service is over, so the broadcast keeps the computer to itself"


def held(scope: Scope, j: Job) -> bool:
    """Whether a queued job is held only by the app's own rules, which an owner or admin may override with "Start now":
    the wait before a retry, or heavy work pausing for a service. (A missing add-on or a file on the NAS can't be skipped.)"""
    if j.status != "queued" or j.forced_at is not None:
        return False
    if j.not_before is not None and as_utc(j.not_before) > now():
        return True
    return j.kind not in LIGHT_KINDS and bool(broadcast_near(scope.db))


def force(scope: Scope, j: Job) -> None:
    j.forced_at, j.forced_by, j.not_before, j.updated_at = now(), scope.actor_id, None, now()


def why_waiting(scope: Scope, j: Job, ai_ready: bool | None = None) -> str:
    """Why a queued job hasn't started, in plain words, so nothing ever just sits at "queued" with no reason."""
    t = now()
    if j.not_before is not None and as_utc(j.not_before) > t:
        return f"Waiting until {_local(scope, as_utc(j.not_before))} before trying again"
    takers = [x for x in scope.all(AddonToken, AddonToken.revoked_at.is_(None)) if j.kind in (x.kinds or [])]
    if not takers:
        return "No add-on that does this is turned on. Turn it on in Settings › Add-ons"
    if j.kind == "draft" and ai_ready is False:
        return "Waiting for an AI key. Add one in Settings › Add-ons › AI drafts, or in Settings › AI providers › Writing"
    seen = [as_utc(x.last_used_at) for x in takers if x.last_used_at]
    if not seen:
        return "The add-on hasn't started yet. If this stays, check that it is running"
    if (t - max(seen)).total_seconds() > SEEN_RECENTLY_S:
        return "The add-on hasn't asked for work recently. It may be stopped"
    if j.forced_at is not None:
        ahead = sum(1 for o in scope.all(Job, Job.kind == j.kind, Job.status == "leased"))
        return ("Started now by an admin; it goes next, after the one being made" if ahead
                else "Started now by an admin; the add-on picks it up in a moment")
    if j.kind not in LIGHT_KINDS:
        held = yield_words(scope)
        if held:
            return held
    m = scope.get(MediaItem, j.subject.get("media_id") or j.subject.get("recording_id") or 0)
    if j.kind not in ("offload", "restore") and m is not None and m.offloaded_at:
        return "Its file is being brought back from the NAS first"
    ahead = sum(1 for o in scope.all(Job, Job.kind == j.kind, Job.status.in_(("queued", "leased"))) if o.id < j.id)
    return f"In line behind {ahead} other job{'s' if ahead != 1 else ''}" if ahead else "Starting in a moment"


def lease(scope: Scope, token: AddonToken, kinds: list[str] | None = None) -> Job | None:
    """The oldest queued job this token takes. The claim is a conditional UPDATE, so two workers never get one."""
    requeue_expired(scope)
    allowed = set(token.kinds or [])
    if kinds:
        allowed &= set(kinds)
    if not allowed:
        return None
    hold = bool(allowed - LIGHT_KINDS) and bool(broadcast_near(scope.db))
    t = now()
    queued = scope.all(Job, Job.status == "queued", Job.kind.in_(allowed), order_by=Job.id)
    # A job an admin started now goes first, past the service hold and any wait before a retry.
    for j in sorted(queued, key=lambda x: (x.forced_at is None, x.id)):
        if j.forced_at is None:
            if j.not_before and as_utc(j.not_before) > t:
                continue
            if hold and j.kind not in LIGHT_KINDS:
                continue
        if j.kind not in ("offload", "restore") and _on_the_nas(scope, j):
            continue  # its file is on the NAS: it is being brought back, and the job is handed out once it is here
        won = scope.db.execute(
            update(Job).where(Job.id == j.id, Job.status == "queued").values(
                status="leased", lease_owner=token.id, lease_until=t + timedelta(seconds=LEASE_S),
                attempts=Job.attempts + 1, updated_at=t, progress=0.0, stage="Starting", worker=token.name)
        ).rowcount
        if won:
            scope.db.refresh(j)
            return j
    return None


def _on_the_nas(scope: Scope, job: Job) -> bool:
    from . import offload  # offload imports this module

    m = scope.get(MediaItem, job.subject.get("media_id") or job.subject.get("recording_id") or 0)
    if m is None or not m.offloaded_at:
        return False
    offload.request_restore(scope, m)
    return True


def owned(scope: Scope, token: AddonToken, job_id: int) -> Job | None:
    j = scope.get(Job, job_id)
    return j if j and j.status == "leased" and j.lease_owner == token.id else None


def heartbeat(job: Job, progress: float | None = None, stage: str | None = None, worker: str | None = None) -> None:
    job.lease_until = now() + timedelta(seconds=LEASE_S)
    if progress is not None:
        job.progress = max(0.0, min(1.0, progress))
    if stage:
        job.stage = stage[:200]
    if worker:
        job.worker = worker[:120]
    job.updated_at = now()


def complete(scope: Scope, job: Job, result: dict) -> None:
    job.status, job.result, job.progress, job.lease_until, job.updated_at = "succeeded", result, 1.0, None, now()
    emit(scope, "job.succeeded", job_id=job.id, job_kind=job.kind, **job.subject)
    if job.kind in FOLLOW_UPS:
        queue_if_taken(scope, FOLLOW_UPS[job.kind], dict(job.subject), {"after_job": job.id, **(result or {})})
    if (job.payload or {}).get("plan_broadcast_id"):  # work a schedule's post plan asked for: see postplan.py
        from . import postplan

        postplan.after_job(scope, job, result or {})
    if job.kind == "transcribe" and (job.payload or {}).get("cinematic_content_id"):  # on the way to a cinematic version
        from . import cinematic

        cinematic.after_transcript(scope, job, result or {})


def fail(scope: Scope, job: Job, error: str, retry: bool = True) -> None:
    job.error, job.lease_until, job.updated_at = error[:1000], None, now()
    job.stage = None
    if retry and job.attempts < job.max_attempts:
        job.status, job.lease_owner = "queued", None
        job.not_before = now() + timedelta(seconds=_backoff(job.attempts))
    else:
        job.status = "failed"
        emit(scope, "job.failed", job_id=job.id, job_kind=job.kind, **job.subject)


def queue_if_taken(scope: Scope, kind: str, subject: dict, payload: dict | None = None) -> Job | None:
    """Queues work only when a live add-on takes this kind and the same work isn't already open. No add-on, no job."""
    if kind not in registered_kinds(scope):
        return None
    for j in scope.all(Job, Job.kind == kind, Job.status.in_(("queued", "leased"))):
        if j.subject == subject:
            return None
    return enqueue(scope, kind, subject, payload)


# ---- Included add-ons: the key goes to the add-on through a file in its own volume, never through a person ----
def key_file(keys_dir: Path | None, slug: str) -> Path | None:
    """Where this server hands an included add-on its key, or None when that add-on isn't installed here."""
    if keys_dir is None or slug not in BUNDLED or not (keys_dir / slug).is_dir():
        return None
    return keys_dir / slug / "token"


def bundle_token(scope: Scope, slug: str) -> AddonToken | None:
    return scope.one(AddonToken, AddonToken.bundle == slug, AddonToken.revoked_at.is_(None))


def used_elsewhere(db: Session, org_id: int, slug: str) -> bool:
    """One copy of an included add-on serves one organization; another organization connects its own by hand."""
    q = select(AddonToken.id).where(AddonToken.bundle == slug, AddonToken.revoked_at.is_(None), AddonToken.org_id != org_id)
    return db.scalars(q.limit(1)).first() is not None


def turn_on(scope: Scope, keys_dir: Path | None, slug: str, user_id: int | None) -> AddonToken:
    """A fresh key for the included add-on, written where only it can read it. An older key stops working."""
    b, path = BUNDLED[slug], key_file(keys_dir, slug)
    assert path is not None
    old = bundle_token(scope, slug)
    if old:
        old.revoked_at = now()
    raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
    t = scope.add(AddonToken(name=b.name, token_hash=token_hash(raw), scopes=list(b.scopes), kinds=list(b.kinds),
                             bundle=slug, created_by=user_id))
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(raw)
    os.replace(tmp, path)
    return t


def forget_key(keys_dir: Path | None, slug: str | None) -> None:
    path = key_file(keys_dir, slug) if slug else None
    if path is not None:
        path.unlink(missing_ok=True)
