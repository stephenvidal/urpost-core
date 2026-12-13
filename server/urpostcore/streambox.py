"""The church's streambox pushes RTMP to MediaMTX on the VPS; MediaMTX records it without re-encoding and core files it.

Core never touches the live push. It polls MediaMTX's read-only API for paths that are ready, notes each push as a
`StreamboxFeed`, and when a push has been gone for a grace period it joins the recorded segments (ffmpeg `-c copy`),
checks the codecs, puts the file in the library and, by the schedule's recording cadence, makes a broadcast draft that
a person still has to approve (rule 1: nothing here approves anything). A push that matches no schedule waits in the
library and asks. Everything is idempotent, so a restart in the middle just carries on.

Secret keys: shown once, only the hash is kept. MediaMTX asks core whether a push may start (`/api/streambox/mtx/auth`).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import subprocess
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from urllib.request import Request, urlopen

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from .broadcast.tools import find_tool
from .models import (
    CalendarEntry, ContentItem, MediaItem, Revision, Series, Slot, StreamboxFeed, StreamboxKey, as_utc, now,
)
from .scope import Scope
from .series import fill_text, org_tz, slot_words
from .storage import media_path

log = logging.getLogger("urpost.streambox")

CADENCES = ("off", "week1", "week2", "week3", "hold")
WEEKS = {"week1": 1, "week2": 2, "week3": 3}
PATH_RE = re.compile(r"in/k(\d+)-([0-9a-f]+)")  # the stream key is k<id>-<secret>, a plain key like YouTube's; the box adds it after .../in/
MISSED_AFTER_MIN = 10  # a schedule with nothing arriving this long after its start is a missed feed
MISSED_WINDOW_H = 6  # ...and is only worth saying for this long
SLACK = timedelta(hours=12)  # "a week later" means the occurrence about a week on, never a different weekday


# ---- keys ---------------------------------------------------------------------------------------------------

def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def make_key(scope: Scope, label: str, slot_id: int | None = None) -> tuple[StreamboxKey, str]:
    """A new key and its secret, which the caller shows once."""
    secret = secrets.token_hex(12)
    k = scope.add(StreamboxKey(label=label[:200], slot_id=slot_id, secret_hash=_hash(secret), created_by=scope.actor_id))
    return k, secret


def stream_key_text(key_id: int, secret: str) -> str:
    return f"k{key_id}-{secret}"


def check_push(db: Session, path: str) -> StreamboxKey | None:
    """The key a push is allowed with, else None. Revoked and unknown keys are refused alike."""
    m = PATH_RE.fullmatch(path or "")
    if not m:
        return None
    k = db.get(StreamboxKey, int(m.group(1)))
    if k is None or k.revoked_at is not None:
        return None
    return k if hmac.compare_digest(k.secret_hash, _hash(m.group(2))) else None


# ---- where a feed goes --------------------------------------------------------------------------------------

def candidate_slots(scope: Scope, at: datetime, hours: float) -> list[tuple[Series, Slot]]:
    """Slots of recorded schedules whose time is within `hours` of `at`, closest first."""
    out = []
    for s in scope.all(Series, Series.removed_at.is_(None), Series.recording_cadence != "off", Series.active.is_(True)):
        for x in scope.all(Slot, Slot.series_id == s.id):
            gap = abs((as_utc(x.scheduled_at) - at).total_seconds())
            if gap <= hours * 3600:
                out.append((gap, s, x))
    out.sort(key=lambda t: t[0])
    return [(s, x) for _, s, x in out]


def match(scope: Scope, feed: StreamboxFeed, key: StreamboxKey, hours: float) -> None:
    """Fills series_id/matched_slot_id. A per-slot key never guesses; a standing key binds only when one slot fits."""
    if key.slot_id is not None:
        x = scope.get(Slot, key.slot_id)
        if x is not None:
            feed.matched_slot_id, feed.series_id = x.id, x.series_id
        return
    found = candidate_slots(scope, as_utc(feed.started_at), hours)
    if len(found) == 1:
        feed.series_id, feed.matched_slot_id = found[0][0].id, found[0][1].id
    elif len(found) > 1:
        feed.note = "Two schedules fit this time. Choose where it goes."


def planned(scope: Scope, feed: StreamboxFeed) -> dict:
    """Where the feed will go and why, in a shape the app shows. `slot` is the slot it will fill (may be None)."""
    if feed.override_library:
        return {"where": "library", "why": "You chose to keep it in the library"}
    if feed.override_slot_id:
        x = scope.get(Slot, feed.override_slot_id)
        if x is not None:
            return {"where": "slot", "slot": x, "why": "You chose this date"}
    if feed.matched_slot_id and feed.series_id:
        s, m = scope.get(Series, feed.series_id), scope.get(Slot, feed.matched_slot_id)
        if s is not None and m is not None:
            return _by_cadence(scope, s, m)
    return {"where": "ask", "why": "It does not match any schedule"}


def _by_cadence(scope: Scope, s: Series, m: Slot) -> dict:
    weeks = WEEKS.get(s.recording_cadence)
    if weeks is None:
        return {"where": "ask", "why": f"{s.name} is set to hold recordings and ask"}
    due = as_utc(m.scheduled_at) + timedelta(weeks=weeks)
    near = [x for x in scope.all(Slot, Slot.series_id == s.id, Slot.status.in_(("open", "filled", "missed")))
            if as_utc(x.scheduled_at) >= due - SLACK]
    near.sort(key=lambda x: as_utc(x.scheduled_at))
    if not near:
        return {"where": "ask", "why": f"{s.name} has no date {weeks} week{'s' if weeks > 1 else ''} later yet"}
    word = "a week" if weeks == 1 else f"{weeks} weeks"
    return {"where": "slot", "slot": near[0], "why": f"{s.name} airs a recording {word} later"}


def next_destination(scope: Scope, now_: datetime, hours: float) -> dict | None:
    """The card on Home: if a feed arrived now, where would it go? None when no schedule is recorded."""
    found = candidate_slots(scope, now_, hours)
    if not found:
        upcoming = []
        for s in scope.all(Series, Series.removed_at.is_(None), Series.recording_cadence != "off", Series.active.is_(True)):
            for x in scope.all(Slot, Slot.series_id == s.id, Slot.scheduled_at > now_):
                upcoming.append((as_utc(x.scheduled_at), s, x))
        if not upcoming:
            return None
        upcoming.sort(key=lambda t: t[0])
        _, s, x = upcoming[0]
    else:
        s, x = found[0]
    return {"series": s, "recorded": x, **_by_cadence(scope, s, x)}


# ---- turning a finished push into a library recording --------------------------------------------------------

def _probe(ffprobe: str | None, path: Path) -> dict:
    if not ffprobe:
        return {}
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "stream=codec_type,codec_name:format=duration",
                            "-of", "json", str(path)], capture_output=True, text=True, timeout=120)
        data = json.loads(r.stdout or "{}")
    except (subprocess.TimeoutExpired, ValueError, OSError):
        return {}
    streams = {s.get("codec_type"): s.get("codec_name") for s in data.get("streams", [])}
    try:
        dur = float((data.get("format") or {}).get("duration"))
    except (TypeError, ValueError):
        dur = None
    return {"video": streams.get("video"), "audio": streams.get("audio"), "duration_s": dur}


def segments(rec_dir: Path, since: datetime) -> list[Path]:
    if not rec_dir.is_dir():
        return []
    floor = since.timestamp() - 120
    return sorted(p for p in rec_dir.iterdir() if p.is_file() and p.suffix in {".ts", ".mp4", ".mkv"} and p.stat().st_mtime >= floor)


# MediaMTX names each recording after the moment it began (recordPath ends in %Y-%m-%d_%H-%M-%S-%f). A push that
# breaks and comes back starts a new file, so the time between one file's end and the next one's start is missing.
_SEG_NAME = re.compile(r"(\d{4})-(\d{2})-(\d{2})_(\d{2})-(\d{2})-(\d{2})-(\d{1,6})")
MIN_GAP_S = 1.0  # shorter than this is the clock's own jitter


def _seg_start(p: Path) -> float | None:
    m = _SEG_NAME.search(p.stem)
    if not m:
        return None
    y, mo, d, h, mi, s, f = m.groups()
    try:  # only differences are used, so the container's time zone doesn't matter
        return datetime(int(y), int(mo), int(d), int(h), int(mi), int(s), int(f.ljust(6, "0")), tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def gaps(ffprobe: str | None, parts: list[Path]) -> list[dict]:
    """Where the joined recording skips: `at` is the place in the joined file (seconds) and `missing_s` how much of
    the service never arrived there. Measured from the files' names (start) and lengths; the files' modification
    times (end) when a name can't be read."""
    if len(parts) < 2 or not ffprobe:
        return []
    durs = [_probe(ffprobe, p).get("duration_s") for p in parts]
    out: list[dict] = []
    pos = 0.0
    for i in range(len(parts) - 1):
        d, nd = durs[i], durs[i + 1]
        if d is None:
            break  # the place of every later join is unknown
        pos += d
        s0, s1 = _seg_start(parts[i]), _seg_start(parts[i + 1])
        if s0 is not None and s1 is not None:
            missing = s1 - (s0 + d)
        elif nd is not None:
            missing = (parts[i + 1].stat().st_mtime - nd) - parts[i].stat().st_mtime
        else:
            continue
        if missing >= MIN_GAP_S:
            out.append({"at": round(pos, 1), "missing_s": round(missing, 1)})
    return out


def describe_gaps(drops: int, missing_s: float) -> str:
    mins = missing_s / 60
    amount = f"about {round(mins)} minute{'s' if round(mins) != 1 else ''}" if mins >= 1.5 else f"about {round(missing_s)} seconds"
    return (f"The feed broke {drops} time{'s' if drops != 1 else ''} while recording, so {amount} of the service never "
            "arrived and the recording skips there. If the box saved its own copy, upload it and use Replace the recording.")


def missing(feed: StreamboxFeed, grace_s: int) -> tuple[int | None, float]:
    """(drops, seconds missing) for a filed feed. Feeds filed since Dec 7, 2026 measured their gaps; for older ones
    the time the push lasted, less the recording's length, is an estimate (drops unknown), said only past a minute."""
    d = feed.detail or {}
    if "drops" in d:
        return int(d.get("drops") or 0), float(d.get("missing_s") or 0)
    if not (feed.ended_at and d.get("duration_s")):
        return None, 0.0
    lasted = (as_utc(feed.ended_at) - as_utc(feed.started_at)).total_seconds() - grace_s
    gone = lasted - float(d["duration_s"])
    return None, round(gone, 0) if gone > 60 else 0.0


def join(ffmpeg: str, parts: list[Path], out: Path) -> None:
    """The segments end to end, copied (never re-encoded) into an mp4 that starts playing straight away."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    listing = out.with_suffix(".txt")
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
    try:
        r = subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy",
                            "-movflags", "+faststart", str(tmp)], capture_output=True, text=True, timeout=3600)
        if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
            raise RuntimeError((r.stderr or "ffmpeg could not join the recording").strip()[-400:])
        tmp.replace(out)
    finally:
        listing.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)


def _title(s: Series | None, at: datetime, tz) -> str:  # noqa: ANN001
    local = at.astimezone(tz)
    base = (s.default_title or s.name) if s else "Streambox recording"
    if "{date}" in base:
        return fill_text(base, at, tz)
    return f"{base} · {local:%b} {local.day}, {local.year}"


def ensure_content(scope: Scope, feed: StreamboxFeed, series: Series | None, target: Slot | None, tz) -> None:  # noqa: ANN001
    """The broadcast draft for a filed recording, or its new place when a person changed it. Never approves, and never
    moves one that already has a live calendar entry."""
    if feed.media_id is None:
        return
    c = scope.get(ContentItem, feed.content_id) if feed.content_id else None
    if target is None or series is None:
        if c is not None and not any(e.status != "cancelled" for e in scope.all(CalendarEntry, CalendarEntry.content_id == c.id)):
            c.series_id, c.not_before, c.slot_id = None, None, None
        return
    due = as_utc(target.scheduled_at) - timedelta(minutes=1)
    # A prepared date is specific to this service. Don't borrow its words if another video has claimed it.
    prepared = bool(target.prefill_title or target.prefill_description or target.prefill_speaker)
    reserved = scope.one(ContentItem, ContentItem.slot_id == target.id, ContentItem.archived_at.is_(None)) if prepared else None
    use_date = prepared and target.status == "open" and (reserved is None or reserved == c)
    if c is None:
        title = _title(series, as_utc(target.scheduled_at if "{date}" in (series.default_title or "") else feed.started_at), tz)
        description = fill_text(series.default_description, as_utc(target.scheduled_at), tz)
        if use_date or ("{speaker}" in (series.default_description or "") + (series.default_title or "") and not prepared):
            slot_title, description = slot_words(series, target, tz)
            title = slot_title or title
        c = scope.add(ContentItem(kind="broadcast", title=title, media_id=feed.media_id,
                                  series_id=series.id, not_before=due, slot_id=target.id if use_date else None))
        speaker = (target.prefill_speaker if use_date else None) or series.default_speaker
        scope.add(Revision(content_id=c.id, rev=1, body=description or "", airs=series.air_defaults,
                           data={"speaker": speaker} if speaker else {}, author_kind="streambox", author_id=None))
        feed.content_id = c.id
        return
    if not any(e.status != "cancelled" for e in scope.all(CalendarEntry, CalendarEntry.content_id == c.id)):
        # Retargeting a filed draft must not overwrite its reviewed or hand-written words.
        c.series_id, c.not_before, c.slot_id = series.id, due, target.id if use_date else None


def place(scope: Scope, feed: StreamboxFeed, tz) -> None:  # noqa: ANN001
    """Decides and records where a filed recording goes. Safe to run again after a person changes their mind."""
    if feed.media_id is None:
        return
    p = planned(scope, feed)
    target = p.get("slot")
    series = scope.get(Series, target.series_id) if target is not None else None
    ensure_content(scope, feed, series, target, tz)
    title = _title(series or (scope.get(Series, feed.series_id) if feed.series_id else None), as_utc(feed.started_at), tz)
    if target is not None:
        if not feed.detail.get("ready_told"):
            feed.detail = {**feed.detail, "ready_told": True}
            scope.audit("streambox.ready", str(feed.id), title=title, series=series.name, when=as_utc(target.scheduled_at).isoformat())
    elif p["where"] == "ask" and not feed.asked:
        feed.asked = True
        scope.audit("streambox.needs_decision", str(feed.id), title=title, why=p["why"],
                    when=as_utc(feed.started_at).isoformat())


def copy_to_r2(settings, db: Session, feed: StreamboxFeed, m: MediaItem, r2_for) -> None:  # noqa: ANN001
    """The second copy. Best effort: a failure is written on the feed (and can be retried), never raised."""
    from .r2 import R2Error, copy_media

    r2 = r2_for(db, feed.org_id) if r2_for else None
    if r2 is None:
        return
    from . import storagekeep

    storagekeep.tidy_with(r2, settings, db, feed.org_id, need=m.size)  # make room first; a failure is only noted
    try:
        feed.detail = {**feed.detail, "r2": copy_media(r2, settings, m), "r2_error": None}
    except (R2Error, OSError) as e:
        feed.detail = {**feed.detail, "r2": None, "r2_error": str(e)[:300]}
        Scope(db, feed.org_id).audit("streambox.r2_failed", str(feed.id), why=str(e)[:300])


def finalize(settings, factory: sessionmaker[Session], feed_id: int, ffmpeg: str | None, ffprobe: str | None, r2_for=None) -> None:  # noqa: ANN001
    """Joins, checks and files one finished push. The caller has already claimed it (status `finishing`)."""
    with factory() as db:
        feed = db.get(StreamboxFeed, feed_id)
        scope = Scope(db, feed.org_id)
        rec_dir = (settings.streambox_dir or Path("."))
        try:
            parts = [x for d in sorted((rec_dir / "in").glob(f"k{feed.key_id}-*")) for x in segments(d, as_utc(feed.started_at))]
            if not parts:
                raise RuntimeError("MediaMTX recorded nothing for this push")
            if not ffmpeg:
                raise RuntimeError("ffmpeg is not installed")
            tz = org_tz(db, feed.org_id)
            title = _title(scope.get(Series, feed.series_id) if feed.series_id else None, as_utc(feed.started_at), tz)
            m = scope.add(MediaItem(kind="recording", title=title, filename=f"streambox-{feed.id}.mp4", content_type="video/mp4"))
            out = media_path(settings.media_dir, m)
            join(ffmpeg, parts, out)
            h = hashlib.sha256()
            with out.open("rb") as f:
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
            m.size, m.sha256 = out.stat().st_size, h.hexdigest()
            info = _probe(ffprobe, out)
            feed.media_id, feed.status, feed.ended_at = m.id, "done", now()
            skips = gaps(ffprobe, parts)
            missing = round(sum(g["missing_s"] for g in skips), 1)
            feed.detail = {**feed.detail, **info, "segments": len(parts), "drops": len(skips), "missing_s": missing, "gaps": skips[:200]}
            notes = [feed.note] if feed.note else []  # e.g. "Two schedules fit this time", from matching
            if skips:
                notes.append(describe_gaps(len(skips), missing))
                scope.audit("streambox.gaps", str(feed.id), title=title, drops=len(skips), missing_s=missing)
            problems = [w for w, ok in (("video", info.get("video") == "h264"), ("audio", info.get("audio") == "aac"))
                        if info and not ok]
            if problems:  # facebook live takes only H.264, and `-c copy` pushes a file as it is
                notes.append("Not H.264/AAC: it must be re-encoded before it goes live.")
                scope.audit("streambox.codec", str(feed.id), title=title, video=info.get("video"), audio=info.get("audio"))
            feed.note = " ".join(notes) or None
            scope.audit("streambox.recorded", str(feed.id), title=title, media_id=m.id)
            place(scope, feed, tz)
            db.commit()
            log.info("streambox feed %s filed as media %s (%.0f s, %s/%s)", feed.id, m.id, info.get("duration_s") or 0,
                     info.get("video"), info.get("audio"))
            copy_to_r2(settings, db, feed, m, r2_for)
            db.commit()
            for part in parts:  # joined and filed: the loose segments go, and their folder (its name holds the key)
                part.unlink(missing_ok=True)
                try:
                    part.parent.rmdir()
                except OSError:
                    pass
        except Exception as e:  # noqa: BLE001 - recorded segments stay on disk for a person to look at
            db.rollback()
            feed = db.get(StreamboxFeed, feed_id)
            feed.status, feed.ended_at, feed.note = "failed", now(), f"Could not file the recording: {e}"[:500]
            Scope(db, feed.org_id).audit("streambox.failed", str(feed.id), why=feed.note)
            db.commit()
            log.exception("streambox feed %s failed", feed_id)


# ---- the clock ----------------------------------------------------------------------------------------------

def fetch_paths(api: str) -> list[dict]:
    with urlopen(Request(api.rstrip("/") + "/v3/paths/list?itemsPerPage=200"), timeout=5) as r:  # noqa: S310 - internal address
        return json.loads(r.read()).get("items", [])


class StreamboxWatcher:
    """Every few seconds: note pushes that are on air, close the ones that have ended, and say when a schedule's
    feed never came. `paths` is how MediaMTX is asked (a fake in tests)."""

    def __init__(self, settings, factory: sessionmaker[Session], paths: Callable[[], list[dict]] | None = None, r2_for=None) -> None:  # noqa: ANN001
        self.settings, self.factory, self.r2_for = settings, factory, r2_for
        self.paths = paths or (lambda: fetch_paths(settings.streambox_api))
        self.ffmpeg = find_tool("ffmpeg", settings.ffmpeg)
        self.ffprobe = find_tool("ffprobe", settings.ffprobe)
        self._stop = threading.Event()
        self._workers: list[threading.Thread] = []
        self.last_ok_at: datetime | None = None  # when MediaMTX last answered (Limits and status)
        self.last_error: str | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.settings.streambox_dir)

    def tick(self, at: datetime | None = None) -> None:
        at = at or datetime.now(timezone.utc)
        live: dict[int, dict] = {}
        try:
            for p in self.paths():
                name = p.get("name") or ""
                m = re.match(r"in/k(\d+)-", name)
                if m and p.get("ready"):
                    live[int(m.group(1))] = p
        except Exception as e:  # noqa: BLE001 - MediaMTX being down must not stop the clock; try again next tick
            log.warning("streambox: MediaMTX did not answer (%s)", e)
            self.last_error = str(e)[:200]
            return
        self.last_ok_at, self.last_error = at, None
        with self.factory() as db:
            for key_id, p in live.items():
                key = db.get(StreamboxKey, key_id)
                if key is None or key.revoked_at is not None:
                    continue
                feed = db.scalars(select(StreamboxFeed).where(StreamboxFeed.key_id == key_id, StreamboxFeed.status == "receiving")).first()
                if feed is None:
                    scope = Scope(db, key.org_id)
                    feed = scope.add(StreamboxFeed(key_id=key_id, started_at=at, last_seen_at=at))
                    key.last_used_at = at
                    match(scope, feed, key, self.settings.streambox_match_h)
                    scope.audit("streambox.started", str(feed.id), series_id=feed.series_id)
                feed.last_seen_at, feed.bytes = at, int(p.get("bytesReceived") or 0)
            db.commit()
            gone = timedelta(seconds=self.settings.streambox_grace_s)
            for feed in db.scalars(select(StreamboxFeed).where(StreamboxFeed.status == "receiving")).all():
                if feed.key_id in live or at - as_utc(feed.last_seen_at) < gone:
                    continue
                claimed = db.execute(update(StreamboxFeed).where(StreamboxFeed.id == feed.id, StreamboxFeed.status == "receiving")
                                     .values(status="finishing"))
                db.commit()
                if claimed.rowcount == 1:
                    self._finish_later(feed.id)
            self.missed(db, at)
            db.commit()

    def _finish_later(self, feed_id: int) -> None:
        t = threading.Thread(target=finalize, args=(self.settings, self.factory, feed_id, self.ffmpeg, self.ffprobe, self.r2_for), daemon=True,
                             name=f"urpost-streambox-{feed_id}")
        self._workers = [w for w in self._workers if w.is_alive()] + [t]
        t.start()

    def copy_later(self, feed_id: int) -> None:
        """A retry of the R2 copy, off the request (a big file takes longer than a request may)."""
        t = threading.Thread(target=self._copy, args=(feed_id,), daemon=True, name=f"urpost-r2-{feed_id}")
        self._workers = [w for w in self._workers if w.is_alive()] + [t]
        t.start()

    def _copy(self, feed_id: int) -> None:
        with self.factory() as db:
            feed = db.get(StreamboxFeed, feed_id)
            m = db.get(MediaItem, feed.media_id) if feed and feed.media_id else None
            if m is None:
                return
            copy_to_r2(self.settings, db, feed, m, self.r2_for)
            feed.detail = {**feed.detail, "r2_working": False}
            db.commit()

    def wait(self, seconds: float = 30) -> None:
        for w in list(self._workers):
            w.join(seconds)

    def missed(self, db: Session, at: datetime) -> None:
        for org_id in sorted(set(db.scalars(select(Series.org_id).where(Series.recording_cadence != "off")))):
            scope = Scope(db, org_id)
            tz = org_tz(db, org_id)
            for s in scope.all(Series, Series.removed_at.is_(None), Series.recording_cadence != "off", Series.active.is_(True)):
                for x in scope.all(Slot, Slot.series_id == s.id, Slot.feed_alerted.is_(False)):
                    start = as_utc(x.scheduled_at)
                    if not (start + timedelta(minutes=MISSED_AFTER_MIN) <= at <= start + timedelta(hours=MISSED_WINDOW_H)):
                        continue
                    win = timedelta(hours=self.settings.streambox_match_h)
                    came = [f for f in scope.all(StreamboxFeed) if f.matched_slot_id == x.id
                            or (f.series_id is None and abs(as_utc(f.started_at) - start) <= win)]
                    if came:
                        continue
                    x.feed_alerted = True
                    target = _by_cadence(scope, s, x).get("slot")
                    scope.audit("streambox.missed", str(x.id), series=s.name, when=start.isoformat(),
                                target_slot_id=target.id if target is not None else None)

    def run_forever(self) -> None:
        if not self.enabled:
            log.info("streambox ingest is off (set URPOST_STREAMBOX_DIR)")
            return
        while not self._stop.wait(self.settings.streambox_tick_s):
            try:
                self.tick()
            except Exception:  # noqa: BLE001
                log.exception("streambox tick failed")

    def stop(self) -> None:
        self._stop.set()
