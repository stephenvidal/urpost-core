"""YouTube Live: ported from the publisher that ran live for the church (pkg/vps_publisher.py).

Proven sequence (2026-09-13 hidden tests and every Saturday since):
  prime:   liveBroadcasts.insert (scheduled, privacy, description) → liveStreams.insert → bind
  go live: start pushing FIRST, wait for the stream to report "active", then
           transition → testing, wait until it settles, transition → live
           (ready→live is rejected, and testing→live too fast gives invalidTransition)
  end:     transition → complete, which turns it into a replay
Gotchas kept: scheduledStartTime must be in the near future; DELETE returns 204 with no body.
"""

from __future__ import annotations

import time
from urllib.parse import urlencode
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from ..platforms import ProviderError, http
from .providers import BroadcastCtx, Provider

API = "https://www.googleapis.com/youtube/v3"
TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPES = "https://www.googleapis.com/auth/youtube"
PRIVACY = {"public", "unlisted", "private"}


def auth_url(client_id: str, redirect_uri: str, state: str) -> str:
    return AUTH_URL + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": state,
    })


def exchange_code(client_id: str, client_secret: str, code: str, redirect_uri: str) -> dict[str, Any]:
    with http.client() as c:
        r = c.post(TOKEN_URL, data={"code": code, "client_id": client_id, "client_secret": client_secret,
                                    "redirect_uri": redirect_uri, "grant_type": "authorization_code"})
    if r.status_code != 200:
        raise ProviderError(f"Google sign-in failed: {http.describe_error(r)}", retryable=False)
    tok = r.json()
    if not tok.get("refresh_token"):
        raise ProviderError("Google didn't return a long-lived token. Remove urPost's access in your Google account "
                            "settings and connect again.", retryable=False)
    return tok


def access_token(secrets: dict[str, Any]) -> str:
    with http.client(30) as c:
        r = c.post(TOKEN_URL, data={"client_id": secrets.get("client_id"), "client_secret": secrets.get("client_secret"),
                                    "refresh_token": secrets.get("refresh_token"), "grant_type": "refresh_token"})
    if r.status_code != 200:
        raise ProviderError(f"YouTube sign-in has expired or was revoked ({http.describe_error(r)}). Reconnect the channel.",
                            retryable=False)
    return r.json()["access_token"]


def call(method: str, path: str, token: str, *, params: dict | None = None, body: dict | None = None) -> dict[str, Any]:
    with http.client() as c:
        r = c.request(method, f"{API}/{path}", params=params, json=body, headers={"Authorization": f"Bearer {token}"})
    if r.status_code >= 400:
        raise ProviderError(f"YouTube {path}: {http.describe_error(r)}", retryable=r.status_code >= 500)
    return r.json() if r.content else {}  # DELETE answers 204 with no body


def chat_id(token: str, broadcast_id: str) -> str | None:
    """The live chat of a broadcast (1 quota unit)."""
    r = call("GET", "liveBroadcasts", token, params={"part": "snippet", "id": broadcast_id})
    return ((r.get("items") or [{}])[0].get("snippet") or {}).get("liveChatId")


def chat_messages(token: str, live_chat_id: str, page_token: str | None) -> dict[str, Any]:
    """One page of chat (5 quota units). Returns messages, the token for the next page and how long YouTube asks to wait."""
    params = {"liveChatId": live_chat_id, "part": "snippet,authorDetails", "maxResults": 200}
    if page_token:
        params["pageToken"] = page_token
    r = call("GET", "liveChat/messages", token, params=params)
    msgs = []
    for it in r.get("items", []):
        sn = it.get("snippet") or {}
        if sn.get("type") != "textMessageEvent" or sn.get("hasDisplayContent") is False:
            continue
        msgs.append({"id": it.get("id"), "author": (it.get("authorDetails") or {}).get("displayName", ""),
                     "text": (sn.get("textMessageDetails") or {}).get("messageText") or sn.get("displayMessage") or "",
                     "at": sn.get("publishedAt")})
    return {"messages": msgs, "next": r.get("nextPageToken"), "wait_s": (r.get("pollingIntervalMillis") or 0) / 1000}


def send_chat(token: str, live_chat_id: str, text: str) -> str:
    """Post one message to a live chat as the channel (50 quota units; the channel's "youtube" sign-in covers it).
    Returns the new message id. Not retried here: the caller decides what an unclear answer means."""
    r = call("POST", "liveChat/messages", token, params={"part": "snippet"},
             body={"snippet": {"liveChatId": live_chat_id, "type": "textMessageEvent", "textMessageDetails": {"messageText": text}}})
    return str(r.get("id") or "")


def _int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def video_stats(token: str, video_id: str) -> dict[str, Any]:
    """Reach of one video or live event (1 quota unit): viewers right now while it is live, and its views, likes and
    comments. A number YouTube hides (a channel can hide likes or viewer counts) comes back as None."""
    r = call("GET", "videos", token, params={"part": "statistics,liveStreamingDetails", "id": video_id})
    items = r.get("items") or []
    if not items:
        raise ProviderError("YouTube doesn't have that video any more", retryable=False)
    st, live = items[0].get("statistics") or {}, items[0].get("liveStreamingDetails") or {}
    return {"live_now": _int(live.get("concurrentViewers")), "views": _int(st.get("viewCount")),
            "likes": _int(st.get("likeCount")), "comments": _int(st.get("commentCount"))}


def my_channel(token: str) -> dict[str, Any]:
    ch = call("GET", "channels", token, params={"part": "snippet,statistics", "mine": "true"})
    items = ch.get("items") or []
    if not items:
        raise ProviderError("This Google account has no YouTube channel", retryable=False)
    item = items[0]
    return {"external_id": item["id"], "external_name": item["snippet"]["title"],
            "info": {"subscribers": item.get("statistics", {}).get("subscriberCount"),
                     "thumbnail": item["snippet"].get("thumbnails", {}).get("default", {}).get("url")}}


THUMBNAILS = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"


def set_thumbnail(token: str, video_id: str, path, mime: str | None) -> str:  # noqa: ANN001
    """Puts a picture on a video or live event. Returns "set" or why not; a thumbnail never fails what it decorates.
    YouTube takes JPEG or PNG up to 2 MB, and only on channels allowed custom thumbnails (a verified phone number)."""
    from ..thumbnail_fit import LIMIT, MAX_INPUT, convert
    from fastapi import HTTPException
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_INPUT + 1)
    except OSError:
        return "not set: the picture is missing from the library"
    if len(data) >= LIMIT:
        try:
            data, mime = convert(data, mime or "image/jpeg")
        except HTTPException:
            return "not set: YouTube takes thumbnails up to 2 MB"
    try:
        with http.client(60) as c:
            r = c.post(THUMBNAILS, params={"videoId": video_id}, content=data,
                       headers={"authorization": f"Bearer {token}", "content-type": mime or "image/jpeg"})
    except httpx.HTTPError as e:
        return f"not set: {type(e).__name__}"
    return "set" if r.status_code < 400 else f"not set: {http.describe_error(r)}"


def _lifecycle(token: str, broadcast_id: str) -> str:
    d = call("GET", "liveBroadcasts", token, params={"id": broadcast_id, "part": "status"})
    items = d.get("items") or []
    return items[0]["status"]["lifeCycleStatus"].lower() if items else "missing"


class YouTubeProvider(Provider):
    key, label = "youtube", "YouTube"
    fields = ("client_id", "client_secret", "refresh_token")
    primes_early = True
    poll_s = 2.0  # tests shorten this

    def check(self, ch, secrets):
        return my_channel(access_token(secrets))

    def prime(self, ch, secrets, ctx: BroadcastCtx):
        token = access_token(secrets)
        privacy = ctx.privacy if ctx.privacy in PRIVACY else "public"
        start = max(ctx.publish_at, datetime.now(timezone.utc) + timedelta(minutes=2))
        snippet = {"title": ctx.title[:100], "scheduledStartTime": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        if ctx.description:
            snippet["description"] = ctx.description[:5000]
        status = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}
        # We decide when the broadcast ends, so a dropped connection never ends it early.
        details = {"enableAutoStart": False, "enableAutoStop": False}
        try:
            b = call("POST", "liveBroadcasts", token, params={"part": "id,snippet,status,contentDetails"},
                     body={"snippet": snippet, "status": status, "contentDetails": details})
        except ProviderError:
            # A description rejection must not cost us the destination: create without it.
            snippet.pop("description", None)
            b = call("POST", "liveBroadcasts", token, params={"part": "id,snippet,status"}, body={"snippet": snippet, "status": status})
        s = call("POST", "liveStreams", token, params={"part": "id,snippet,cdn"},
                 body={"snippet": {"title": f"urPost {ctx.ref}"},
                       "cdn": {"frameRate": "variable", "ingestionType": "rtmp", "resolution": "variable"}})
        ing = s.get("cdn", {}).get("ingestionInfo", {})
        key = ing.get("streamName")
        urls = [f"{host}/{key}" for host in (ing.get("rtmpsIngestionAddress"), ing.get("ingestionAddress"),
                                              ing.get("rtmpsBackupIngestionAddress"), ing.get("backupIngestionAddress")) if host]
        if not urls or not key:
            raise ProviderError("YouTube didn't return a stream address")
        call("POST", "liveBroadcasts/bind", token, params={"id": b["id"], "streamId": s["id"], "part": "id"})
        thumb = {"thumbnail": set_thumbnail(token, b["id"], ctx.thumbnail_path, ctx.thumbnail_mime)} if ctx.thumbnail_path else {}
        return {**thumb, "external_id": b["id"], "watch_url": f"https://www.youtube.com/watch?v={b['id']}",
                "secret": {"stream_url": urls[0], "alt_urls": urls[1:], "stream_id": s["id"]}}

    def backup_targets(self, state):
        # YouTube's backup ingest takes the same stream at the same time and switches over by itself.
        return [u for u in (state.get("alt_urls") or []) if "backup=1" in u or "://b." in u]

    def targets(self, state, primary):
        # Secure first, then plain RTMP, then YouTube's backup ingest (it switches over by itself).
        return list(dict.fromkeys([primary, *(state.get("alt_urls") or [])]))

    def preflight(self, ch, secrets, state, ctx):
        label = "the YouTube event is ready"
        if not state.get("external_id") or not state.get("stream_id"):
            return [{"label": label, "ok": False, "detail": "It isn't set up yet. Setting it up now.", "reprime": True}]
        token = access_token(secrets)
        stage = _lifecycle(token, state["external_id"])
        if stage in {"complete", "revoked", "missing"}:
            return [{"label": label, "ok": False, "reprime": True,
                     "detail": f"It was {'removed' if stage == 'missing' else 'ended'} on YouTube. Setting up a new one (the link changes)."}]
        ls = call("GET", "liveStreams", token, params={"id": state["stream_id"], "part": "status"})
        if not ls.get("items"):
            return [{"label": label, "ok": False, "detail": "Its stream key was removed. Setting it up again.", "reprime": True}]
        return [{"label": label, "ok": True, "detail": f"{stage}; {state.get('watch_url') or ''}".strip("; ")}]

    def test_target(self, state):
        return state.get("stream_url")

    def health(self, ch, secrets, state):
        if not state.get("stream_id"):
            return None
        ls = call("GET", "liveStreams", access_token(secrets), params={"id": state["stream_id"], "part": "status"})
        if not ls.get("items"):
            return None
        return ls["items"][0]["status"].get("streamStatus") == "active"

    def recover(self, ch, secrets, state, ctx):
        bid = state.get("external_id")
        token = access_token(secrets)
        if bid and _lifecycle(token, bid) not in {"complete", "revoked", "missing"}:
            return None  # the event is still there; keep pushing to it
        res = self.prime(ch, secrets, ctx)  # it ended on YouTube's side: a new event, a new link
        return {"target": res["secret"]["stream_url"], "external_id": res["external_id"], "watch_url": res["watch_url"],
                "secret": res["secret"]}

    def go_live(self, ch, secrets, state, ctx):
        if not state.get("external_id") or not state.get("stream_url"):
            res = self.prime(ch, secrets, ctx)  # wasn't primed (or priming failed): set it up now
            state.update(res["secret"], external_id=res["external_id"])
            return {"target": res["secret"]["stream_url"], "external_id": res["external_id"], "watch_url": res["watch_url"],
                    "secret": res["secret"]}
        if ctx.description:  # re-assert the approved text, in case it changed after priming
            try:
                token = access_token(secrets)
                cur = call("GET", "liveBroadcasts", token, params={"id": state["external_id"], "part": "snippet"})
                if cur.get("items"):
                    sn = cur["items"][0]["snippet"]
                    call("PUT", "liveBroadcasts", token, params={"part": "snippet"},
                         body={"id": state["external_id"], "snippet": {"title": sn["title"], "description": ctx.description[:5000],
                                                                      "scheduledStartTime": sn["scheduledStartTime"]}})
            except ProviderError:
                pass  # a description failure never drops the destination
        return {"target": state["stream_url"]}

    def after_push_started(self, ch, secrets, state, ctx, log):
        token = access_token(secrets)
        bid, sid = state["external_id"], state.get("stream_id")
        stage = _lifecycle(token, bid)
        if stage in {"live", "livestarting"}:  # a reconnect or a hub restart: already on air
            state["went_live"] = True
            log("yt_already_live", {})
            return
        if stage in {"complete", "revoked", "missing"}:
            raise ProviderError(f"YouTube event is {stage}")
        active = False
        for _ in range(90):
            time.sleep(self.poll_s)
            try:
                ls = call("GET", "liveStreams", token, params={"id": sid, "part": "status"})
                if ls.get("items") and ls["items"][0]["status"].get("streamStatus") == "active":
                    active = True
                    break
            except ProviderError:
                pass
        log("yt_stream_active", {"active": active})
        if not active:
            raise ProviderError("YouTube never saw the video arrive")
        if _lifecycle(token, bid) != "testing":
            call("POST", "liveBroadcasts/transition", token, params={"id": bid, "broadcastStatus": "testing", "part": "id,status"})
            for _ in range(15):
                if _lifecycle(token, bid) == "testing":
                    break
                time.sleep(self.poll_s)
        call("POST", "liveBroadcasts/transition", token, params={"id": bid, "broadcastStatus": "live", "part": "id,status"})
        state["went_live"] = True
        log("yt_live", {})

    def finish(self, ch, secrets, state, ctx):
        bid = state.get("external_id")
        if not bid:
            return
        token = access_token(secrets)
        if _lifecycle(token, bid) in {"live", "livestarting", "testing"}:
            call("POST", "liveBroadcasts/transition", token, params={"id": bid, "broadcastStatus": "complete", "part": "id,status"})

    def cancel(self, ch, secrets, state):
        token = access_token(secrets)
        if state.get("external_id"):
            call("DELETE", "liveBroadcasts", token, params={"id": state["external_id"]})
        if state.get("stream_id"):
            call("DELETE", "liveStreams", token, params={"id": state["stream_id"]})
