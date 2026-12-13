"""Recurring services. A series says "every Saturday at 11:00, to these channels". Each coming Saturday becomes a slot.
A slot is filled from broadcast content that a person tagged for the series and approved: the oldest such recording that
has not been scheduled yet goes into the earliest open slot. Filling only attaches an already approved revision; it never
approves anything, and it goes through the same checks and the same live broadcast machinery as scheduling by hand.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from . import offload
from .models import Approval, CalendarEntry, Channel, ContentItem, Organization, Revision, Series, Slot, WorkRequest, as_utc
from .scope import Scope

log = logging.getLogger("urpost.series")

HORIZON_DAYS = 28  # slots are made this far ahead
WARN_H = 48  # an empty slot raises one alert when it is this close
MIN_LEAD_S = 600  # nothing is filled into a slot that starts sooner than this
TICK_S = 60


def parse_time(value: str) -> tuple[int, int]:
    h, _, m = value.partition(":")
    hour, minute = int(h), int(m)
    if not (0 <= hour < 24 and 0 <= minute < 60) or len(value) != 5:
        raise ValueError("time must be HH:MM")
    return hour, minute


def org_tz(db: Session, org_id: int) -> ZoneInfo:
    org = db.get(Organization, org_id)
    try:
        return ZoneInfo(org.timezone if org else "UTC")
    except Exception:  # noqa: BLE001 - an unknown zone name falls back to UTC rather than stopping the clock
        return ZoneInfo("UTC")


def occurrences(series: Series, tz: ZoneInfo, now: datetime, days: int = HORIZON_DAYS) -> list[datetime]:
    """UTC start times of the series in the next `days` days, at its wall-clock time in the organization's zone."""
    hour, minute = parse_time(series.time)
    local_now = now.astimezone(tz)
    if series.one_date:  # a one-date schedule makes its single slot, however far ahead it is
        d = datetime.strptime(series.one_date, "%Y-%m-%d")
        at = datetime(d.year, d.month, d.day, hour, minute, tzinfo=tz).astimezone(timezone.utc)
        return [at] if at > now else []
    out = []
    for i in range(days + 1):
        day = (local_now + timedelta(days=i)).date()
        if day.weekday() != series.weekday:
            continue
        at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz).astimezone(timezone.utc)
        if at > now:
            out.append(at)
    return out


def live_series(scope: Scope) -> list[Series]:
    return scope.all(Series, Series.removed_at.is_(None), order_by=Series.id)


def generate(scope: Scope, now: datetime) -> int:
    """Makes the missing slots for every active series. Safe to run any number of times."""
    tz = org_tz(scope.db, scope.org_id)
    made = 0
    for s in live_series(scope):
        if not s.active:
            continue
        have = {as_utc(x.scheduled_at) for x in scope.all(Slot, Slot.series_id == s.id)}
        for at in occurrences(s, tz, now):
            if at not in have:
                scope.add(Slot(series_id=s.id, scheduled_at=at))
                made += 1
    return made


def reschedule(scope: Scope, s: Series, now: datetime) -> None:
    """Remake empty weeks. Keep a prepared date's identity through a time change or pause. Never silently
    move its words to another day. A date already reserved for a recording keeps its original time."""
    tz = org_tz(scope.db, scope.org_id)
    upcoming = {at.astimezone(tz).date(): at for at in occurrences(s, tz, now)}
    occupied = {as_utc(x.scheduled_at) for x in scope.all(Slot, Slot.series_id == s.id)}
    kept = reserved(scope, s)
    # A request references an exact date. Keep its row even when a new weekly time is chosen.
    assigned = {w.slot_id for w in scope.all(WorkRequest, WorkRequest.slot_id.is_not(None))}
    for slot in scope.all(Slot, Slot.series_id == s.id, Slot.status == "open"):
        at = as_utc(slot.scheduled_at)
        if at <= now or slot.id in kept:
            continue
        if slot.prefill_title or slot.prefill_description or slot.prefill_speaker or slot.id in assigned:
            target = upcoming.get(at.astimezone(tz).date())
            if target and target not in occupied:
                slot.scheduled_at = target
                occupied.add(target)
        else:
            scope.db.delete(slot)
    scope.db.flush()
    generate(scope, now)


def latest(scope: Scope, content_id: int) -> Revision | None:
    revs = scope.all(Revision, Revision.content_id == content_id)
    return max(revs, key=lambda r: r.rev) if revs else None


def candidates(scope: Scope, bcaster, series_id: int) -> list[tuple[ContentItem, Revision]]:  # noqa: ANN001
    """Tagged broadcasts that are ready: a recording, whose latest revision is approved, and not scheduled before
    (or only scheduled and then cancelled). Oldest first, so recordings air in the order they were made ready."""
    out = []
    for c in scope.all(ContentItem, ContentItem.series_id == series_id, ContentItem.kind == "broadcast",
                       ContentItem.archived_at.is_(None), order_by=ContentItem.id):
        if bcaster.live_media(scope.db, c) is None:
            continue
        # Already on the calendar (or aired) first: a service that aired stays tagged, and asking the NAS for its
        # recording here would bring it back every minute while the storage rules send it away again (Dec 5-7, 2026).
        if any(e.status != "cancelled" for e in scope.all(CalendarEntry, CalendarEntry.content_id == c.id)):
            continue
        r = latest(scope, c.id)
        if r is None or scope.one(Approval, Approval.revision_id == r.id) is None:
            continue  # an edit in progress waits until a person approves it
        m = bcaster.live_media(scope.db, c, r)  # the file the approved revision airs (its own, e.g. a replacement)
        if bcaster.sound_only(m):
            continue  # sound only: it waits for its cinematic version to be approved
        if m.offloaded_at:  # on the NAS: bring it back, and fill a slot once it is here
            offload.request_restore(scope, m)
            continue
        out.append((c, r))
    return out


def _usable_channels(scope: Scope, bcaster, ids: list[int]) -> list[int]:  # noqa: ANN001
    live = bcaster.providers
    good = []
    for cid in ids:
        ch = scope.get(Channel, cid)
        if ch is not None and ch.status != "removed" and ch.provider in live:
            good.append(cid)
    return good


def adopt(scope: Scope, s: Series) -> None:
    """A week already taken by hand: a recording tagged for this service and scheduled at that week's exact time
    fills it, so the week is never offered (or warned about) as empty while its service is on the calendar."""
    tagged = {c.id for c in scope.all(ContentItem, ContentItem.series_id == s.id, ContentItem.kind == "broadcast")}
    if not tagged:
        return
    taken = {as_utc(e.scheduled_at): e.id for e in scope.all(CalendarEntry, CalendarEntry.content_id.in_(tagged),
                                                              CalendarEntry.status.in_(("scheduled", "held")))}
    for slot in scope.all(Slot, Slot.series_id == s.id, Slot.status == "open"):
        eid = taken.get(as_utc(slot.scheduled_at))
        if eid is not None:
            slot.status, slot.entry_id, slot.note = "filled", eid, None


def reserved(scope: Scope, s: Series) -> set[int]:
    """Open dates of this series a person chose for one particular service that isn't on the calendar yet."""
    return reserved_for(scope, {s.id})


def reserved_for(scope: Scope, series_ids: set[int]) -> set[int]:
    """Find reservations without a query for every candidate or open date."""
    if not series_ids:
        return set()
    scheduled = scope.select(CalendarEntry).with_only_columns(CalendarEntry.content_id).where(CalendarEntry.status != "cancelled")
    items = scope.columns(ContentItem, ContentItem.series_id.in_(series_ids), ContentItem.slot_id.is_not(None),
                      ContentItem.archived_at.is_(None), ContentItem.id.not_in(scheduled), fields=(ContentItem.slot_id,))
    return {c.slot_id for c in items}


def fill(scope: Scope, bcaster, now: datetime) -> int:  # noqa: ANN001
    """Puts ready content into open slots, earliest slot first. Returns how many slots were filled."""
    filled = 0
    for s in live_series(scope):
        if not s.active:
            continue
        adopt(scope, s)
        held_for = reserved(scope, s)
        pool = candidates(scope, bcaster, s.id)
        dest = _usable_channels(scope, bcaster, s.destinations or [])
        slots = [x for x in scope.all(Slot, Slot.series_id == s.id, Slot.status == "open", order_by=Slot.scheduled_at)
                 if as_utc(x.scheduled_at) - now > timedelta(seconds=MIN_LEAD_S)]
        for slot in slots:
            if not pool:
                break
            if not dest:
                slot.note = "None of this series' channels can take a live broadcast. Fix its channels."
                break
            # a date a person chose for one service is kept for it (and given to nothing else while it waits)
            i = next((n for n, (c, _) in enumerate(pool) if c.slot_id == slot.id), None)
            if i is None and slot.id in held_for:
                continue
            # a streambox recording airs no sooner than its cadence says (`not_before`); the others keep their order
            if i is None:
                i = next((n for n, (c, _) in enumerate(pool) if c.slot_id is None and (c.not_before is None or as_utc(c.not_before) <= as_utc(slot.scheduled_at))), None)
            if i is None:
                continue
            c, r = pool.pop(i)
            scope.lock_content(c.id)  # someone may have scheduled it by hand since the pool was read: look again
            if any(e.status != "cancelled" for e in scope.all(CalendarEntry, CalendarEntry.content_id == c.id)):
                continue
            e = scope.add(CalendarEntry(content_id=c.id, revision_id=r.id, scheduled_at=slot.scheduled_at, destinations=dest,
                                        privacy=s.privacy, created_by=None))
            bcaster.sync_entry(scope, e).privacy = s.privacy
            slot.status, slot.entry_id, slot.note = "filled", e.id, None
            scope.audit("series.filled", str(slot.id), series=s.name, title=c.title, when=as_utc(slot.scheduled_at).isoformat(),
                        entry_id=e.id)
            filled += 1
    return filled


def settle(scope: Scope, now: datetime) -> None:
    """Keeps slots honest: a cancelled entry makes its slot skipped (never silently refilled), an empty slot gets one
    warning as it nears, and an empty slot whose time has passed is marked missed."""
    names = {s.id: s.name for s in scope.all(Series)}
    for slot in scope.all(Slot, Slot.status.in_(("open", "filled")), order_by=Slot.scheduled_at):
        at = as_utc(slot.scheduled_at)
        if slot.status == "filled":
            e = scope.get(CalendarEntry, slot.entry_id) if slot.entry_id else None
            if e is None or e.status == "cancelled":
                slot.status, slot.note = "skipped", "Its scheduled entry was cancelled"
            continue
        if at <= now:
            slot.status, slot.note = "missed", "Nothing was ready for it"
            scope.audit("series.missed", str(slot.id), series=names.get(slot.series_id, "Service"), when=at.isoformat())
        elif at - now <= timedelta(hours=WARN_H) and not slot.warned:
            slot.warned = True
            scope.audit("series.needs_recording", str(slot.id), series=names.get(slot.series_id, "Service"), when=at.isoformat())


def tick_org(scope: Scope, bcaster, now: datetime | None = None) -> None:  # noqa: ANN001
    now = now or datetime.now(timezone.utc)
    generate(scope, now)
    fill(scope, bcaster, now)
    settle(scope, now)


class SeriesRunner:
    """Every minute, for every organization with a series: make slots, fill them, warn about empty ones."""

    def __init__(self, factory: sessionmaker[Session], broadcaster) -> None:  # noqa: ANN001
        self.factory, self.broadcaster = factory, broadcaster
        self._stop = threading.Event()

    def tick(self) -> None:
        with self.factory() as db:
            org_ids = sorted(set(db.scalars(select(Series.org_id))))
        for org_id in org_ids:
            with self.factory() as db:
                try:
                    tick_org(Scope(db, org_id), self.broadcaster)
                    db.commit()
                except Exception:  # noqa: BLE001 - one organization's trouble never stops the others
                    db.rollback()
                    log.exception("series tick failed for org %s", org_id)

    def run_forever(self) -> None:
        while not self._stop.wait(TICK_S):
            self.tick()

    def stop(self) -> None:
        self._stop.set()


def fill_text(text: str | None, at: datetime, tz: ZoneInfo) -> str | None:
    """A schedule's default description with {date} turned into that slot's date."""
    if not text:
        return text
    local = at.astimezone(tz)
    return text.replace("{date}", f"{local:%B} {local.day}, {local.year}")


def slot_words(s: Series, slot: Slot, tz: ZoneInfo) -> tuple[str | None, str | None]:
    """One date's words win field by field. The template date is always the *air* date in the church's zone."""
    at = as_utc(slot.scheduled_at)
    def expand(value):
        text = fill_text(value, at, tz)
        return text.replace("{speaker}", slot.prefill_speaker or s.default_speaker or "") if text else text
    return (slot.prefill_title or expand(s.default_title), slot.prefill_description or expand(s.default_description))
