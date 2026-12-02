"""Connecting YouTube and Facebook with their own sign-in.

Each organization registers its own Google and Facebook app once (in their developer consoles) and enters the
client id and secret here; urPost then runs the normal sign-in. The redirect address to register is shown in
Channels. Every sign-in link carries a sealed, expiring state naming the person and organization that began it,
and the callback only completes for that same signed-in person.
"""

from __future__ import annotations

import secrets as pysecrets
import time
from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from .. import security
from ..broadcast import facebook, youtube
from ..deps import Auth, current, require
from ..models import Channel, OAuthApp, PendingPick, as_utc, now
from ..platforms import ProviderError
from .channels import _row

router = APIRouter(tags=["connect"])
STATE_TTL_S = 900


def _base(request: Request) -> str:
    return (request.app.state.settings.public_url or str(request.base_url)).rstrip("/")


def _redirect_uri(request: Request, provider: str) -> str:
    return f"{_base(request)}/api/oauth/{provider}/callback"


def _state(request: Request, auth: Auth) -> str:
    return request.app.state.box.seal({"u": auth.user.id, "o": auth.org_id, "exp": time.time() + STATE_TTL_S,
                                       "n": pysecrets.token_hex(8)})


def _check_state(request: Request, auth: Auth, state: str) -> None:
    data = request.app.state.box.open(state) if state else {}
    if not data or data.get("exp", 0) < time.time():
        raise ProviderError("This sign-in link expired. Start connecting again.", retryable=False)
    if data.get("u") != auth.user.id or data.get("o") != auth.org_id:
        raise ProviderError("That sign-in was started by someone else. Start connecting again.", retryable=False)


def _back(**params: str) -> RedirectResponse:
    return RedirectResponse(f"/?{urlencode(params)}", status_code=303)


def _app(request: Request, auth: Auth, provider: str) -> tuple[OAuthApp | None, dict]:
    row = auth.scope.one(OAuthApp, OAuthApp.provider == provider)
    return row, (request.app.state.box.open(row.sealed) if row and row.sealed else {})


def _save_channel(request: Request, auth: Auth, provider: str, external_id: str, external_name: str, login: dict) -> Channel:
    """Connecting the same account again refreshes its login instead of adding a duplicate."""
    ch = auth.scope.one(Channel, Channel.provider == provider, Channel.external_id == external_id)
    if ch is None:
        ch = auth.scope.add(Channel(provider=provider, name=external_name, external_id=external_id))
    ch.external_name = external_name
    ch.sealed = request.app.state.box.seal(login)
    ch.status, ch.last_error, ch.last_checked_at = "connected", None, now()
    ch.login_expires_at = ch.login_expiry_kind = ch.login_expiry_checked_at = None  # the watcher asks about the new login
    auth.scope.audit("channel.connect", str(ch.id), provider=provider)
    return ch


# ---- App credentials ---------------------------------------------------------------------------

class GoogleApp(BaseModel):
    client_id: str = Field(min_length=10, max_length=300)
    client_secret: str = Field(min_length=6, max_length=300)


class FacebookApp(BaseModel):
    app_id: str = Field(min_length=5, max_length=100)
    app_secret: str = Field(min_length=6, max_length=300)


@router.get("/api/connect/apps")
def apps(request: Request, auth: Auth = Depends(require("channels.manage"))):
    g, f = _app(request, auth, "google")[0], _app(request, auth, "facebook")[0]
    return {
        "google": {"configured": bool(g and g.sealed), "client_id": g.client_id if g else None},
        "facebook": {"configured": bool(f and f.sealed), "app_id": f.client_id if f else None},
        "redirect_uris": {"google": _redirect_uri(request, "google"), "facebook": _redirect_uri(request, "facebook")},
    }


def _set_app(request: Request, auth: Auth, provider: str, client_id: str, secret: str) -> dict:
    row = auth.scope.one(OAuthApp, OAuthApp.provider == provider) or auth.scope.add(OAuthApp(provider=provider))
    row.client_id = client_id.strip()
    row.sealed = request.app.state.box.seal({"client_secret": secret.strip()})
    auth.scope.audit("oauth_app.set", provider)
    return {"configured": True}


@router.put("/api/connect/apps/google")
def set_google(body: GoogleApp, request: Request, auth: Auth = Depends(require("channels.manage"))):
    return _set_app(request, auth, "google", body.client_id, body.client_secret)


@router.put("/api/connect/apps/facebook")
def set_facebook(body: FacebookApp, request: Request, auth: Auth = Depends(require("channels.manage"))):
    return _set_app(request, auth, "facebook", body.app_id, body.app_secret)


@router.delete("/api/connect/apps/{provider}")
def remove_app(provider: str, auth: Auth = Depends(require("channels.manage"))):
    """Forgets the Google or Facebook app details. Channels already connected keep working: each holds its own
    login. Connecting another channel by sign-in needs the app details again."""
    if provider not in ("google", "facebook"):
        raise HTTPException(404, "Not found")
    row = auth.scope.one(OAuthApp, OAuthApp.provider == provider)
    if row:
        auth.scope.db.delete(row)
        auth.scope.audit("oauth_app.remove", provider)
    return {"configured": False}


# ---- YouTube -------------------------------------------------------------------------------------

@router.post("/api/connect/youtube/start")
def youtube_start(request: Request, auth: Auth = Depends(require("channels.manage"))):
    row, sec = _app(request, auth, "google")
    if not sec.get("client_secret"):
        raise HTTPException(409, "Add your Google app's client ID and secret first")
    return {"url": youtube.auth_url(row.client_id, _redirect_uri(request, "google"), _state(request, auth))}


@router.get("/api/oauth/google/callback")
def google_callback(request: Request, state: str = "", code: str = "", error: str = "", auth: Auth = Depends(current)):
    if error:
        return _back(error=f"Google sign-in was canceled ({error})")
    try:
        if not security.can(auth.role, "channels.manage"):
            raise ProviderError("Your role can't connect channels", retryable=False)
        _check_state(request, auth, state)
        row, sec = _app(request, auth, "google")
        if row is None or not sec.get("client_secret"):
            raise ProviderError("Add your Google app first", retryable=False)
        tok = youtube.exchange_code(row.client_id, sec["client_secret"], code, _redirect_uri(request, "google"))
        me = youtube.my_channel(tok["access_token"])
        ch = _save_channel(request, auth, "youtube", me["external_id"], me["external_name"],
                           {"client_id": row.client_id, "client_secret": sec["client_secret"], "refresh_token": tok["refresh_token"]})
        if tok.get("refresh_token_expires_in"):  # only when the Google app is in Testing mode: the login ends in 7 days
            ch.login_expires_at = now() + timedelta(seconds=int(tok["refresh_token_expires_in"]))
            ch.login_expiry_kind, ch.login_expiry_checked_at = "google_testing", now()
        return _back(connected=f"YouTube: {me['external_name']}")
    except ProviderError as e:
        auth.scope.db.rollback()
        return _back(error=str(e))


# ---- Facebook ------------------------------------------------------------------------------------

class FacebookToken(BaseModel):
    page_id: str = Field(min_length=3, max_length=40, pattern=r"^\d+$")
    token: str = Field(min_length=20, max_length=1000)


class FacebookPick(BaseModel):
    pending: str
    page_id: str


@router.post("/api/connect/facebook/start")
def facebook_start(request: Request, auth: Auth = Depends(require("channels.manage"))):
    row, sec = _app(request, auth, "facebook")
    if not sec.get("client_secret"):
        raise HTTPException(409, "Add your Facebook app's ID and secret first, or paste a Page token")
    return {"url": facebook.auth_url(row.client_id, _redirect_uri(request, "facebook"), _state(request, auth))}


def _connect_page(request: Request, auth: Auth, page_id: str, page_token: str) -> tuple[Channel, str | None]:
    """Connects the Page, and the Instagram account linked to it when there is one (it posts with the Page's token)."""
    ident = facebook.page_identity(page_id, page_token)
    ch = _save_channel(request, auth, "facebook", ident["external_id"], ident["external_name"],
                       {"token": page_token, "page_id": ident["external_id"]})
    try:
        ig = facebook.instagram_account(page_id, page_token)
    except ProviderError:
        ig = None  # the Page is connected either way; Instagram can be added later
    if ig and ig.get("id"):
        name = f"@{ig['username']}" if ig.get("username") else (ig.get("name") or "Instagram")
        _save_channel(request, auth, "instagram", str(ig["id"]), name, {"token": page_token})
        return ch, name
    return ch, None


@router.get("/api/oauth/facebook/callback")
def facebook_callback(request: Request, state: str = "", code: str = "", error: str = "", auth: Auth = Depends(current)):
    if error:
        return _back(error=f"Facebook sign-in was canceled ({error})")
    try:
        if not security.can(auth.role, "channels.manage"):
            raise ProviderError("Your role can't connect channels", retryable=False)
        _check_state(request, auth, state)
        row, sec = _app(request, auth, "facebook")
        if row is None or not sec.get("client_secret"):
            raise ProviderError("Add your Facebook app first", retryable=False)
        user_token = facebook.exchange_code(row.client_id, sec["client_secret"], code, _redirect_uri(request, "facebook"))
        found = facebook.pages(user_token)
        if not found:
            return _back(error="That Facebook login doesn't manage any Pages")
        if len(found) == 1:  # the token /me/accounts hands back already belongs to the Page
            ch, ig = _connect_page(request, auth, found[0]["id"], found[0]["access_token"])
            return _back(connected=_connected_label(ch, ig))
        nonce = pysecrets.token_urlsafe(12)
        auth.scope.add(PendingPick(
            nonce=nonce, expires_at=now() + timedelta(seconds=STATE_TTL_S),
            pages=[{"id": p["id"], "name": p["name"]} for p in found],
            sealed=request.app.state.box.seal({p["id"]: p["access_token"] for p in found})))
        return _back(fbpick=nonce)
    except ProviderError as e:
        auth.scope.db.rollback()
        return _back(error=str(e))


def _connected_label(ch: Channel, ig: str | None) -> str:
    return f"Facebook: {ch.external_name}" + (f" and Instagram {ig}" if ig else "")


def _pending(auth: Auth, nonce: str) -> PendingPick:
    row = auth.scope.one(PendingPick, PendingPick.nonce == nonce)
    if row is None or as_utc(row.expires_at) < now():
        raise HTTPException(410, "That choice expired. Connect Facebook again.")
    return row


@router.get("/api/connect/facebook/pending/{nonce}")
def facebook_pending(nonce: str, auth: Auth = Depends(require("channels.manage"))):
    return {"pages": _pending(auth, nonce).pages}


@router.post("/api/connect/facebook/pick")
def facebook_pick(body: FacebookPick, request: Request, auth: Auth = Depends(require("channels.manage"))):
    row = _pending(auth, body.pending)
    tokens = request.app.state.box.open(row.sealed)
    if body.page_id not in tokens:
        raise HTTPException(400, "Pick one of the listed Pages")
    try:
        ch, _ = _connect_page(request, auth, body.page_id, tokens[body.page_id])
    except ProviderError as e:
        raise HTTPException(400, str(e))
    auth.scope.db.delete(row)
    return _row(ch)


@router.post("/api/connect/facebook/token")
def facebook_token(body: FacebookToken, request: Request, auth: Auth = Depends(require("channels.manage"))):
    """For a long-lived Page or system-user token you already have."""
    try:
        ch, _ = _connect_page(request, auth, body.page_id, facebook.page_token(body.page_id, body.token.strip()))
    except ProviderError as e:
        raise HTTPException(400, str(e))
    return _row(ch)
