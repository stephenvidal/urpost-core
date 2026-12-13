"""Aggregate like-for-like seven-day service counts only. No comments, individual or pastoral data."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from statistics import median

from . import reach, writing
from .models import (Broadcast, BroadcastDestination, CalendarEntry, Channel, ContentItem, ReachStat, Revision, Series,
                     Slot, as_utc, now)
from .series import org_tz

EXPERIMENTS = [
    {"name": "Make the invitation clear", "question": "Would a first-time visitor know how to take part?",
     "method": "Put the time and one welcoming next step near the beginning. Ask two readers what to do and when.",
     "rule": "Put one clear invitation and its time near the start. Keep the language welcoming."},
    {"name": "Make the replay easy to use", "question": "Can someone return to the passage they remember?",
     "method": "Include one named passage and a checked timestamp. Ask a volunteer to find it in the replay without help.",
     "rule": "When a passage is named, include a verified chapter marker so people can return to it."},
    {"name": "Explain church language", "question": "Will someone new to the group understand this invitation?",
     "method": "Replace an internal abbreviation with everyday words. Ask a new reader to explain the invitation back.",
     "rule": "Spell out unfamiliar abbreviations and use ordinary words for first-time visitors."},
]


def report(scope, *, sample=False, at=None):
    at = at or now()
    zone = org_tz(scope.db, scope.org_id)
    done = {b.id: b for b in scope.all(Broadcast, Broadcast.status == "completed", Broadcast.privacy == "public",
            Broadcast.started_at.isnot(None), Broadcast.ended_at >= at-timedelta(weeks=14), Broadcast.ended_at <= at-timedelta(days=7))}
    if not done:
        return [], 0
    series = {s.id: s for s in scope.all(Series, Series.removed_at.is_(None))}
    slots = {s.entry_id: s.series_id for s in scope.all(Slot, Slot.entry_id.in_([b.entry_id for b in done.values()]))}
    entries = {e.id: e for e in scope.all(CalendarEntry, CalendarEntry.id.in_([b.entry_id for b in done.values()]))}
    items = {c.id: c for c in scope.all(ContentItem, ContentItem.id.in_([e.content_id for e in entries.values()]))}
    titles = {r.id: r.title for r in scope.columns(Revision, Revision.id.in_([b.revision_id for b in done.values()]),
                                               fields=(Revision.id, Revision.title))}
    channels = {c.id: c for c in scope.all(Channel, Channel.status != "removed")}
    finished = {(d.broadcast_id, d.channel_id) for d in scope.all(BroadcastDestination, BroadcastDestination.broadcast_id.in_(list(done)),
                BroadcastDestination.status == "ended", BroadcastDestination.error.is_(None), BroadcastDestination.external_id.isnot(None))}
    groups = defaultdict(dict)
    for stat in scope.all(ReachStat, ReachStat.broadcast_id.in_(list(done))):
        if (stat.error or stat.reads < 4 or not stat.views_at or stat.views is None or stat.views < 0 or
                (stat.broadcast_id, stat.channel_id) not in finished or as_utc(stat.views_at) > at):
            continue
        b = done[stat.broadcast_id]
        entry = entries.get(b.entry_id)
        content = items.get(entry.content_id) if entry else None
        if not content or content.archived_at or entry.revision_id != b.revision_id:
            continue
        sid = slots.get(b.entry_id) or content.series_id
        channel = channels.get(stat.channel_id)
        if not series.get(sid) or not channel or stat.provider != channel.provider:
            continue
        if stat.provider not in reach.PROVIDERS and not (sample and stat.provider == "test"):
            continue
        age = as_utc(stat.views_at) - as_utc(b.ended_at)
        if not timedelta(days=7) <= age <= timedelta(days=7, hours=12):
            continue
        local = as_utc(b.started_at).astimezone(zone)
        # Distinct weekly dates at the same local weekday and hour, even across DST.
        key = (sid, channel.id, local.weekday(), local.hour)
        groups[key][local.date()] = {"entry": entry.id, "at": local.isoformat(), "views": stat.views,
                                     "title": titles.get(b.revision_id) or content.title}
    result = []
    for (sid, channel_id, _, _), dates in groups.items():
        if len(dates) < 6:
            continue
        rows = [dates[d] for d in sorted(dates)[-6:]]
        before = median(r["views"] for r in rows[:3])
        recent = median(r["views"] for r in rows[3:])
        result.append({"id": writing.digest(sid, channel_id, rows), "series_id": sid, "series": series[sid].name,
                       "channel": channels[channel_id].name, "rows": rows, "before": before, "recent": recent,
                       "difference": recent-before, "percentage": reach.pct(recent, before)})
    return sorted(result, key=lambda x: x["rows"][-1]["at"], reverse=True), min(6, max(map(len, groups.values()), default=0))
