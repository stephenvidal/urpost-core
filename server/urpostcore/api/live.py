"""The Sunday control room: what the broadcast engine already saves every 10 seconds, in one read, plus the two
things a person may do from it (stop or rejoin one destination, end early). Nothing here talks to a platform."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import update

from .. import alerts, comments
from ..deps import Auth, current, require
from ..models import ReachStat, AuditEvent, LiveComment, Broadcast, BroadcastDestination, CalendarEntry, Channel, ContentItem, Revision, User, as_utc, title_of, now as utcnow

router = APIRouter(prefix="/api/live", tags=["live"])
SHOW_ENDED_FOR = timedelta(hours=3)  # a finished service stays in the control room this long
ON_AIR = ("starting", "live", "finalizing", "recovery_required")


def _clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def pick(auth: Auth) -> Broadcast | None:
    """The broadcast on air now, else the one that ended in the last 3 hours."""
    on = auth.scope.all(Broadcast, Broadcast.status.in_(ON_AIR), order_by=Broadcast.id.desc())
    if on:
        return on[0]
    recent = auth.scope.all(Broadcast, Broadcast.status == "completed", Broadcast.ended_at >= utcnow() - SHOW_ENDED_FOR,
                            order_by=Broadcast.id.desc())
    return recent[0] if recent else None


def _words(e: AuditEvent, who: dict[int, str], started) -> tuple[str, str] | None:
    """One plain line of the running log, or None for an event that isn't worth a line."""
    d = e.detail or {}
    if e.action == "broadcast.destination":
        if d.get("status") in {"stopped", "rejoined"}:
            return None  # worded from the person's own action below
        return d.get("status", ""), d.get("detail") or ""
    if e.action == "broadcast.status":
        s = d.get("status")
        if s == "live":
            return "info", "Resumed at the service clock after a restart." if d.get("resumed") else "On air."
        if s == "completed":
            return "info", {"finished": "Ended on time. Events closed. Receipt written.",
                            "stopped by a person": "Ended early by a person. Events closed. Receipt written."}.get(
                d.get("reason"), f"Ended: {d.get('reason') or 'done'}. Receipt written.")
        if s == "recovery_required":
            return "problem", "Needs a person: check each destination, then close the broadcast."
        return None
    if e.action in {"live.stop_destination", "live.rejoin_destination"}:
        name = who.get(e.actor_id or 0, "A person")
        ch = d.get("channel", "a destination")
        return "info", (f"{ch} stopped by {name}. The others keep going." if e.action == "live.stop_destination"
                        else f"{ch} rejoined at the service clock by {name}.")
    if e.action == "broadcast.stop":
        return "info", f"Ended early by {who.get(e.actor_id or 0, 'a person')}."
    return None


@router.get("")
def room(request: Request, auth: Auth = Depends(current)):
    b = pick(auth)
    if b is None:
        return {"broadcast": None}
    entry = auth.scope.get(CalendarEntry, b.entry_id)
    content = auth.scope.get(ContentItem, entry.content_id) if entry else None
    now = utcnow()
    running = request.app.state.broadcaster.running(b.id)
    dur = b.duration_s or 0
    pos = None
    if b.started_at:
        end = as_utc(b.ended_at) if b.ended_at else now
        pos = max(0.0, (end - as_utc(b.started_at)).total_seconds())
        if dur:
            pos = min(pos, dur)
    dests = []
    reach_rows = {r.channel_id: r for r in auth.scope.all(ReachStat, ReachStat.broadcast_id == b.id)}
    for d in auth.scope.all(BroadcastDestination, BroadcastDestination.broadcast_id == b.id, order_by=BroadcastDestination.id):
        ch = auth.scope.get(Channel, d.channel_id)
        detail = d.detail or {}
        live = detail.get("live") or {}
        stale = bool(live.get("at")) and (now - as_utc(datetime.fromisoformat(live["at"]))).total_seconds() > 60
        phase = live.get("phase") or ("ended" if b.status == "completed" else d.status)
        dests.append({
            "channel_id": d.channel_id, "channel": ch.name if ch else "A channel", "provider": ch.provider if ch else "",
            "status": d.status, "phase": phase, "drops": live.get("drops", detail.get("drops", 0)) or 0,
            "off_air_s": live.get("off_air_s", detail.get("off_air_s", 0)) or 0, "behind_s": live.get("behind_s"),
            "watch_url": d.watch_url, "error": d.error, "outcome": detail.get("outcome"), "summary": detail.get("summary"),
            "stale": (stale or (not live.get("at") and pos is not None and pos > 60)) and b.status == "live",
            "missing_video": bool(live.get("missing_video")) and b.status == "live",
            "can_stop": running and phase in {"up", "down", "pending"},
            "can_rejoin": running and phase == "stopped",
            # viewers as the reach reader last saw them (about once a minute); none once it is stale or over
            "viewers": (lambda r: r.live_now if r and b.status == "live" and r.live_checked_at
                        and (now - as_utc(r.live_checked_at)).total_seconds() < 180 else None)(reach_rows.get(d.channel_id)),
            "peak_viewers": reach_rows[d.channel_id].peak_live if d.channel_id in reach_rows else None,
        })
    rows = auth.scope.all(AuditEvent, AuditEvent.subject == str(b.id),
                          AuditEvent.action.in_(["broadcast.destination", "broadcast.status", "broadcast.stop",
                                                 "live.stop_destination", "live.rejoin_destination"]),
                          order_by=AuditEvent.id.desc())
    ids = {e.actor_id for e in rows if e.actor_id}
    people = {u.id: (u.name or u.email.split("@")[0]) for u in auth.scope.db.query(User).filter(User.id.in_(ids))} if ids else {}
    started = as_utc(b.started_at) if b.started_at else None
    log = []
    for e in rows[:60]:
        w = _words(e, people, started)
        if w is None:
            continue
        log.append({"id": e.id, "at": e.at.isoformat(), "t": max(0, round((as_utc(e.at) - started).total_seconds())) if started else None,
                    "tone": "problem" if w[0] in {"dropped", "retrying", "failed", "problem"} else "ok" if w[0] == "back" else "info",
                    "text": w[1]})
    readers = []
    if b.status == "live" and comments.get_settings(auth.scope.db, auth.org_id)["on"]:
        ids = [d.id for d in auth.scope.all(BroadcastDestination, BroadcastDestination.broadcast_id == b.id)]
        readers = [r["channel"] for r in request.app.state.comments.state(ids) if not r["ok"]]
    return {"broadcast": {
        "reader_issues": readers, "id": b.id, "entry_id": b.entry_id, "status": b.status, "title": (title_of(content, auth.scope.get(Revision, b.revision_id)) if content else "") or "Live service",
        "privacy": b.privacy, "duration_s": dur, "position_s": pos, "ended": b.status == "completed", "running": running,
        "started_at": as_utc(b.started_at).isoformat() if b.started_at else None,
        "ends_at": (as_utc(b.started_at) + timedelta(seconds=dur)).isoformat() if b.started_at and dur else None,
        "reason": (b.receipt or {}).get("reason"), "content_id": entry.content_id if entry else None,
        "destinations": dests, "log": log,
        "can_control": running and b.status in ("starting", "live"),
    }}


def _push(request: Request, auth: Auth, entry_id: int, channel_id: int, action: str) -> dict:
    b = auth.scope.one(Broadcast, Broadcast.entry_id == entry_id)
    d = auth.scope.one(BroadcastDestination, BroadcastDestination.broadcast_id == b.id, BroadcastDestination.channel_id == channel_id) if b else None
    if b is None or d is None:
        raise HTTPException(404, "That destination isn't part of this broadcast")
    ch = auth.scope.get(Channel, channel_id)
    auth.scope.db.commit()
    if not request.app.state.broadcaster.control(b.id, channel_id, action):
        raise HTTPException(409, "This broadcast isn't running")
    auth.scope.audit(f"live.{action}_destination", str(b.id), broadcast_id=b.id, channel=ch.name if ch else "", channel_id=channel_id)
    return {"ok": True}


@router.post("/{entry_id}/destinations/{channel_id}/stop")
def stop_one(entry_id: int, channel_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """Stop one destination. The rest keep going, and its event stays open so it can rejoin."""
    return _push(request, auth, entry_id, channel_id, "stop")


@router.post("/{entry_id}/destinations/{channel_id}/rejoin")
def rejoin_one(entry_id: int, channel_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """Put a stopped destination back on air at the service clock."""
    return _push(request, auth, entry_id, channel_id, "rejoin")


# ---- Live comments and prayer requests ----------------------------------------------------------------------
def _comment_row(c: LiveComment, channel: str) -> dict:
    return {"id": c.id, "channel_id": c.channel_id, "channel": channel, "platform": c.platform, "author": c.author, "text": c.text,
            "at": c.posted_at.isoformat() if c.posted_at else c.created_at.isoformat(), "prayer": c.prayer,
            "prayer_sent": bool(c.prayer_sent_at), "reply": ({"state": c.reply_state, "text": c.reply_text, "error": c.reply_error or None,
            "at": c.replied_at.isoformat() if c.replied_at else None} if c.reply_state else None)}


@router.get("/comments")
def read_comments(request: Request, after: int = 0, auth: Auth = Depends(current)):
    """Comments for the service in the control room (newest first). Reading them is off until a person turns it on."""
    b = pick(auth)
    st = comments.get_settings(auth.scope.db, auth.scope.org_id)
    out = {"on": st["on"], "prayer_chat_set": bool(st["prayer_chat_id"]), "units_used": comments.units_used(auth.scope.db, auth.scope.org_id),
           "units_cap": comments.DAILY_UNITS, "reply_units": comments.REPLY_UNITS, "can_reply": False, "comments": [], "readers": []}
    if b is None:
        return out
    out["can_reply"] = b.status == "live"
    if st["on"] and b.status == "live":
        dests = [d.id for d in auth.scope.all(BroadcastDestination, BroadcastDestination.broadcast_id == b.id)]
        out["readers"] = request.app.state.comments.state(dests)
    names = {ch.id: ch.name for ch in auth.scope.all(Channel)}
    rows = auth.scope.all(LiveComment, LiveComment.broadcast_id == b.id, LiveComment.id > after, order_by=LiveComment.id.desc())
    out["comments"] = [_comment_row(c, names.get(c.channel_id, "")) for c in rows[:150]]
    return out


class CommentSettingsIn(BaseModel):
    on: bool | None = None
    prayer_chat_id: str | None = None


@router.put("/comments/settings")
def comment_settings(body: CommentSettingsIn, auth: Auth = Depends(require("schedule.edit"))):
    if body.prayer_chat_id is not None and not auth_can(auth, "alerts.manage"):
        raise HTTPException(403, "Your role can't do that")
    st = comments.save_settings(auth.scope.db, auth.scope.org_id, on=body.on, prayer_chat_id=body.prayer_chat_id)
    auth.scope.audit("live.comments", "", on=st["on"], prayer_chat_set=bool(st["prayer_chat_id"]))
    return {"on": st["on"], "prayer_chat_set": bool(st["prayer_chat_id"])}


def auth_can(auth: Auth, permission: str) -> bool:
    from .. import security

    return security.can(auth.role, permission)


class PrayerIn(BaseModel):
    on: bool


def _comment(auth: Auth, comment_id: int) -> LiveComment:
    c = auth.scope.get(LiveComment, comment_id)
    if c is None:
        raise HTTPException(404, "Not found")
    return c


@router.put("/comments/{comment_id}/prayer")
def mark_prayer(comment_id: int, body: PrayerIn, auth: Auth = Depends(require("schedule.edit"))):
    """A person marks (or unmarks) a comment as a prayer request. The words only suggest; this decides."""
    c = _comment(auth, comment_id)
    c.prayer = body.on
    return {"ok": True, "prayer": c.prayer}


@router.post("/comments/{comment_id}/send-prayer")
def send_prayer(comment_id: int, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """Send one prayer request to the prayer team on Telegram, first name only. Claimed first (a conditional update),
    so two taps can't send it twice; a failed send releases the claim so a person can try again."""
    c = _comment(auth, comment_id)
    st = comments.get_settings(auth.scope.db, auth.scope.org_id)
    cfg, sec = alerts.get_config(auth.scope.db, request.app.state.box, auth.org_id)
    if not st["prayer_chat_id"] or not sec.get("telegram_token"):
        raise HTTPException(409, "Set the prayer team's Telegram chat first (and the Telegram bot in Alerts)")
    claimed = auth.scope.db.execute(update(LiveComment).where(LiveComment.id == c.id, LiveComment.prayer_sent_at.is_(None))
                                    .values(prayer_sent_at=utcnow())).rowcount == 1
    auth.scope.db.commit()
    if not claimed:
        raise HTTPException(409, "Already sent to the prayer team")
    text = f"Prayer request from {comments.first_name(c.author)}:\n{c.text}"
    result = alerts.send_telegram(sec["telegram_token"], st["prayer_chat_id"], text)
    if result != "sent":
        auth.scope.db.execute(update(LiveComment).where(LiveComment.id == c.id).values(prayer_sent_at=None))
        auth.scope.db.commit()
        raise HTTPException(502, f"Telegram didn't take it: {result.removeprefix('failed: ')}")
    auth.scope.audit("live.prayer_sent", str(c.broadcast_id), comment_id=c.id)  # who sent it; never the words
    return {"ok": True}


class ReplyIn(BaseModel):
    text: str
    checked: bool = False  # the person looked at the chat after an unclear answer and it isn't there


@router.post("/comments/{comment_id}/reply")
def reply(comment_id: int, body: ReplyIn, request: Request, auth: Auth = Depends(require("schedule.edit"))):
    """Answer one comment where it was written (YouTube live chat as the channel, or under the Facebook comment as the
    Page). Sent once; see ``comments.send_reply``."""
    c = _comment(auth, comment_id)
    try:
        comments.send_reply(auth.scope.db, request.app.state.comments, request.app.state.box, c, body.text, auth.user.id,
                            checked=body.checked)
    except comments.ReplyError as e:
        auth.scope.audit("live.reply", str(c.broadcast_id), comment_id=c.id, platform=c.platform, outcome=c.reply_state or "refused")
        auth.scope.db.commit()
        raise HTTPException(e.status, str(e)) from e
    auth.scope.audit("live.reply", str(c.broadcast_id), comment_id=c.id, platform=c.platform, outcome="sent")  # never the words
    return _comment_row(c, "")
