"""Sends what the calendar says is due. The same contracts as the production hub's post publisher:

  * an entry is claimed with a conditional UPDATE, so it starts sending once, and only while the exact
    revision it points at is still approved;
  * each channel gets one Delivery (its receipt); one channel failing never stops the others;
  * an entry that missed its time by more than `late_hold_s` is held for a person, never sent late;
  * a delivery that was mid-send when the server stopped becomes "unknown": a person checks the channel and
    marks it sent or sends it again. Nothing is posted twice on its own;
  * the text sent is the approved revision's text, exactly (its own version for a platform when it has one).
"""

from __future__ import annotations

import dataclasses
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings
from .crypto import SecretBox
from .models import (title_of, 
    Approval, Broadcast, CalendarEntry, Channel, ContentItem, Delivery, MediaItem, Revision, now,
)
from .platforms import OutItem, PostProvider, ProviderError, registry
from .scope import Scope
from .storage import media_path, public_media_url

log = logging.getLogger("urpostcore.publisher")
FINAL = {"sent", "skipped", "unknown"}  # a rerun leaves these alone


def for_channel(item: OutItem, rev: Revision, ch: Channel | None) -> OutItem:
    """The approved revision's own words for this platform (``data.versions``), else its main text."""
    versions = rev.data.get("versions") if isinstance(rev.data, dict) else None
    words = versions.get(ch.provider) if ch is not None and isinstance(versions, dict) else None
    return dataclasses.replace(item, text=words) if isinstance(words, str) and words.strip() else item


class Publisher:
    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        box: SecretBox,
        providers: dict[str, PostProvider] | None = None,
        retry_delays_s: tuple[float, ...] = (5, 20),
        clock: Callable[[], datetime] = now,
    ) -> None:
        self.settings, self.sf, self.box = settings, session_factory, box
        self.providers = providers if providers is not None else registry()
        self.retry_delays_s, self.clock = retry_delays_s, clock
        self._threads: dict[int, threading.Thread] = {}
        self._stop = threading.Event()

    # ---- the clock ------------------------------------------------------------------------------
    def tick(self) -> dict[str, int]:
        t = self.clock()
        held = started = 0
        with self.sf() as db:
            due = db.scalars(
                select(CalendarEntry).where(
                    CalendarEntry.status == "scheduled", CalendarEntry.scheduled_at <= t,
                    ~exists().where(Broadcast.entry_id == CalendarEntry.id),  # live broadcasts have their own clock
                )
            ).all()
            ids = [(e.id, e.org_id, e.scheduled_at) for e in due]
        for entry_id, org_id, at in ids:
            at = at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at
            if (t - at).total_seconds() > self.settings.late_hold_s:
                held += self._hold(entry_id, org_id)
            elif self.start(entry_id):
                started += 1
        return {"held": held, "started": started}

    def _hold(self, entry_id: int, org_id: int) -> int:
        with self.sf() as db:
            r = db.execute(
                update(CalendarEntry).where(CalendarEntry.id == entry_id, CalendarEntry.status == "scheduled")
                .values(status="held", note="Missed its time by more than 2 hours, so it was not sent. Pick a new time.")
                .execution_options(synchronize_session=False)
            )
            if r.rowcount == 1:
                Scope(db, org_id).audit("calendar.held", str(entry_id))
            db.commit()
            return r.rowcount

    def start(self, entry_id: int, retry: bool = False) -> bool:
        allowed = ["partial", "failed"] if retry else ["scheduled"]
        with self.sf() as db:
            claimed = db.execute(
                update(CalendarEntry)
                .where(
                    CalendarEntry.id == entry_id,
                    CalendarEntry.status.in_(allowed),
                    exists().where(Approval.revision_id == CalendarEntry.revision_id),
                    ~exists().where(Broadcast.entry_id == CalendarEntry.id),
                )
                .values(status="publishing", note=None, acknowledged_at=None)
                .execution_options(synchronize_session=False)
            )
            db.commit()
            if claimed.rowcount != 1:
                return False
        self._launch(entry_id)
        return True

    def _launch(self, entry_id: int, only_channel: int | None = None) -> None:
        """Called only after a durable claim. A per-channel decision cannot expand into a bulk retry."""
        t = threading.Thread(target=self._run, args=(entry_id, only_channel), name=f"urpost-entry-{entry_id}", daemon=True)
        self._threads[entry_id] = t
        t.start()

    def wait(self, entry_id: int, timeout: float = 30) -> None:
        t = self._threads.get(entry_id)
        if t:
            t.join(timeout)

    # ---- sending --------------------------------------------------------------------------------
    def _item(self, scope: Scope, content: ContentItem, rev: Revision, privacy: str = "public") -> tuple[OutItem, str | None]:
        item = OutItem(title=title_of(content, rev), text=rev.body, privacy=privacy)
        mid = rev.media_id or content.media_id  # a revision's own file (a rendered clip) is what was approved
        media = scope.get(MediaItem, mid) if mid else None
        kind = None
        if media is not None:
            kind = {"image": "image", "recording": "video", "clip": "video"}.get(media.kind)
            if kind:
                item.media_kind, item.media_path = kind, media_path(self.settings.media_dir, media)
                item.media_mime, item.media_filename = media.content_type, media.filename
                item.media_url = public_media_url(self.settings.public_url, self.box, media)
        thumb = scope.get(MediaItem, rev.thumbnail_id) if rev.thumbnail_id else None
        if thumb is not None:
            item.thumbnail_path, item.thumbnail_mime = media_path(self.settings.media_dir, thumb), thumb.content_type
        link = rev.data.get("link") if isinstance(rev.data, dict) else None
        item.link = link if isinstance(link, str) else None
        return item, kind

    def _run(self, entry_id: int, only_channel: int | None = None) -> None:
        with self.sf() as db:
            try:
                entry = db.get(CalendarEntry, entry_id)
                scope = Scope(db, entry.org_id)
                rev, content = db.get(Revision, entry.revision_id), db.get(ContentItem, entry.content_id)
                existing = {d.channel_id: d for d in scope.all(Delivery, Delivery.entry_id == entry.id)}
                from .creative import blocked
                from .service_source import raw_blocked
                files = [mid for mid in (rev.media_id or content.media_id, rev.thumbnail_id) if mid]
                item, media = self._item(scope, content, rev, entry.privacy or "public")
                for cid in list(entry.destinations or []):
                    if only_channel is not None and cid != only_channel:
                        continue
                    d = existing.get(cid)
                    if d and d.status in FINAL:
                        continue
                    if d is None:
                        d = scope.add(Delivery(entry_id=entry.id, channel_id=cid, revision_id=rev.id))
                    # Earlier destinations may have taken minutes to send. Recheck before each release.
                    if blocked(scope, self.settings, content.id, rev) or any(raw_blocked(scope, scope.get(MediaItem, mid), self.settings) for mid in files):
                        d.status, d.error = "failed", "This source has protected sections. Choose a cleared video before publishing."
                        db.commit()
                        continue
                    ch = scope.get(Channel, cid)
                    specific = dataclasses.replace(for_channel(item, rev, ch))
                    if ch and ch.provider == "wordpress":
                        from .website import prepare
                        try:
                            prepare(scope, self.settings, entry, ch, specific)
                        except ProviderError as exc:
                            d.status, d.error = "failed", str(exc)
                            scope.audit("delivery.failed", f"{d.entry_id}:{d.channel_id}")
                            db.commit()
                            continue
                    self._deliver(db, scope, d, ch, specific, media)
                self._finish(db, entry)
            except Exception:
                log.exception("publishing run crashed")
                db.rollback()
                entry = db.get(CalendarEntry, entry_id)
                if entry and entry.status == "publishing":
                    self._finish(db, entry)

    def _deliver(self, db: Session, scope: Scope, d: Delivery, ch: Channel | None, item: OutItem, media: str | None) -> None:
        prov = self.providers.get(ch.provider) if ch else None
        problem = None
        if ch is None or prov is None:
            problem = "This channel was removed or can't take posts"
        elif prov.cannot(media):
            d.status, d.error = "skipped", f"{ch.name} {prov.cannot(media)}"
            db.commit()
            return
        elif prov.needs_login and ch.status != "connected":
            problem = f"Check {ch.name}'s login first (Channels, Check login). Nothing was sent."
        elif prov.max_chars and len(item.text) > prov.max_chars:
            problem = f"Too long for {ch.name}: {len(item.text)} of {prov.max_chars} characters"
        if problem:
            d.status, d.error = "failed", problem
            db.commit()
            return
        d.status, d.attempts, d.error = "sending", (d.attempts or 0) + 1, None
        db.commit()  # the "sending" row is the proof a send began; a restart turns it into "unknown"
        secrets = self.box.open(ch.sealed)
        result: dict[str, Any] | None = None
        error = None
        for attempt in range(len(self.retry_delays_s) + 1):
            try:
                result = prov.send(ch, secrets, item)
                break
            except ProviderError as e:
                error = str(e)
                if not e.retryable or attempt == len(self.retry_delays_s):
                    break
                time.sleep(self.retry_delays_s[attempt])
            except Exception as e:  # an adapter bug must still leave a receipt
                log.exception("delivery failed")
                error = f"Unexpected error: {e}"
                break
        if result is not None:
            if item.website:
                item.website["save"](external_id=result["external_id"])
            d.status, d.external_id, d.url, d.sent_at = "sent", result.get("external_id"), result.get("url"), self.clock()
            d.detail = {"text": item.text[:5000]} | ({"thumbnail": result["thumbnail"]} if result.get("thumbnail") else {})
            if result.get("website"):
                d.detail = {**d.detail, "website": result["website"]}
        else:
            d.status, d.error = "failed", (error or "Failed")[:2000]
        scope.audit("delivery." + d.status, f"{d.entry_id}:{d.channel_id}")
        db.commit()

    def _finish(self, db: Session, entry: CalendarEntry) -> None:
        ds = db.scalars(select(Delivery).where(Delivery.entry_id == entry.id)).all()
        # A crash can leave a started send with no result, or later destinations without a receipt.
        for d in ds:
            if d.status == "sending":
                d.status, d.error = "unknown", "Check the channel before deciding whether to send again."
        sent = [d for d in ds if d.status == "sent"]
        bad = [d for d in ds if d.status in {"failed", "unknown"}]
        missing = set(entry.destinations or []) - {d.channel_id for d in ds}
        if any(d.status == "unknown" for d in ds):
            entry.status = "partial" if sent else "failed"
            entry.note = "Check the unconfirmed channels before sending again."
        elif sent and not bad and not missing:
            entry.status, entry.note = "published", None
        elif sent:
            count = len(bad) + len(missing)
            entry.status, entry.note = "partial", f"{count} channel{'s' if count != 1 else ''} didn't get it"
        elif not ds or all(d.status == "skipped" for d in ds):
            entry.status, entry.note = "failed", "Nothing was sent: no channel could take it"
        else:
            entry.status = "failed"
            entry.note = next((d.error for d in bad if d.error), "Nothing was sent")
        db.commit()

    # ---- after a restart, and a person's decisions -----------------------------------------------
    def recover_after_restart(self) -> int:
        with self.sf() as db:
            n = 0
            for d in db.scalars(select(Delivery).where(Delivery.status == "sending")):
                ch = db.get(Channel, d.channel_id)
                d.status = "unknown"
                d.error = (f"The server stopped while sending to {ch.name if ch else 'this channel'}. Check whether it "
                           "appeared there, then mark it sent or send it again.")
                Scope(db, d.org_id).audit("delivery.unknown", f"{d.entry_id}:{d.channel_id}")
                n += 1
            for entry in db.scalars(select(CalendarEntry).where(CalendarEntry.status == "publishing")):
                self._finish(db, entry)
            db.commit()
            return n

    def resolve(self, scope: Scope, entry_id: int, channel_id: int, decision: str) -> str:
        """For a delivery nobody could confirm: 'sent' records it; 'resend' tries that channel again."""
        entry = scope.get(CalendarEntry, entry_id)
        if not entry:
            raise ValueError("No such entry")
        scope.lock_content(entry.content_id)
        scope.db.expire_all()
        entry = scope.get(CalendarEntry, entry_id)
        d = scope.one(Delivery, Delivery.entry_id == entry_id, Delivery.channel_id == channel_id)
        if (not entry or entry.status not in {"failed", "partial"} or channel_id not in (entry.destinations or [])
                or scope.one(Broadcast, Broadcast.entry_id == entry_id) or not d or d.status not in {"unknown", "failed"}
                or d.revision_id != entry.revision_id or not scope.one(Approval, Approval.revision_id == entry.revision_id)):
            raise ValueError("Nothing to decide for this channel. Refresh the receipt.")
        if decision == "sent":
            d.status, d.error, d.sent_at = "sent", None, d.sent_at or self.clock()
            d.detail = {**(d.detail or {}), "marked_by": scope.actor_id}
            scope.audit("delivery.marked_sent", f"{entry_id}:{channel_id}")
            if entry.status in {"partial", "failed"}:
                self._finish(scope.db, entry)
            return "sent"
        if decision == "resend":
            d.status, d.error = "failed", None
            entry.status, entry.note, entry.acknowledged_at = "publishing", None, None
            scope.audit("delivery.resend", f"{entry_id}:{channel_id}")
            scope.db.commit()
            self._launch(entry_id, only_channel=channel_id)
            return "resend"
        raise ValueError("Choose sent or resend")

    # ---- background loop ------------------------------------------------------------------------
    def run_forever(self) -> None:
        self.recover_after_restart()
        while not self._stop.wait(self.settings.publish_tick_s):
            try:
                self.tick()
            except Exception:
                log.exception("publisher tick failed")

    def stop(self) -> None:
        self._stop.set()
