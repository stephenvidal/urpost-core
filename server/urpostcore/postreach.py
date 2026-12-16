"""One seven-day reaction count per public Studio delivery. Never read comment text."""
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median

from sqlalchemy import select

from . import comments
from .models import CalendarEntry, Channel, Delivery, StudioOrigin, as_utc, now
from .platforms import http
from .platforms.facebook import GRAPH, _check
from .series import org_tz


def meta_totals(provider, external_id, token):
    ig = provider == "instagram"
    fields = "like_count,comments_count" if ig else "reactions.limit(0).summary(true),comments.limit(0).summary(true)"
    with http.client(12) as client:
        data = _check(client.get(f"{GRAPH}/{external_id}", params={"fields": fields, "access_token": token}))
    if ig:
        return data.get("like_count"), data.get("comments_count")
    return tuple(data.get(key, {}).get("summary", {}).get("total_count") for key in ("reactions", "comments"))


def readings(reader, at):
    # The reach worker serves every organization. Join on tenant and receipt, never user input.
    with reader.factory() as db:
        deliveries = db.scalars(select(Delivery).where(
            Delivery.status == "sent", Delivery.external_id.isnot(None),
            Delivery.sent_at.between(at - timedelta(days=7, hours=12), at - timedelta(days=7))
        ).order_by(Delivery.sent_at)).all()
        for d in deliveries:
            if "studio7" in (d.detail or {}):
                continue
            ch = db.get(Channel, d.channel_id)
            entry = db.get(CalendarEntry, d.entry_id)
            if (not ch or ch.org_id != d.org_id or ch.status != "connected" or
                    ch.provider not in ("youtube", "instagram", "facebook") or not entry or entry.org_id != d.org_id
                    or entry.privacy != "public" or entry.revision_id != d.revision_id):
                continue
            origin = db.scalar(select(StudioOrigin).where(StudioOrigin.org_id == d.org_id,
                                                          StudioOrigin.content_id == entry.content_id))
            if not origin:
                continue
            value = {"at": at.isoformat(), "kind": origin.kind, "provider": ch.provider}
            try:
                secret = reader.box.open(ch.sealed)
                if ch.provider == "youtube":
                    if comments.units_used(db, d.org_id) >= reader.daily_units:
                        continue
                    token = reader._token(ch, secret)
                    comments.add_units(db, d.org_id, 1)
                    counts = reader.yt_stats(token, d.external_id)
                    likes, replies = counts.get("likes"), counts.get("comments")
                else:
                    likes, replies = meta_totals(ch.provider, d.external_id, secret["token"])
                if all(type(n) is int and n >= 0 for n in (likes, replies)):
                    value.update(likes=likes, comments=replies)
            except Exception:
                # Do not persist provider error text or repeat a failed read.
                value["unavailable"] = True
            d.detail = {**(d.detail or {}), "studio7": value}
            db.commit()
            return  # at most one platform call per tick, behind live reads


def compare(samples):
    """Only compare the same channel and format. A busy date gets one vote per local hour."""
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for channel, kind, local, count in samples:
        groups[channel, kind][local.hour][local.date()].append(count)
    rows = []
    for (channel, kind), hours in groups.items():
        ranked = []
        for hour, dates in hours.items():
            if len(dates) >= 3:
                score = median(median(counts) for counts in dates.values())
                ranked.append({"hour": hour, "median": score, "days": len(dates)})
        ranked.sort(key=lambda x: x["median"], reverse=True)
        if len(ranked) >= 2 and ranked[0]["median"] > ranked[1]["median"]:
            rows.append({"channel": channel, "kind": kind, "best": ranked[0], "next": ranked[1]})
    return rows


def report(scope):
    zone = org_tz(scope.db, scope.org_id)
    channels = {c.id: c for c in scope.all(Channel, Channel.status == "connected")}
    samples = []
    missing = 0
    for d in scope.all(Delivery, Delivery.status == "sent", Delivery.sent_at >= now() - timedelta(weeks=14)):
        value = (d.detail or {}).get("studio7")
        ch = channels.get(d.channel_id)
        if not value or not ch or value["provider"] != ch.provider:
            continue
        if "likes" not in value:
            missing += 1
            continue
        samples.append((ch.id, value["kind"], as_utc(d.sent_at).astimezone(zone), value["likes"] + value["comments"]))
    rows = [{**r, "name": channels[r["channel"]].name} for r in compare(samples)]
    return {"rows": rows, "measured": len(samples), "missing": missing}


def proposals(scope, items):
    if not items:
        return
    zone = org_tz(scope.db, scope.org_id)
    rows = report(scope)["rows"]
    if not rows:
        return
    from .postplan import availability
    available = availability(scope, now())
    for item in items:
        if item["entry"] or item["stale"]:
            continue
        local = datetime.fromisoformat(item["at"]).astimezone(zone)
        for row in rows:
            if row["kind"] != item["kind"] or row["channel"] not in item["eligible"]:
                continue
            hour = row["best"]["hour"]
            proposed = local.replace(hour=hour, minute=0, second=0, microsecond=0)
            if proposed <= now():
                proposed += timedelta(days=1)
            if proposed == local or not available(proposed):
                continue
            if as_utc(proposed).astimezone(zone).hour != hour:
                continue
            item.setdefault("alternatives", []).append({**row, "at": proposed.isoformat()})
