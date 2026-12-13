from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import logins
from ..deps import Auth, current, require
from ..models import Broadcast, CalendarEntry, Channel, ContentItem, as_utc, now

router = APIRouter(prefix="/api/channels", tags=["channels"])


class ChannelIn(BaseModel):
    provider: str
    name: str = Field(min_length=1, max_length=200)
    external_id: str = ""
    token: str = ""
    secrets: dict[str, str] = Field(default_factory=dict)  # for kinds that need more than a token (YouTube, custom stream)


class ChannelPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    token: str = ""
    secrets: dict[str, str] = Field(default_factory=dict)  # a new login replaces the old one; left empty it is kept


# Entries a channel can still be taken off, and broadcast states that need the channel's login to finish.
CHANGEABLE = ("scheduled", "held")
RUNNING = ("starting", "live", "finalizing", "recovery_required")


def _row(ch: Channel) -> dict:
    """Never includes the login: it is sealed and stays on the server."""
    return {
        "id": ch.id, "provider": ch.provider, "name": ch.name, "external_id": ch.external_id,
        "external_name": ch.external_name, "status": ch.status, "last_error": ch.last_error,
        "last_checked_at": ch.last_checked_at.isoformat() if ch.last_checked_at else None,
        "has_login": bool(ch.sealed), "removed": ch.status == "removed",
        **logins.view(ch),
    }


def _provider(request: Request, key: str):
    """The adapter for a channel kind: the one that posts, else the one that broadcasts (both share check())."""
    return request.app.state.publisher.providers.get(key) or request.app.state.broadcaster.providers.get(key)


@router.get("/providers")
def providers(request: Request, auth: Auth = Depends(current)):
    posts, live = request.app.state.publisher.providers, request.app.state.broadcaster.providers
    return [
        {"key": k, "label": (posts.get(k) or live[k]).label, "posts": k in posts, "live": k in live,
         "fields": list(getattr(live.get(k) or posts.get(k), "fields", ("token",)))}
        for k in dict.fromkeys([*posts, *live])
    ]


@router.get("")
def list_channels(auth: Auth = Depends(current)):
    return [_row(c) for c in auth.scope.all(Channel, order_by=Channel.id)]


@router.post("", status_code=201)
def add_channel(body: ChannelIn, request: Request, auth: Auth = Depends(require("channels.manage"))):
    if _provider(request, body.provider) is None:
        raise HTTPException(422, "Unknown provider")
    login = {**({"token": body.token} if body.token else {}), **{k: v for k, v in body.secrets.items() if v}}
    ch = auth.scope.add(
        Channel(
            provider=body.provider, name=body.name, external_id="" if body.provider == "wordpress" else body.external_id,
            sealed=request.app.state.box.seal(login) if login else "",
        )
    )
    auth.scope.audit("channel.add", str(ch.id), provider=body.provider)
    return _row(ch)


def _channel(auth: Auth, channel_id: int) -> Channel:
    """A channel that is still connected to this organization. A removed one is kept only for its receipts."""
    ch = auth.scope.get(Channel, channel_id)
    if not ch or ch.status == "removed":
        raise HTTPException(404, "Not found")
    return ch


def _usage(auth: Auth, ch: Channel) -> dict:
    """What removing this channel would touch: entries still to go out to it, and anything on air with it now."""
    upcoming, busy = [], None
    for e in auth.scope.all(CalendarEntry, CalendarEntry.status.in_((*CHANGEABLE, "publishing")), order_by=CalendarEntry.scheduled_at):
        if ch.id not in (e.destinations or []):
            continue
        content = auth.scope.get(ContentItem, e.content_id)
        title = (content.title if content else "") or "Untitled"
        if e.status == "publishing":
            busy = f"“{title}” is being sent to {ch.name} right now"
            continue
        upcoming.append({"id": e.id, "title": title, "scheduled_at": as_utc(e.scheduled_at).isoformat(), "status": e.status,
                         "only_channel": e.destinations == [ch.id],
                         "live": auth.scope.one(Broadcast, Broadcast.entry_id == e.id) is not None})
    for b in auth.scope.all(Broadcast, Broadcast.status.in_(RUNNING)):
        e = auth.scope.get(CalendarEntry, b.entry_id)
        if e and ch.id in (e.destinations or []):
            busy = (f"A broadcast to {ch.name} needs a decision first. Close it, then remove the channel"
                    if b.status == "recovery_required" else f"{ch.name} is on air now. Remove it after the broadcast ends")
    return {"upcoming": upcoming, "busy": busy}


@router.patch("/{channel_id}")
def edit_channel(channel_id: int, body: ChannelPatch, request: Request, auth: Auth = Depends(require("channels.manage"))):
    """Renames a channel or replaces its login. A new login must be checked again before anything goes to it,
    and it must still point at the same account (the check refuses a different one)."""
    ch = _channel(auth, channel_id)
    if body.name is not None:
        ch.name = body.name.strip() or ch.name
    login = {**({"token": body.token} if body.token else {}), **{k: v for k, v in body.secrets.items() if v}}
    if login:
        ch.sealed = request.app.state.box.seal(login)
        ch.status, ch.last_error = "unchecked", None
        ch.login_expires_at = ch.login_expiry_kind = ch.login_expiry_checked_at = None  # asked again with the new login
    auth.scope.audit("channel.edit", str(ch.id), renamed=body.name is not None, new_login=bool(login))
    return _row(ch)


@router.get("/{channel_id}/usage")
def channel_usage(channel_id: int, auth: Auth = Depends(require("channels.manage"))):
    return _usage(auth, _channel(auth, channel_id))


@router.delete("/{channel_id}")
def remove_channel(channel_id: int, request: Request, auth: Auth = Depends(require("channels.manage"))):
    """Disconnects a channel. Entries still to go out lose it; one that had only this channel is cancelled. Its
    login is erased. Receipts of what was already sent keep its name, so the row stays, marked removed.
    Nothing is removed while it is on air or being sent to."""
    ch = _channel(auth, channel_id)
    use = _usage(auth, ch)
    if use["busy"]:
        raise HTTPException(409, use["busy"])
    bcaster = request.app.state.broadcaster
    changed = cancelled = 0
    for u in use["upcoming"]:
        e = auth.scope.get(CalendarEntry, u["id"])
        e.destinations = [c for c in e.destinations if c != ch.id]
        if not e.destinations:
            e.status, e.note = "cancelled", f"Cancelled because its only channel, {ch.name}, was removed"
            cancelled += 1
        else:
            changed += 1
        bcaster.sync_entry(auth.scope, e)  # a primed live event on this channel is taken down while the login still works
    ch.sealed, ch.status, ch.last_error = "", "removed", None
    auth.scope.audit("channel.remove", str(ch.id), provider=ch.provider, entries_changed=changed, entries_cancelled=cancelled)
    return {"ok": True, "entries_changed": changed, "entries_cancelled": cancelled}


@router.post("/{channel_id}/check")
def check_channel(channel_id: int, request: Request, auth: Auth = Depends(require("channels.manage"))):
    """Asks the platform who this login is. A login that points at a different account is refused."""
    ch = _channel(auth, channel_id)
    prov = _provider(request, ch.provider)
    try:
        found = prov.check(ch, request.app.state.box.open(ch.sealed))
        if ch.external_id and str(found.get("external_id")) != str(ch.external_id):
            ch.status = "error"
            ch.last_error = f"This login now points at {found.get('external_name')}, not {ch.external_name or ch.name}. Reconnect it."
        else:
            ch.status, ch.last_error = "connected", None
            ch.external_id = ch.external_id or str(found.get("external_id") or "")
            ch.external_name = found.get("external_name") or ch.external_name
    except Exception as e:  # any failure means a person must look before the next send
        ch.status, ch.last_error = "error", str(e)[:500]
    ch.last_checked_at = now()
    logins.refresh(auth.scope.db, request.app.state.box, ch)  # when the login ends, if the platform says
    return _row(ch)
