from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..deps import Auth, current, require
from ..models import Channel, now

router = APIRouter(prefix="/api/channels", tags=["channels"])


class ChannelIn(BaseModel):
    provider: str
    name: str = Field(min_length=1, max_length=200)
    external_id: str = ""
    token: str = ""
    secrets: dict[str, str] = Field(default_factory=dict)  # for kinds that need more than a token (YouTube, custom stream)


def _row(ch: Channel) -> dict:
    """Never includes the login: it is sealed and stays on the server."""
    return {
        "id": ch.id, "provider": ch.provider, "name": ch.name, "external_id": ch.external_id,
        "external_name": ch.external_name, "status": ch.status, "last_error": ch.last_error,
        "last_checked_at": ch.last_checked_at.isoformat() if ch.last_checked_at else None,
        "has_login": bool(ch.sealed),
    }


def _provider(request: Request, key: str):
    """The adapter for a channel kind: the one that posts, else the one that broadcasts (both share check())."""
    return request.app.state.publisher.providers.get(key) or request.app.state.broadcaster.providers.get(key)


@router.get("/providers")
def providers(request: Request, auth: Auth = Depends(current)):
    posts, live = request.app.state.publisher.providers, request.app.state.broadcaster.providers
    return [
        {"key": k, "label": (posts.get(k) or live[k]).label, "posts": k in posts, "live": k in live,
         "fields": list(getattr(live.get(k), "fields", ("token",)))}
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
            provider=body.provider, name=body.name, external_id=body.external_id,
            sealed=request.app.state.box.seal(login) if login else "",
        )
    )
    auth.scope.audit("channel.add", str(ch.id), provider=body.provider)
    return _row(ch)


@router.post("/{channel_id}/check")
def check_channel(channel_id: int, request: Request, auth: Auth = Depends(require("channels.manage"))):
    """Asks the platform who this login is. A login that points at a different account is refused."""
    ch = auth.scope.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "Not found")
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
    return _row(ch)
