"""Runs broadcasts: prime platform events, push the recording to every destination
with ``ffmpeg -re -c copy``, then close every event. Contracts carried over from the publisher
that ran live:

  * a bc is claimed with a conditional UPDATE, so it can only ever start once;
  * each destination is its own ffmpeg process: one failing never stops the others;
  * the push timeout is the recording's length + 300 s, so a long service is never cut off;
  * every destination is closed out even if its push failed, and a receipt is always written;
  * the channel identity is checked before going live (fail closed);
  * completed slots are final: nothing ever broadcasts a finished service again.

Keeping a broadcast on air (learned from the drops of Oct 6, 2026):

  * the service has one clock. Every destination plays the recording at the point the clock
    says, so one that drops and comes back, or joins late, stays in step and ends on time;
  * a push that drops reconnects for the whole service, with backoff. Repeated failed
    connections move to the platform's next ingest address (YouTube: secure, plain, backup),
    then ask the platform to set the event up again;
  * a destination that couldn't start is retried every RETRY_START_S and joins in progress;
  * ffmpeg reports its position (-progress). A push that stops advancing, falls far behind the
    clock, or keeps running after the recording ended is restarted or stopped;
  * the platform is asked whether video is arriving; "no" twice in a row restarts the push;
  * a restart mid-broadcast picks the service up at the right point, never from the start;
  * drops, recoveries and late joins are events (so they reach Telegram), and the receipt says
    how long each destination was off air.
"""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session, sessionmaker

from .. import addons, airs, blackout, program
from ..config import Settings
from ..crypto import SecretBox
from ..models import (title_of, 
    Approval, Broadcast, BroadcastDestination, CalendarEntry, Channel, ContentItem, Delivery, MediaItem, Revision, as_utc, now as utcnow,
)
from ..platforms import ProviderError
from ..platforms.http import mask_stream_urls
from ..scope import Scope
from ..storage import media_path
from .providers import BroadcastCtx, Provider
from .tools import find_tool, probe_duration

log = logging.getLogger("urpostcore.broadcast")
TIMEOUT_MARGIN_S = 300
FALLBACK_TIMEOUT_S = 6 * 3600
RESUME_TAIL_S = 30      # a push that drops this close to the end just ends (scaled down for short recordings)
QUICK_FAIL_S = 15       # a push that dies this soon after starting counts as a failed connection
ROTATE_AFTER = 2        # failed connections in a row before trying the next ingest address
RECOVER_AFTER = 3       # ... before asking the platform to set the event up again
RETRY_START_S = 20      # a destination that couldn't start is retried this often
STALL_S = 25            # ffmpeg reporting no progress for this long: restart the push
LAG_RESYNC_S = 60       # a push this far behind the service clock restarts at the right point
OVERRUN_S = 20          # a push still running this long after the recording ended is stopped
HEALTH_S = 30           # how often the platform is asked whether video is arriving
LIVE_WRITE_S = 10       # how often each destination's live health is saved for the app
OFF_AIR_OK_S = 60       # up to this much time off air in total still counts as a clean broadcast
ALERT_GAP_S = 120       # at most one "dropped" alert per destination in this window
RECONNECT_BASE_S = 2.0  # first reconnect after a drop; doubles for failed connections, up to 15 s
RESUME_MIN_LEFT_S = 60  # after a restart, pick the service up only if at least this much is left
JOIN_LATE_S = 10        # a destination starting later than this joins at the clock instead of the beginning
OPEN = {"scheduled", "priming", "primed"}
SEALED_KEYS = {"target", "stream_key", "stream_url", "stream_id", "alt_urls"}


def _push_cmd(ffmpeg: str, media: Path, prov: Provider, target: str, offset: float = 0.0,
              progress: Path | None = None) -> list[str]:
    seek = ["-ss", f"{offset:.1f}"] if offset > 0 else []
    prog = ["-progress", str(progress), "-stats_period", "2"] if progress else []
    # A running order (intro, service, closing; program.py) is an ffconcat list: the pieces play back to back, copied.
    fmt = ["-f", "concat", "-safe", "0"] if media.suffix == ".ffconcat" else []
    return [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", *prog, "-re", *seek, *fmt, "-i", str(media), "-c", "copy",
            *prov.output_args(target)]


def _read_progress(path: Path | None) -> float | None:
    """The newest position (seconds) ffmpeg wrote to its -progress file, if any."""
    if path is None:
        return None
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 2048))
            tail = f.read().decode(errors="replace")
    except OSError:
        return None
    for line in reversed(tail.splitlines()):
        key, _, value = line.partition("=")
        if key in {"out_time_us", "out_time_ms"} and value.strip().lstrip("-").isdigit():
            return max(0.0, int(value.strip()) / 1_000_000)  # both are microseconds
    return None


def _clock(seconds: float) -> str:
    s = int(max(0, seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


@dataclass
class _Push:
    dest_id: int
    channel: Channel
    provider: Provider
    secrets: dict[str, Any]
    state: dict[str, Any]
    proc: subprocess.Popen | None = None
    log_path: Path | None = None
    log_file: Any = None
    events: list[dict[str, Any]] = field(default_factory=list)
    phase: str = "pending"  # pending (not started yet) | up | down (waiting to reconnect) | done | failed
    targets: list[str] = field(default_factory=list)
    target_idx: int = 0
    run_no: int = 0
    offset: float = 0.0  # where in the recording the current ffmpeg started
    started: float = 0.0  # time.monotonic() when it started
    out_time: float = 0.0  # position ffmpeg last reported, relative to offset
    progress_at: float = 0.0  # when that position last moved
    progress_path: Path | None = None
    end_seen: float | None = None
    next_try: float = 0.0
    quick_fails: int = 0
    drops: int = 0
    off_since: float | None = None  # when the current outage began (None: on air)
    off_air_s: float = 0.0
    alerted: bool = False
    last_alert: float = -1e9
    last_error: str = ""
    identity_ok: bool = False
    resume: bool = False  # picking up after a restart: never from the beginning
    after_thread: threading.Thread | None = None
    after_at: float = -1e9
    health_bad: int = 0
    health_at: float = -1e9
    health_thread: threading.Thread | None = None
    backup_of: "_Push | None" = None  # set on a backup feed: the main feed it shadows
    backup: "_Push | None" = None  # set on a main feed that has a backup
    outages: list[tuple[float, float]] = field(default_factory=list)  # (video stopped, push relaunched)
    person_stopped: bool = False  # a person stopped this destination from the control room (time stopped is not "off air")
    stopped_at_s: float | None = None  # service clock position when it was stopped

    @property
    def is_off(self) -> bool:
        """Off air right now. Finishing at the end of the recording is not being off air."""
        if self.phase == "done":
            return False
        return self.phase != "up" or self.off_since is not None

    def outages_until(self, now: float) -> list[tuple[float, float]]:
        """Every outage so far, the current one included."""
        if self.off_since is None:
            return list(self.outages)
        end = self.started if (self.phase == "up" and self.started > self.off_since) else now
        return [*self.outages, (self.off_since, end)]


    def media_pos(self, now: float) -> float:
        return self.offset + (self.out_time if self.out_time > 0 else max(0.0, now - self.started))

    def note(self, event: str, **data: Any) -> None:
        self.events.append({"event": event, **data, "at": utcnow().isoformat()})


def overlap_s(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    """Seconds when both feeds were off air at once: what viewers lost with a backup feed running."""
    return sum(max(0.0, min(e1, e2) - max(s1, s2)) for s1, e1 in a for s2, e2 in b)

SOUND_EXT = ("mp3", "m4a", "aac", "wav", "flac", "ogg", "oga", "opus", "wma")


class Broadcaster:
    def __init__(self, settings: Settings, session_factory: sessionmaker[Session], box: SecretBox,
                 providers: dict[str, Provider] | None = None, clock: Callable[[], datetime] = utcnow) -> None:
        from .providers import registry

        self.settings, self.sf, self.box, self.clock = settings, session_factory, box, clock
        self.providers = providers if providers is not None else registry()
        self._threads: dict[int, threading.Thread] = {}
        self._stops: dict[int, threading.Event] = {}
        self._commands: dict[int, list[tuple[str, int, str]]] = {}  # control-room asks, taken up by the running loop
        self._lock = threading.Lock()
        self._checking: set[int] = set()
        self._stop = threading.Event()

    # ---- Which entries are live broadcasts ------------------------------------------------------
    @staticmethod
    def sound_only(m: MediaItem | None) -> bool:
        """A recording with no picture (a study recorded as audio). It can't be pushed live as it is; it airs as its
        cinematic version once that revision is approved."""
        return m is not None and ((m.content_type or "").startswith("audio/") or m.filename.lower().rsplit(".", 1)[-1] in SOUND_EXT)

    def live_media(self, db: Session, content: ContentItem | None, rev: Revision | None = None) -> MediaItem | None:
        """A broadcast item with a recording in the library goes out live; without one it is only a post. A revision
        with its own recording (a cinematic version of the service) airs that exact file once it is the approved one."""
        if content is None or content.kind != "broadcast" or not content.media_id:
            return None
        if rev is not None and rev.media_id and rev.media_id != content.media_id:
            own = db.get(MediaItem, rev.media_id)
            if own is not None and own.kind == "recording":
                return own
        m = db.get(MediaItem, content.media_id)
        return m if m is not None and m.kind == "recording" else None

    def sync_entry(self, scope: Scope, entry: CalendarEntry) -> Broadcast | None:
        """Keeps a live entry's Broadcast in step with the entry when it is scheduled or changed. A completed
        broadcast is final and is never touched; its entry can't be changed anyway."""
        db = scope.db
        content = db.get(ContentItem, entry.content_id)
        m = self.live_media(db, content, db.get(Revision, entry.revision_id) if entry.revision_id else None)
        if m is None:
            return None
        bc = scope.one(Broadcast, Broadcast.entry_id == entry.id)
        if bc is None:
            bc = scope.add(Broadcast(entry_id=entry.id, revision_id=entry.revision_id, media_id=m.id, publish_at=entry.scheduled_at))
        elif bc.status in OPEN | {"canceled"}:
            changed = as_utc(bc.publish_at) != as_utc(entry.scheduled_at) or bc.revision_id != entry.revision_id
            if bc.status in {"primed", "priming"} and (changed or entry.status == "cancelled"):
                self.cancel_destinations(db, bc)  # the event was made for the old time, text or is not wanted
            self._drop_unwanted(db, bc, entry)
            if bc.media_id != m.id:
                bc.duration_s = None  # another file (the cinematic version, or back to the recording): measure it again
            bc.revision_id, bc.media_id, bc.publish_at = entry.revision_id, m.id, entry.scheduled_at
            if entry.status == "cancelled":
                bc.status = "canceled"
            elif bc.status in {"canceled", "primed", "priming"}:
                bc.status = "scheduled"
        if bc.duration_s is None:
            bc.duration_s = probe_duration(find_tool("ffprobe", self.settings.ffprobe), media_path(self.settings.media_dir, m))
        return bc

    # ---- The clock ------------------------------------------------------------------------------
    def tick(self) -> dict[str, int]:
        from . import preflight

        t = self.clock()
        stats = {"primed": 0, "started": 0, "missed": 0}
        with self.sf() as db:
            rows = [(b.id, b.org_id, b.status, as_utc(b.publish_at), b.revision_id, b.entry_id)
                    for b in db.scalars(select(Broadcast).where(Broadcast.status.in_(OPEN)).order_by(Broadcast.publish_at))]
        for bid, org_id, status, at, rev_id, entry_id in rows:
            late = (t - at).total_seconds()
            if late > self.settings.start_grace_s:
                stats["missed"] += self._needs_person(bid, "The start time passed before the broadcast could go live. Choose what to do.")
            elif late >= -2:
                with self.sf() as db:
                    ready = self._readiness(db, bid)
                if ready is None:
                    stats["started"] += int(self.start(bid))
                else:
                    stats["missed"] += self._needs_person(bid, ready)
            elif status == "scheduled" and -late <= self.settings.prime_lead_s:
                stats["primed"] += int(self.prime(bid))
            elif status == "primed":
                with self.sf() as db:
                    stage = preflight.due_stage(db.get(Broadcast, bid), t)
                if stage:
                    self.preflight(bid, stage)
        return stats

    def _readiness(self, db: Session, bid: int) -> str | None:
        """Why this broadcast can't go live right now, or None when it can."""
        bc = db.get(Broadcast, bid)
        if not db.scalars(select(Approval).where(Approval.revision_id == bc.revision_id)).first():
            return "The text this broadcast was scheduled with is no longer approved."
        m = db.get(MediaItem, bc.media_id)
        if m is None or not media_path(self.settings.media_dir, m).is_file():
            return "The recording is missing from the library."
        if not bc.duration_s:
            return "The recording's length couldn't be read."
        return None

    def _needs_person(self, bid: int, why: str) -> int:
        """Nothing ever goes live late on its own: the entry is held for a person, who picks a new time."""
        with self.sf() as db:
            bc = db.get(Broadcast, bid)
            claimed = db.execute(update(Broadcast).where(Broadcast.id == bid, Broadcast.status.in_(OPEN))
                                 .values(status="canceled", note=why)).rowcount == 1
            if claimed:
                self.cancel_destinations(db, bc)
                db.execute(update(CalendarEntry).where(CalendarEntry.id == bc.entry_id, CalendarEntry.status == "scheduled")
                           .values(status="held", note=why))
                self._emit(db, bc, "broadcast.held", {"why": why})
            db.commit()
            return int(claimed)

    def run_forever(self) -> None:
        self.recover_after_restart()
        while not self._stop.wait(self.settings.publish_tick_s):
            try:
                self.tick()
            except Exception:
                log.exception("broadcast tick failed")

    def stop_clock(self) -> None:
        self._stop.set()

    # ---- Public API -----------------------------------------------------------------------------
    def running(self, bid: int) -> bool:
        t = self._threads.get(bid)
        return bool(t and t.is_alive())

    def prime(self, bid: int) -> bool:
        with self.sf() as db:
            claimed = db.execute(update(Broadcast).where(Broadcast.id == bid, Broadcast.status == "scheduled")
                                 .values(status="priming")).rowcount == 1
            db.commit()
        if claimed:
            self._spawn(bid, self._prime)
        return claimed

    def start(self, bid: int) -> bool:
        """Claim the broadcast and go live. It starts once: the claim is a conditional UPDATE, and only while the
        exact revision it was scheduled with is still approved. False if it was already started or isn't startable."""
        with self.sf() as db:
            claimed = db.execute(
                update(Broadcast)
                .where(Broadcast.id == bid, Broadcast.status.in_(["scheduled", "priming", "primed", "recovery_required"]),
                       exists().where(Approval.revision_id == Broadcast.revision_id))
                .values(status="starting", started_at=self.clock())
            ).rowcount == 1
            if claimed:
                bc = db.get(Broadcast, bid)
                db.execute(update(CalendarEntry).where(CalendarEntry.id == bc.entry_id).values(status="publishing", note=None))
                self._emit(db, bc, "broadcast.status", {"status": "starting"})
            db.commit()
        if claimed:
            self._stops[bid] = threading.Event()
            self._spawn(bid, self._run)
        return claimed

    def preflight(self, bid: int, stage: str) -> bool:
        """Run the pre-flight checks in the background. False if they're already running for this broadcast."""
        from . import preflight

        with self._lock:
            if bid in self._checking or self.running(bid):
                return False
            self._checking.add(bid)

        def work() -> None:
            try:
                preflight.run(self, bid, stage)
            except Exception:
                log.exception("pre-flight %s for broadcast %s crashed", stage, bid)
            finally:
                with self._lock:
                    self._checking.discard(bid)
        threading.Thread(target=work, name=f"checks-{bid}", daemon=True).start()
        return True

    def checking(self, bid: int) -> bool:
        return bid in self._checking

    def wait(self, bid: int, timeout: float = 60) -> None:
        t = self._threads.get(bid)
        if t:
            t.join(timeout)

    def stop(self, bid: int) -> bool:
        ev = self._stops.get(bid)
        if ev is None or not self.running(bid):
            return False
        ev.set()
        return True

    def control(self, bid: int, channel_id: int, action: str) -> bool:
        """The control room's stop and rejoin for one destination. Queued for the running loop, which owns the pushes."""
        if action not in {"stop", "rejoin"} or not self.running(bid) or bid not in self._stops:
            return False
        with self._lock:
            self._commands.setdefault(bid, []).append((action, channel_id, utcnow().isoformat()))
        return True

    def _apply_commands(self, db, bid: int, pushes: list[_Push], now: float, pos: float, ctx: BroadcastCtx) -> None:
        with self._lock:
            todo = self._commands.pop(bid, [])
        for action, channel_id, _ in todo:
            p = next((x for x in pushes if x.backup_of is None and x.channel.id == channel_id), None)
            if p is None:
                continue
            if action == "stop" and p.phase in {"up", "down", "pending"}:
                if p.off_since is not None:  # whatever outage there was ends here; the time stopped is the person's choice
                    p.off_air_s += now - p.off_since
                    p.outages.append((p.off_since, now))
                    p.off_since = None
                self._kill(p)
                if p.backup is not None:
                    self._kill(p.backup)
                    p.backup.phase = "done"
                p.phase, p.person_stopped, p.stopped_at_s = "stopped", True, round(pos)
                p.note("stopped_by_person", at_s=round(pos))
                self._dest_event(db, p, "stopped", f"Stopped by a person at {_clock(pos)}. The other destinations keep going.")
            elif action == "rejoin" and p.phase == "stopped":
                p.phase, p.next_try, p.quick_fails, p.person_stopped = ("down" if p.run_no else "pending"), 0.0, 0, False
                if p.backup is not None:
                    p.backup.phase, p.backup.next_try = "down", 0.0
                p.note("rejoined_by_person", at_s=round(pos))
                self._dest_event(db, p, "rejoined", f"Rejoining at the service clock ({_clock(pos)}).")
        if todo:
            self._write_live(db, pushes, now, pos)

    def recover_after_restart(self) -> int:
        """A broadcast that was running when the server stopped picks up at the point the service has reached
        (never from the start). One that's closing out, or would already be over, waits for a person.
        Returns how many need a person."""
        resume: list[int] = []
        with self.sf() as db:
            n = 0
            for bc in db.scalars(select(Broadcast).where(Broadcast.status.in_(["starting", "live", "finalizing"]))):
                elapsed = (self.clock() - as_utc(bc.started_at)).total_seconds() if bc.started_at else None
                left = (bc.duration_s - elapsed) if (bc.duration_s and elapsed is not None) else None
                if bc.status in {"starting", "live"} and left is not None and left > RESUME_MIN_LEFT_S:
                    bc.note = f"The server restarted during this broadcast and picked it up at {_clock(elapsed)}."
                    self._emit(db, bc, "broadcast.status", {"status": bc.status, "resumed": True})
                    resume.append(bc.id)
                    continue
                self._to_recovery(db, bc, "The server restarted during this broadcast. Check each destination, then close it.")
                n += 1
            for bc in db.scalars(select(Broadcast).where(Broadcast.status == "priming")):
                bc.status = "scheduled"
            db.commit()
        for bid in resume:
            self._stops[bid] = threading.Event()
            self._spawn(bid, self._run)
        return n

    def _to_recovery(self, db: Session, bc: Broadcast, note: str) -> None:
        bc.status, bc.note = "recovery_required", note
        db.execute(update(CalendarEntry).where(CalendarEntry.id == bc.entry_id).values(status="failed", note=note))
        self._emit(db, bc, "broadcast.status", {"status": bc.status})

    def cancel_destinations(self, db: Session, bc: Broadcast) -> None:
        """Remove primed platform events for a broadcast that changed, moved or was held."""
        for d in db.scalars(select(BroadcastDestination).where(BroadcastDestination.broadcast_id == bc.id)):
            ch = db.get(Channel, d.channel_id)
            prov = self.providers.get(ch.provider) if ch else None
            if not (ch and prov and d.status == "primed"):
                continue
            try:
                prov.cancel(ch, self.box.open(ch.sealed), self._state(d))
            except Exception as e:  # leaving an unused event behind is untidy, not dangerous
                log.warning("couldn't remove primed event on %s: %s", ch.name, e)
            d.status, d.external_id, d.watch_url, d.sealed, d.detail = "pending", None, None, "", {}

    def _drop_unwanted(self, db: Session, bc: Broadcast, entry: CalendarEntry) -> None:
        """A channel taken off a broadcast that hasn't started: its primed event is removed and it is forgotten."""
        keep = set(entry.destinations or [])
        for d in db.scalars(select(BroadcastDestination).where(BroadcastDestination.broadcast_id == bc.id)):
            if d.channel_id in keep:
                continue
            ch = db.get(Channel, d.channel_id)
            prov = self.providers.get(ch.provider) if ch else None
            if ch and prov and d.status == "primed":
                try:
                    prov.cancel(ch, self.box.open(ch.sealed), self._state(d))
                except Exception as e:  # leaving an unused event behind is untidy, not dangerous
                    log.warning("couldn't remove primed event on %s: %s", ch.name, e)
            db.delete(d)
        db.flush()

    def close(self, bid: int, actor: int | None = None) -> bool:
        """A person closes a broadcast that needs recovery: end every event, mark it completed."""
        with self.sf() as db:
            bc = db.get(Broadcast, bid)
            if bc is None or bc.status != "recovery_required":
                return False
            ctx = self._ctx(db, bc)
            for d in db.scalars(select(BroadcastDestination).where(BroadcastDestination.broadcast_id == bc.id)):
                ch = db.get(Channel, d.channel_id)
                prov = self.providers.get(ch.provider) if ch else None
                if ch and prov and d.status in {"live", "primed", "retrying", "reconnecting"}:
                    try:
                        prov.finish(ch, self.box.open(ch.sealed), self._state(d), ctx)
                        d.status = "ended"
                    except Exception as e:
                        d.error = f"Couldn't close: {e}"[:500]
            bc.status, bc.ended_at, bc.note = "completed", self.clock(), "Closed by hand after recovery"
            self._emit(db, bc, "broadcast.status", {"status": "completed", "closed_by": actor})
            self._record_deliveries(db, bc, closed_by_hand=True)
            db.commit()
        return True

    # ---- Internals ------------------------------------------------------------------------------
    def _emit(self, db: Session, bc: Broadcast, kind: str, data: dict[str, Any]) -> None:
        Scope(db, bc.org_id).audit(kind, str(bc.id), **data)

    def _state(self, d: BroadcastDestination) -> dict[str, Any]:
        return {**(d.detail or {}), **self.box.open(d.sealed), "external_id": d.external_id}

    def _spawn(self, bid: int, target) -> None:
        t = threading.Thread(target=self._guard, args=(bid, target), name=f"broadcast-{bid}", daemon=True)
        with self._lock:
            self._threads[bid] = t
        t.start()

    def _guard(self, bid: int, target) -> None:
        try:
            target(bid)
        except Exception:
            log.exception("broadcast %s crashed", bid)
            with self.sf() as db:
                bc = db.get(Broadcast, bid)
                if bc and bc.status not in {"completed", "canceled"}:
                    self._to_recovery(db, bc, "Something went wrong while broadcasting. Check each destination, then close it.")
                    db.commit()

    def _ctx(self, db: Session, bc: Broadcast) -> BroadcastCtx:
        rev = db.get(Revision, bc.revision_id)
        content = db.get(ContentItem, rev.content_id)
        thumb = db.get(MediaItem, rev.thumbnail_id) if rev.thumbnail_id else None
        thumb = thumb if thumb is not None and thumb.org_id == bc.org_id else None
        return BroadcastCtx(ref=str(bc.id), title=title_of(content, rev) or "Broadcast", description=(rev.body or "").strip(),
                            publish_at=as_utc(bc.publish_at), privacy=bc.privacy, duration_s=bc.duration_s,
                            media_root=self.settings.media_dir,
                            thumbnail_path=media_path(self.settings.media_dir, thumb) if thumb else None,
                            thumbnail_mime=thumb.content_type if thumb else None)

    def _destinations(self, db: Session, bc: Broadcast) -> list[BroadcastDestination]:
        entry = db.get(CalendarEntry, bc.entry_id)
        have = {d.channel_id: d for d in db.scalars(select(BroadcastDestination).where(BroadcastDestination.broadcast_id == bc.id))}
        for cid in entry.destinations or []:
            if cid not in have and db.get(Channel, cid):
                have[cid] = BroadcastDestination(org_id=bc.org_id, broadcast_id=bc.id, channel_id=cid)
                db.add(have[cid])
        db.flush()
        return list(have.values())

    def _guard_identity(self, ch: Channel, prov: Provider, secrets: dict[str, Any]) -> None:
        if ch.provider in {"test", "rtmp"}:
            return
        found = prov.check(ch, secrets)
        if ch.external_id and str(found.get("external_id")) != str(ch.external_id):
            raise ProviderError(f"Refusing to publish: this login now points at {found.get('external_name') or 'a different account'}, "
                                f"not {ch.external_name}. Reconnect the channel.", retryable=False)

    def _prime(self, bid: int) -> None:
        with self.sf() as db:
            bc = db.get(Broadcast, bid)
            if bc is None or bc.status != "priming":
                return
            ctx = self._ctx(db, bc)
            for d in self._destinations(db, bc):
                ch = db.get(Channel, d.channel_id)
                prov = self.providers.get(ch.provider) if ch else None
                if not (ch and prov) or not prov.primes_early or d.status == "primed":
                    continue
                secrets = self.box.open(ch.sealed)
                try:
                    self._guard_identity(ch, prov, secrets)
                    res = prov.prime(ch, secrets, ctx)
                    if res:
                        d.status, d.external_id, d.watch_url, d.error = "primed", res.get("external_id"), res.get("watch_url"), None
                        d.sealed = self.box.seal(res.get("secret") or {})
                        d.detail = {k: v for k, v in res.items() if k not in {"secret", "external_id", "watch_url"}}
                except Exception as e:
                    d.error = f"Couldn't set up the event yet: {e}"[:500]  # go-live tries again
                    log.warning("prime %s on %s failed: %s", bid, ch.name, e)
            bc = db.get(Broadcast, bid)
            if bc.status == "priming":
                bc.status = "primed"
                self._emit(db, bc, "broadcast.status", {"status": "primed"})
            db.commit()
        try:
            self.prepare(bid)  # the intro and closing, made to match this recording, well before it starts
        except Exception:
            log.exception("preparing the intro/closing for broadcast %s failed", bid)

    # ---- Going live and staying live -------------------------------------------------
    def _run(self, bid: int) -> None:
        stop = self._stops[bid]
        ffmpeg = find_tool("ffmpeg", self.settings.ffmpeg)
        db = self.sf()
        pushes: list[_Push] = []
        try:
            bc = db.get(Broadcast, bid)
            resuming = bc.status == "live"
            recording = db.get(MediaItem, bc.media_id)
            logs = self.settings.data_dir / "tmp" / "broadcast-logs" / str(bc.id)
            logs.mkdir(parents=True, exist_ok=True)
            # The running order (intro, the service, closing) is fixed now and kept on the receipt, so a restart
            # mid-service plays the same one.
            order = (bc.receipt or {}).get("program") if resuming else self._air_order(db, bc, recording)
            if order and not resuming:
                bc.duration_s = order["total"] or bc.duration_s
            media = self._input(order, recording, logs)
            ctx = self._ctx(db, bc)
            if not (ffmpeg and media.is_file()):
                raise RuntimeError("ffmpeg or the recording is missing on the server")
            timeout = int(ctx.duration_s) + TIMEOUT_MARGIN_S if ctx.duration_s else FALLBACK_TIMEOUT_S
            # One clock for the whole service: on a resume it continues from when the bc started.
            elapsed = (self.clock() - as_utc(bc.started_at)).total_seconds() if (resuming and bc.started_at) else 0.0
            t0 = time.monotonic() - elapsed
            deadline = t0 + timeout

            for d in self._destinations(db, bc):
                ch = db.get(Channel, d.channel_id)
                prov = self.providers.get(ch.provider) if ch else None
                if ch is None or prov is None:
                    continue
                p = _Push(d.id, ch, prov, self.box.open(ch.sealed), self._state(d))
                p.log_path = logs / f"{d.id}.log"
                p.log_file = open(p.log_path, "ab")
                if resuming:
                    p.resume = True
                    p.off_since = time.monotonic()  # off air since the server went down; counted from now
                    p.state.pop("went_live", None)  # the platform step checks where the event stands
                pushes.append(p)
                self._try_start(db, p, ctx, ffmpeg, media, time.monotonic() - t0)

            bc = db.get(Broadcast, bid)
            if not resuming:
                bc.receipt = {"timeout_s": timeout, "duration_s": ctx.duration_s, "started_at": utcnow().isoformat(),
                              **({"program": order} if order else {})}
            bc.status = "live" if any(p.phase == "up" for p in pushes) else ("starting" if any(p.phase == "pending" for p in pushes) else "failed")
            self._emit(db, bc, "broadcast.status", {"status": bc.status})
            db.commit()
            if not any(p.phase in {"up", "pending"} for p in pushes):
                self._finish(db, bid, pushes, ctx, reason="No destination could start")
                return

            reason = "finished"
            last_write = -1e9
            while True:
                if stop.wait(1.0):
                    reason = "stopped by a person"
                    break
                now = time.monotonic()
                if now > deadline:
                    reason = f"timed out after {timeout}s"
                    break
                self._apply_commands(db, bid, pushes, now, now - t0, ctx)
                for p in list(pushes):
                    self._supervise(db, p, ctx, ffmpeg, media, now, now - t0)
                if self.settings.youtube_backup_feed:
                    self._start_backups(pushes, ffmpeg, media, now - t0, logs)
                if now - last_write >= LIVE_WRITE_S:
                    last_write = now
                    self._write_live(db, pushes, now, now - t0)
                bc = db.get(Broadcast, bid)
                if bc.status == "starting" and any(p.phase == "up" for p in pushes):
                    bc.status = "live"
                    self._emit(db, bc, "broadcast.status", {"status": "live"})
                    db.commit()
                if all(p.phase in {"done", "failed"} for p in pushes):
                    break
            for p in pushes:
                self._kill(p)
            self._finish(db, bid, pushes, ctx, reason, time.monotonic() - t0)
        finally:
            for p in pushes:
                self._kill(p)
            db.close()
            self._stops.pop(bid, None)
            self._commands.pop(bid, None)

    # ---- Intro and closing (program.py) -------------------------------------------------------------
    def _program(self, db: Session, bc: Broadcast, recording: MediaItem, build: bool = False, air: bool = False) -> dict:
        rev = db.get(Revision, bc.revision_id)
        content = db.get(ContentItem, rev.content_id) if rev else None
        return program.plan(db, self.settings, bc.org_id, content, rev, recording, build=build, air=air)

    def _air_order(self, db: Session, bc: Broadcast, recording: MediaItem | None) -> dict | None:
        """The running order that goes out now: only pieces already prepared (nothing is encoded at go-live time).
        None plays the recording as it is, which is also what happens if anything here goes wrong."""
        if recording is None:
            return None
        try:
            pl = self._program(db, bc, recording, air=True)
        except Exception:
            log.exception("running order for broadcast %s couldn't be worked out; playing the recording as it is", bc.id)
            # Never show what a person blacked out: without a running order those stretches are cut out instead.
            try:
                rev = db.get(Revision, bc.revision_id)
                content = db.get(ContentItem, rev.content_id) if rev else None
                dflt = program.get_settings(db, bc.org_id)["intro_default"]
                v = airs.of(content, rev, dflt)
                rows = airs.on_air(db, bc.org_id, content, rev, dflt)
                start = (v["start_s"] or 0.0) if (v["intro"] or dflt) == "own" else 0.0
            except Exception:
                log.exception("what airs for broadcast %s couldn't be read either", bc.id)
                return None
            path = media_path(self.settings.media_dir, recording)
            return blackout.cut_only(rows, recording, path, probe_duration(find_tool("ffprobe", self.settings.ffprobe), path),
                                     start=start, end=v["end_s"])
        return None if pl["plain"] and not pl["notes"] else program.for_receipt(pl)

    def _input(self, order: dict | None, recording: MediaItem | None, logs: Path) -> Path:
        plain = media_path(self.settings.media_dir, recording) if recording is not None else logs / "missing"
        parts = (order or {}).get("parts") or []
        if len(parts) <= 1 and not any(p.get("inpoint") or p.get("outpoint") for p in parts):
            return plain
        # A blackout piece that went missing is cut out (never replaced by the picture it hid).
        parts = [p for p in parts if p.get("role") != "blackout" or (p.get("file") and Path(p["file"]).is_file())]
        if not all(Path(p["file"]).is_file() for p in parts):
            log.warning("a piece of the running order is missing; playing the recording as it is")
            if any(p.get("outpoint") for p in parts):
                return program.concat_file(logs, [p for p in parts if p.get("role") in {"main", "blackout"}])
            return plain
        return program.concat_file(logs, parts)

    def prepare(self, bid: int) -> dict | None:
        """Makes the intro and closing files this broadcast needs (cached), so they are ready before it starts."""
        with self.sf() as db:
            bc = db.get(Broadcast, bid)
            if bc is None or bc.status not in OPEN:
                return None
            rec = db.get(MediaItem, bc.media_id)
            return self._program(db, bc, rec, build=True) if rec is not None else None

    def prepare_soon(self, bids: list[int]) -> None:
        """Prepares in the background (after a change in Settings or on a service), never blocking the request."""
        if not bids:
            return

        def work() -> None:
            for bid in bids:
                try:
                    self.prepare(bid)
                except Exception:
                    log.exception("preparing the intro/closing for broadcast %s failed", bid)

        threading.Thread(target=work, name="program-prepare", daemon=True).start()

    def _start_backups(self, pushes: list[_Push], ffmpeg: str, media: Path, pos: float, logs: Path) -> None:
        """A parallel second feed to the platform's backup ingest (same clock, own reconnects).
        It never talks to the platform: the main feed owns the event, its status and the alerts."""
        for p in list(pushes):
            if p.backup_of is not None or p.backup is not None or p.phase != "up":
                continue
            urls = p.provider.backup_targets(p.state)
            if not urls:
                continue
            b = _Push(p.dest_id, p.channel, p.provider, p.secrets, p.state, backup_of=p)
            b.targets = urls
            b.log_path = logs / f"{p.dest_id}.backup.log"
            b.log_file = open(b.log_path, "ab")
            p.backup = b
            # From now on the main feed rotates only among the main addresses; the backup ones belong to b.
            p.targets = [t for t in p.targets if t not in urls] or p.targets
            p.target_idx = 0
            pushes.append(b)
            self._launch(b, ffmpeg, media, pos)
            p.note("backup_started", at_s=round(pos))

    def _tail(self, ctx: BroadcastCtx) -> float:
        return min(RESUME_TAIL_S, (ctx.duration_s or 0) * 0.1)

    def _try_start(self, db, p: _Push, ctx: BroadcastCtx, ffmpeg: str, media: Path, pos: float) -> bool:
        """Set the destination's event up and start pushing at the service's current position."""
        d = db.get(BroadcastDestination, p.dest_id)
        try:
            if not p.identity_ok:
                self._guard_identity(p.channel, p.provider, p.secrets)
                p.identity_ok = True
            res = p.provider.go_live(p.channel, p.secrets, p.state, ctx)
        except Exception as e:
            p.last_error = mask_stream_urls(str(e))[:500]
            retryable = getattr(e, "retryable", True)
            first = d.status not in {"retrying", "failed"}
            d.status, d.error = ("retrying" if retryable else "failed"), p.last_error
            p.phase = "pending" if retryable else "failed"
            p.next_try = time.monotonic() + RETRY_START_S
            p.note("start_failed", error=p.last_error, retrying=retryable)
            if first or not retryable:
                self._dest_event(db, p, "retrying" if retryable else "failed",
                                 f"Couldn't start: {p.last_error.rstrip('.')}." + (" Trying again every 20 seconds." if retryable else ""))
            log.warning("go-live on %s failed (%s): %s", p.channel.name, "retrying" if retryable else "giving up", e)
            db.commit()
            return False
        self._adopt(d, p, res)
        p.targets = p.provider.targets(p.state, res["target"]) or [res["target"]]
        p.target_idx = 0
        joined_late = p.resume or pos > max(JOIN_LATE_S, self._tail(ctx))
        p.resume = False
        if p.off_since is None and joined_late:
            p.off_since = time.monotonic() - pos  # off air since the service began
        self._launch(p, ffmpeg, media, pos if joined_late else 0.0)
        d.status, d.started_at, d.error = "live", d.started_at or utcnow(), None
        if joined_late:
            p.note("joined", at_s=round(pos))
        db.commit()
        self._after_start(p, ctx)
        return True

    def _adopt(self, d: BroadcastDestination, p: _Push, res: dict[str, Any]) -> None:
        p.state.update({k: v for k, v in res.items() if k != "secret"})
        p.state.update(res.get("secret") or {})
        d.external_id = res.get("external_id", d.external_id)
        d.watch_url = res.get("watch_url", d.watch_url)
        d.sealed = self.box.seal({k: v for k, v in p.state.items() if k in SEALED_KEYS})
        d.detail = {k: v for k, v in p.state.items() if k not in SEALED_KEYS}

    def _launch(self, p: _Push, ffmpeg: str, media: Path, at: float) -> None:
        p.run_no += 1
        if p.progress_path:
            p.progress_path.unlink(missing_ok=True)
        p.progress_path = p.log_path.with_name(f"{p.log_path.stem}.{p.run_no}.progress")
        p.offset = max(0.0, at)
        target = p.targets[p.target_idx % len(p.targets)]
        p.proc = subprocess.Popen(_push_cmd(ffmpeg, media, p.provider, target, p.offset, p.progress_path),
                                  stdout=subprocess.DEVNULL, stderr=p.log_file)
        now = time.monotonic()
        p.started = p.progress_at = now
        p.out_time, p.end_seen, p.health_bad = 0.0, None, 0
        p.phase = "up"
        if p.run_no > 1:
            p.note("reconnect", at_s=round(p.offset), via=p.target_idx % len(p.targets))

    @staticmethod
    def _kill(p: _Push) -> None:
        if p.proc and p.proc.poll() is None:
            p.proc.terminate()
            try:
                p.proc.wait(10)
            except subprocess.TimeoutExpired:
                p.proc.kill()

    def _supervise(self, db, p: _Push, ctx: BroadcastCtx, ffmpeg: str, media: Path, now: float, pos: float) -> None:
        end = ctx.duration_s
        tail = self._tail(ctx)
        over = bool(end) and pos >= end - tail  # the service has (nearly) reached the end of the recording

        if p.phase == "pending":
            if over:
                p.phase = "failed"
                self._dest_event(db, p, "failed", f"Never got on air: {p.last_error}")
            elif now >= p.next_try:
                self._try_start(db, p, ctx, ffmpeg, media, pos)
            return

        main = p.backup_of is None
        if p.phase == "down" and p.backup_of is not None and p.backup_of.phase == "stopped":
            return  # a backup feed waits while its main feed is stopped
        if p.phase == "down":
            if over:
                p.phase = "done"  # off air at the end; the outage counts in the receipt
                return
            if now < p.next_try:
                return
            if main and p.quick_fails and p.quick_fails % RECOVER_AFTER == 0:
                self._recover(db, p, ctx)
            self._launch(p, ffmpeg, media, max(0.0, pos - 2))  # overlap a little rather than skip
            if main:
                self._set_status(db, p, "live")
            return

        if p.phase == "stopped":
            if over:
                p.phase = "done"  # the service reached its end while this one was stopped
            return
        if p.phase != "up":
            return
        rc = p.proc.poll()  # before reading progress, so an exit's final position is in the file
        t = _read_progress(p.progress_path)
        if t is not None and t > p.out_time + 0.05:
            p.out_time, p.progress_at = t, now
        media_pos = p.media_pos(now)
        why = ""
        if rc is None:
            if end and media_pos >= end - 1.0:
                p.end_seen = p.end_seen or now
                if now - p.end_seen > OVERRUN_S:  # the recording is done but ffmpeg hasn't let go
                    self._kill(p)
                    p.note("overrun_stopped")
                    self._done(db, p, now)
                return
            if now - p.progress_at > STALL_S:
                why = f"no progress for {STALL_S}s"
            elif end and pos - media_pos > LAG_RESYNC_S:
                why = f"fell {round(pos - media_pos)}s behind"
            elif main and p.health_bad >= 2 and now - p.started > 60:
                why = f"{p.channel.name} stopped receiving video"
            if not why:
                if p.off_since is not None and now - p.started > QUICK_FAIL_S:
                    self._back_on_air(db, p, now)
                if main:
                    self._health(p, now)
                    if not p.state.get("went_live") and now - p.after_at > 30 and not (p.after_thread and p.after_thread.is_alive()):
                        self._after_start(p, ctx)
                return
            self._kill(p)
            rc = p.proc.returncode
        # ffmpeg exited (or was stopped above)
        if not why and ((rc == 0 and not end) or (end and media_pos >= end - max(tail, 1.0))):
            self._done(db, p, now)
            return
        quick = now - p.started < QUICK_FAIL_S
        p.quick_fails = p.quick_fails + 1 if quick else 0
        p.drops += 1
        p.last_error = why or self._log_tail(p) or f"ffmpeg exited with code {rc}"
        if quick and p.quick_fails % ROTATE_AFTER == 0 and len(p.targets) > 1:
            p.target_idx += 1
        p.note("dropped", at_s=round(media_pos), rc=rc, error=p.last_error[:200])
        new_outage = p.off_since is None
        if new_outage:  # video stopped when the push last made progress, not when we noticed
            p.off_since = min(now, p.progress_at) if p.progress_at else now
        p.phase = "down"
        p.next_try = now + min(15.0, RECONNECT_BASE_S * (2 ** min(p.quick_fails, 3)))
        if p.backup_of is None:
            self._set_status(db, p, "reconnecting")
            if new_outage and now - p.last_alert > ALERT_GAP_S:
                p.alerted, p.last_alert = True, now
                carried = p.backup is not None and not p.backup.is_off
                self._dest_event(db, p, "dropped", f"Dropped at {_clock(media_pos)}. Reconnecting automatically."
                                 + (" The backup feed is still on air." if carried else ""))
        log.warning("push to %s%s dropped at %ss (rc %s): %s", p.channel.name, " (backup feed)" if p.backup_of else "",
                    round(media_pos), rc, p.last_error[:200])

    def _done(self, db, p: _Push, now: float) -> None:
        if p.off_since is not None:
            p.off_air_s += now - p.off_since
            p.outages.append((p.off_since, now))
            p.off_since = None
        p.phase = "done"

    def _back_on_air(self, db, p: _Push, now: float) -> None:
        gap = p.started - p.off_since
        p.off_air_s += max(0.0, gap)
        p.outages.append((p.off_since, p.started))
        p.off_since = None
        p.quick_fails = 0
        p.note("back", off_air_s=round(gap))
        if p.alerted and p.backup_of is None:
            p.alerted = False
            self._dest_event(db, p, "back", f"Back on air after {_clock(gap)} off air.")

    def _write_live(self, db, pushes: list[_Push], now: float, pos: float) -> None:
        """Save each destination's health so far (drops, time off air, how far behind the clock)
        for the broadcast sheet. Display only: a failure here never touches the pushes."""
        try:
            for p in pushes:
                if p.backup_of is not None:
                    continue
                d = db.get(BroadcastDestination, p.dest_id)
                off = p.off_air_s + ((now - p.off_since) if p.off_since is not None else 0.0)
                up = p.phase == "up"
                live = {"phase": p.phase, "drops": p.drops, "off_air_s": round(off),
                        "position_s": round(p.media_pos(now)) if up else None,
                        "behind_s": max(0, round(pos - p.media_pos(now))) if up else None,
                        "at": utcnow().isoformat()}
                if p.backup is not None:
                    live["backup"] = {"phase": p.backup.phase, "drops": p.backup.drops}
                    live["viewer_off_air_s"] = round(overlap_s(p.outages_until(now), p.backup.outages_until(now)))
                d.detail = {**(d.detail or {}), "live": live}
            db.commit()
        except Exception:
            db.rollback()
            log.exception("couldn't save live health")

    def _set_status(self, db, p: _Push, status: str) -> None:
        d = db.get(BroadcastDestination, p.dest_id)
        if d.status != status:
            d.status = status
            if status == "live":
                d.error = None
            db.commit()

    def _dest_event(self, db, p: _Push, status: str, detail: str) -> None:
        d = db.get(BroadcastDestination, p.dest_id)
        self._emit(db, db.get(Broadcast, d.broadcast_id), "broadcast.destination",
                   {"status": status, "channel": p.channel.name, "detail": detail[:400]})
        db.commit()

    def _log_tail(self, p: _Push) -> str:
        try:
            p.log_file.flush()
            lines = [ln for ln in p.log_path.read_text(errors="replace").splitlines() if ln.strip()]
        except OSError:
            return ""
        return mask_stream_urls(" | ".join(lines[-3:]))[-300:]

    def _recover(self, db, p: _Push, ctx: BroadcastCtx) -> None:
        """Connections keep failing: ask the platform whether the event is still there, and set it up again if not."""
        try:
            res = p.provider.recover(p.channel, p.secrets, p.state, ctx)
        except Exception as e:
            p.note("recover_failed", error=str(e)[:200])
            return
        if not res or not res.get("target"):
            return
        d = db.get(BroadcastDestination, p.dest_id)
        p.state["went_live"] = False
        self._adopt(d, p, res)
        p.targets = p.provider.targets(p.state, res["target"]) or [res["target"]]
        p.target_idx = 0
        p.note("event_recreated", watch_url=res.get("watch_url"))
        if p.backup is not None:  # the backup feed follows the new event's stream key
            p.backup.targets = p.provider.backup_targets(p.state) or p.backup.targets
            p.targets = [t for t in p.targets if t not in p.backup.targets] or p.targets
            self._kill(p.backup)
        db.commit()
        self._dest_event(db, p, "recreated", f"Set up a new event on {p.channel.name}" + (f": {res['watch_url']}" if res.get("watch_url") else ""))
        self._after_start(p, ctx)

    def _after_start(self, p: _Push, ctx: BroadcastCtx) -> None:
        """Platform steps that need video flowing (YouTube's testing → live). Retried until they succeed."""
        if p.state.get("went_live") or (p.after_thread and p.after_thread.is_alive()):
            return
        p.after_at = time.monotonic()

        def work() -> None:
            try:
                p.provider.after_push_started(p.channel, p.secrets, p.state, ctx, lambda ev, data: p.note(ev, **data))
                p.state["went_live"] = True
            except Exception as e:
                p.note("after_start_error", error=str(e)[:300])
        p.after_thread = threading.Thread(target=work, daemon=True)
        p.after_thread.start()

    def _health(self, p: _Push, now: float) -> None:
        """Ask the platform (in the background) whether video is arriving."""
        if not p.state.get("went_live") or (p.health_thread and p.health_thread.is_alive()):
            return
        if now - p.health_at < HEALTH_S:
            return
        p.health_at = now

        def work() -> None:
            try:
                receiving = p.provider.health(p.channel, p.secrets, p.state)
            except Exception:
                return  # can't tell; don't act on it
            if receiving is False:
                p.health_bad += 1
                p.note("platform_not_receiving", count=p.health_bad)
            elif receiving is True:
                p.health_bad = 0
        p.health_thread = threading.Thread(target=work, daemon=True)
        p.health_thread.start()

    def _finish(self, db, bid: int, pushes: list[_Push], ctx: BroadcastCtx, reason: str, service_s: float | None = None) -> None:
        bc = db.get(Broadcast, bid)
        bc.status = "finalizing"
        self._emit(db, bc, "broadcast.status", {"status": "finalizing"})
        db.commit()
        now = time.monotonic()
        outcomes: dict[str, Any] = {}
        for b in (x for x in pushes if x.backup_of is not None):
            if b.log_file:
                b.log_file.close()
            if b.progress_path:
                b.progress_path.unlink(missing_ok=True)
        for p in (x for x in pushes if x.backup_of is None):
            d = db.get(BroadcastDestination, p.dest_id)
            rc = p.proc.returncode if p.proc else None
            if p.log_file:
                p.log_file.close()
            if p.progress_path:
                p.progress_path.unlink(missing_ok=True)
            off = p.off_air_s + ((now - p.off_since) if p.off_since is not None else 0.0)
            main_off, b = off, p.backup
            if b is not None:  # viewers were off air only while neither feed was
                off = overlap_s(p.outages_until(now), b.outages_until(now))
            if p.run_no == 0:
                off = service_s or off
            closed, close_error = True, ""
            if p.run_no:
                try:
                    p.provider.finish(p.channel, p.secrets, p.state, ctx)
                except Exception as e:
                    closed, close_error = False, f"Couldn't close the event: {e}"
            length = ctx.duration_s or service_s or 0
            ok_s = max(2.0, min(OFF_AIR_OK_S, length * 0.1))  # short recordings get a proportionally small allowance
            if p.person_stopped and p.run_no == 0:
                status, summary = "ended", "Stopped by a person before it started."
            elif p.run_no == 0:
                status, summary = "failed", f"Never got on air: {p.last_error}"
            elif p.person_stopped:
                status = "ended"
                summary = f"Stopped by a person at {_clock(p.stopped_at_s or 0)}." if p.phase != "up" else ""
            elif reason == "stopped by a person":
                status, summary = "ended", ""
            elif length and off > max(ok_s, length * 0.5):
                status, summary = "failed", f"Off air for {_clock(off)} of {_clock(length)} ({p.drops} drops). Last error: {p.last_error}"
            elif off > ok_s:
                status, summary = "interrupted", f"Off air for {_clock(off)} in total ({p.drops} drops), recovered each time."
            else:
                status, summary = "ended", (f"Recovered from {p.drops} drop{'s' if p.drops != 1 else ''} ({_clock(off)} off air)."
                                            if p.drops else "")
            if not closed:
                status, summary = "failed", (summary + " " + close_error).strip()
            d.status = "failed" if status == "failed" else "ended"
            d.ended_at = utcnow()
            d.error = (summary or None) if status != "ended" else None
            d.detail = {**(d.detail or {}), "outcome": status, "summary": summary, "drops": p.drops, "off_air_s": round(off)}
            outcomes[p.channel.name] = {"status": status, "summary": summary, "drops": p.drops, "off_air_s": round(off),
                                        "rc": rc, "closed": closed, "events": p.events[-60:]}
            if b is not None:
                b_off = b.off_air_s + ((now - b.off_since) if b.off_since is not None else 0.0)
                outcomes[p.channel.name].update({
                    "main_feed": {"drops": p.drops, "off_air_s": round(main_off)},
                    "backup_feed": {"drops": b.drops, "off_air_s": round(b_off), "rc": b.proc.returncode if b.proc else None,
                                    "events": b.events[-30:]}})
                if p.drops and status == "ended" and reason != "stopped by a person" and off < 2:
                    outcomes[p.channel.name]["summary"] = d.detail["summary"] = (
                        f"The main feed dropped {p.drops} time{'s' if p.drops != 1 else ''}; the backup feed kept viewers on air.")
        for d in db.scalars(select(BroadcastDestination).where(BroadcastDestination.broadcast_id == bid, BroadcastDestination.status == "failed")):
            ch = db.get(Channel, d.channel_id)
            if ch and ch.name not in outcomes:
                outcomes[ch.name] = {"status": "failed", "error": d.error}
        bc.status = "completed"
        bc.ended_at = utcnow()
        bc.receipt = {**(bc.receipt or {}), "reason": reason, "ended_at": utcnow().isoformat(), "destinations": outcomes}
        self._emit(db, bc, "broadcast.status", {"status": "completed", "reason": reason})
        self._record_deliveries(db, bc)
        addons.emit(Scope(db, bc.org_id), "broadcast.ended", broadcast_id=bc.id, reason=reason)
        try:
            from .. import postplan

            with db.begin_nested():
                postplan.on_broadcast_ended(Scope(db, bc.org_id), bc)  # the schedule's post plan, if it has one
        except Exception:  # noqa: BLE001 - drafting trouble never turns an honest receipt into an error
            log.exception("post plan did not start for broadcast %s", bid)
        db.commit()
        log.info("broadcast %s completed (%s)", bid, reason)

    def _record_deliveries(self, db: Session, bc: Broadcast, closed_by_hand: bool = False) -> None:
        """The receipt in the calendar's own terms: one Delivery per channel, and the entry's final status."""
        entry = db.get(CalendarEntry, bc.entry_id)
        scope = Scope(db, bc.org_id)
        interrupted = []
        for d in db.scalars(select(BroadcastDestination).where(BroadcastDestination.broadcast_id == bc.id)):
            row = scope.one(Delivery, Delivery.entry_id == entry.id, Delivery.channel_id == d.channel_id)
            if row is None:
                row = scope.add(Delivery(entry_id=entry.id, channel_id=d.channel_id, revision_id=bc.revision_id))
            ok = d.status == "ended"
            outcome = (d.detail or {}).get("outcome")
            row.status, row.attempts = ("sent" if ok else "failed"), 1
            row.url, row.external_id, row.sent_at = d.watch_url, d.external_id, d.started_at if ok else None
            row.error = d.error if (not ok or outcome == "interrupted") else None
            row.detail = {"outcome": outcome, "summary": (d.detail or {}).get("summary"), "drops": (d.detail or {}).get("drops"),
                          "off_air_s": (d.detail or {}).get("off_air_s"), "closed_by_hand": closed_by_hand}
            if outcome == "interrupted":
                interrupted.append(d.channel_id)
        rows = db.scalars(select(Delivery).where(Delivery.entry_id == entry.id)).all()
        sent = [r for r in rows if r.status == "sent"]
        bad = [r for r in rows if r.status != "sent"]
        if sent and not bad:
            entry.status = "published"
            entry.note = "Went out, but with a gap in the stream. See the receipt." if interrupted else None
        elif sent:
            entry.status, entry.note = "partial", f"{len(bad)} channel{'s' if len(bad) != 1 else ''} didn't get it"
        else:
            entry.status, entry.note = "failed", next((r.error for r in bad if r.error), "Nothing went out")
