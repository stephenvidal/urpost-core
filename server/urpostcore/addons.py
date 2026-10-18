"""The add-on contract: typed jobs, an event log, and tokens that can read and draft but never approve.

An add-on is a separate process. It never opens the core database or files; it asks this API for jobs and
media and hands back derived files and draft revisions. Turning one off (revoking its token) cannot touch
a broadcast: jobs are only queued work, and nothing in the publisher or the broadcaster waits on them.
"""

from __future__ import annotations

import hashlib
from datetime import timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session

from .models import AddonToken, Event, Job, as_utc, now
from .scope import Scope

LEASE_S = 120  # a worker must heartbeat inside this, or the job goes back to the queue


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


def _backoff(attempts: int) -> int:
    return min(600, 30 * 2 ** max(0, attempts - 1))


def requeue_expired(scope: Scope) -> int:
    n = 0
    for j in scope.all(Job, Job.status == "leased"):
        if j.lease_until is None or as_utc(j.lease_until) >= now():
            continue
        if j.attempts >= j.max_attempts:
            j.status, j.error = "failed", "The add-on stopped answering"
            emit(scope, "job.failed", job_id=j.id, job_kind=j.kind, **j.subject)
        else:
            j.status, j.lease_owner, j.lease_until = "queued", None, None
            j.not_before = now() + timedelta(seconds=_backoff(j.attempts))
        j.updated_at = now()
        n += 1
    return n


def lease(scope: Scope, token: AddonToken, kinds: list[str] | None = None) -> Job | None:
    """The oldest queued job this token takes. The claim is a conditional UPDATE, so two workers never get one."""
    requeue_expired(scope)
    allowed = set(token.kinds or [])
    if kinds:
        allowed &= set(kinds)
    if not allowed:
        return None
    t = now()
    for j in scope.all(Job, Job.status == "queued", Job.kind.in_(allowed), order_by=Job.id):
        if j.not_before and as_utc(j.not_before) > t:
            continue
        won = scope.db.execute(
            update(Job).where(Job.id == j.id, Job.status == "queued").values(
                status="leased", lease_owner=token.id, lease_until=t + timedelta(seconds=LEASE_S),
                attempts=Job.attempts + 1, updated_at=t)
        ).rowcount
        if won:
            scope.db.refresh(j)
            return j
    return None


def owned(scope: Scope, token: AddonToken, job_id: int) -> Job | None:
    j = scope.get(Job, job_id)
    return j if j and j.status == "leased" and j.lease_owner == token.id else None


def heartbeat(job: Job, progress: float | None = None) -> None:
    job.lease_until = now() + timedelta(seconds=LEASE_S)
    if progress is not None:
        job.progress = max(0.0, min(1.0, progress))
    job.updated_at = now()


def complete(scope: Scope, job: Job, result: dict) -> None:
    job.status, job.result, job.progress, job.lease_until, job.updated_at = "succeeded", result, 1.0, None, now()
    emit(scope, "job.succeeded", job_id=job.id, job_kind=job.kind, **job.subject)


def fail(scope: Scope, job: Job, error: str, retry: bool = True) -> None:
    job.error, job.lease_until, job.updated_at = error[:1000], None, now()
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
