"""Reach: how many people a service reached (batch 3). Read-only numbers from YouTube and Facebook, never posted back.

While a broadcast is on air, ``ReachReader`` asks each YouTube and Facebook destination for its viewers about once a
minute (YouTube: videos.list, 1 quota unit, counted on the same daily ledger as live comments, so Limits and status
stays honest; a 90-minute service costs about 90 units. Facebook costs no quota). The highest count read is the peak.
After the service it reads the views, likes and comments of the replay four times: 15 minutes, a day, three days and
seven days after it ended, then stops. A read that fails keeps the last numbers and says why; it is never retried in a
loop. Nothing here can touch a broadcast: it only reads platform numbers into ``reach_stats``.

Not read (would need YouTube Analytics or Page insights permissions the app doesn't ask for): average watch time,
unique viewers.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from . import comments, postreach
from .broadcast import facebook, youtube
from .models import Broadcast, BroadcastDestination, Channel, ReachStat, as_utc, now as utcnow

log = logging.getLogger("urpost.reach")
TICK_S = 15
LIVE_EVERY_S = 60
AFTER = (timedelta(minutes=15), timedelta(days=1), timedelta(days=3), timedelta(days=7))  # replay reads after the end
YT_UNITS = 1
PROVIDERS = {"youtube", "facebook"}


def stat_for(db: Session, b: Broadcast, d: BroadcastDestination, provider: str) -> ReachStat:
    row = db.scalars(select(ReachStat).where(ReachStat.broadcast_id == b.id, ReachStat.channel_id == d.channel_id)).first()
    if row is None:
        row = ReachStat(org_id=b.org_id, broadcast_id=b.id, channel_id=d.channel_id, provider=provider, reads=0)
        db.add(row)
        db.flush()
    return row


def next_read(b: Broadcast, row: ReachStat | None) -> datetime | None:
    """When the next replay read is due, or None when the four are done (or the service hasn't ended)."""
    if b.status != "completed" or not b.ended_at:
        return None
    n = row.reads if row else 0
    return as_utc(b.ended_at) + AFTER[n] if n < len(AFTER) else None


class ReachReader:
    def __init__(self, factory: sessionmaker[Session], box, daily_units: int = comments.DAILY_UNITS) -> None:  # noqa: ANN001
        self.factory, self.box, self.daily_units = factory, box, daily_units
        self._stop = threading.Event()
        self._next_live: dict[int, float] = {}            # destination id -> monotonic time of the next live read
        self._tokens: dict[int, tuple[str, float]] = {}   # channel id -> (access token, expires)
        # The platform calls, swappable in tests.
        self.yt_token, self.yt_stats = youtube.access_token, youtube.video_stats
        self.fb_token, self.fb_live, self.fb_views = facebook.page_token, facebook.live_stats, facebook.video_views
        self.reads = 0

    def stop(self) -> None:
        self._stop.set()

    def run_forever(self) -> None:
        while not self._stop.wait(TICK_S):
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - reach numbers must never touch a broadcast
                log.exception("reach tick failed")

    def tick(self, now: datetime | None = None) -> None:
        now = now or utcnow()
        with self.factory() as db:
            live = db.scalars(select(Broadcast).where(Broadcast.status == "live")).all()
            ended = db.scalars(select(Broadcast).where(Broadcast.status == "completed", Broadcast.started_at.isnot(None),
                                                       Broadcast.ended_at >= now - AFTER[-1] - timedelta(days=1))).all()
        for b in live:
            self._each(b, now, live=True)
        for b in ended:
            self._each(b, now, live=False)
        if not live:
            postreach.readings(self, now)

    def _each(self, b: Broadcast, now: datetime, live: bool) -> None:
        with self.factory() as db:
            dests = db.scalars(select(BroadcastDestination).where(BroadcastDestination.broadcast_id == b.id,
                                                                  BroadcastDestination.external_id.isnot(None))).all()
            for d in dests:
                ch = db.get(Channel, d.channel_id)
                if ch is None or ch.provider not in PROVIDERS:
                    continue
                if live:
                    if time.monotonic() < self._next_live.get(d.id, 0):
                        continue
                    self._next_live[d.id] = time.monotonic() + LIVE_EVERY_S
                else:
                    row = db.scalars(select(ReachStat).where(ReachStat.broadcast_id == b.id, ReachStat.channel_id == d.channel_id)).first()
                    due = next_read(b, row)
                    if due is None or now < due:
                        continue
                try:
                    self._read(db, b, d, ch, now, live)
                    db.commit()
                except Exception as e:  # noqa: BLE001 - one platform's trouble never stops the other
                    db.rollback()
                    row = stat_for(db, b, d, ch.provider)
                    row.error = str(e)[:300]
                    if not live:
                        row.reads += 1  # a replay read is tried once at each step, never in a loop
                    row.checked_at = now
                    db.commit()
                    log.warning("reach on %s: %s", ch.name, str(e)[:200])

    def _token(self, ch: Channel, secrets: dict[str, Any]) -> str:
        tok, exp = self._tokens.get(ch.id, ("", 0.0))
        if tok and time.monotonic() < exp:
            return tok
        tok = self.yt_token(secrets) if ch.provider == "youtube" else self.fb_token(ch.external_id or secrets.get("page_id", ""), secrets.get("token", ""))
        self._tokens[ch.id] = (tok, time.monotonic() + 45 * 60)
        return tok

    def _read(self, db: Session, b: Broadcast, d: BroadcastDestination, ch: Channel, now: datetime, live: bool) -> None:
        row = stat_for(db, b, d, ch.provider)
        if ch.provider == "youtube" and comments.units_used(db, b.org_id) + YT_UNITS > self.daily_units:
            row.error = "Skipped: today's YouTube reading allowance is used up"
            row.checked_at = now
            if not live:
                row.reads += 1
            return
        token = self._token(ch, self.box.open(ch.sealed))
        if ch.provider == "youtube":
            s = self.yt_stats(token, d.external_id)
            comments.add_units(db, b.org_id, YT_UNITS)
        else:
            s = self.fb_live(d.external_id, token)
            if s.get("video_id"):
                row.video_id = s["video_id"]
            if not live and row.video_id:
                s["views"] = self.fb_views(row.video_id, token)
        self.reads += 1
        if live:
            n = s.get("live_now")
            row.live_now, row.live_checked_at = n, now
            if isinstance(n, int) and (row.peak_live is None or n > row.peak_live):
                row.peak_live, row.peak_at = n, now
        else:
            row.live_now = None
            row.reads += 1
        for k in ("views", "likes", "comments"):
            if s.get(k) is not None:
                setattr(row, k, s[k])
                if k == "views":
                    row.views_at = now
        row.checked_at, row.error = now, None


# ---- What the app shows ----------------------------------------------------------------------------------------
def _sum(vals: list[int | None]) -> int | None:
    have = [v for v in vals if isinstance(v, int)]
    return sum(have) if have else None


def summary(scope, b: Broadcast) -> dict[str, Any]:  # noqa: ANN001
    """One broadcast's reach for the app: each channel and the totals. Live comments and prayer requests come from what
    the control room read (only when comments were turned on)."""
    from .models import LiveComment

    rows = {r.channel_id: r for r in scope.all(ReachStat, ReachStat.broadcast_id == b.id)}
    chans = []
    for d in scope.all(BroadcastDestination, BroadcastDestination.broadcast_id == b.id, order_by=BroadcastDestination.id):
        ch = scope.get(Channel, d.channel_id)
        if ch is None:
            continue
        r = rows.get(d.channel_id)
        chans.append({"channel_id": d.channel_id, "channel": ch.name, "provider": ch.provider,
                      "counted": ch.provider in PROVIDERS and bool(d.external_id),
                      "live_now": r.live_now if r and b.status == "live" else None, "peak_live": r.peak_live if r else None,
                      "views": r.views if r else None, "likes": r.likes if r else None, "comments": r.comments if r else None,
                      "checked_at": as_utc(r.checked_at).isoformat() if r and r.checked_at else None,
                      "error": r.error if r else None, "watch_url": d.watch_url,
                      "next_read_at": (lambda t: t.isoformat() if t else None)(next_read(b, r))})
    lc = scope.all(LiveComment, LiveComment.broadcast_id == b.id)
    return {
        "broadcast_id": b.id, "entry_id": b.entry_id, "status": b.status,
        "started_at": as_utc(b.started_at).isoformat() if b.started_at else None,
        "ended_at": as_utc(b.ended_at).isoformat() if b.ended_at else None,
        "channels": chans,
        "totals": {"live_now": _sum([c["live_now"] for c in chans]), "peak_live": _sum([c["peak_live"] for c in chans]),
                   "views": _sum([c["views"] for c in chans]), "likes": _sum([c["likes"] for c in chans]),
                   "comments": _sum([c["comments"] for c in chans]),
                   "live_comments": len(lc), "prayer": sum(1 for c in lc if c.prayer)},
        "any": any(c["counted"] for c in chans),
    }


def pct(a: int | None, b: int | None) -> int | None:
    """How a number compares with the one before, in whole percent (None when either is missing or zero)."""
    if not isinstance(a, int) or not isinstance(b, int) or b <= 0:
        return None
    return round((a - b) * 100 / b)

