"""Facebook Page live video: ported from the publisher that ran live (pkg/vps_publisher.py).

What the live runs taught:
  * live_videos needs a PAGE token, not a user or system-user token: exchange via /me/accounts.
  * SCHEDULED_LIVE is deprecated (#100). Create with status=UNPUBLISHED, then set LIVE_NOW at showtime.
  * An UNPUBLISHED video with no ingest decays to a replay after ~30 minutes, so it is created
    minutes before going live instead of a day ahead, and still self-heals if it finds it dead.
  * End with end_live_video=true so it saves as a replay.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlencode

import httpx

from ..platforms import ProviderError, http
from .providers import Provider

VERSION = "v26.0"
GRAPH = f"https://graph.facebook.com/{VERSION}"
DIALOG = f"https://www.facebook.com/{VERSION}/dialog/oauth"
END_RETRY_S = (4, 10)  # waits between tries at ending a live video (three tries in all)
ENDED = {"LIVE_STOPPED", "VOD", "PROCESSING"}  # Facebook's statuses once a live video has stopped
SCOPES = "pages_show_list,pages_read_engagement,pages_manage_engagement,pages_manage_posts,publish_video,instagram_basic,instagram_content_publish"


def auth_url(app_id: str, redirect_uri: str, state: str) -> str:
    return DIALOG + "?" + urlencode({"client_id": app_id, "redirect_uri": redirect_uri, "state": state, "scope": SCOPES,
                                     "response_type": "code"})


def _send(method: str, url: str, **kw: Any) -> httpx.Response:
    """Graph calls sometimes stall at showtime: wait longer and try once more before giving up."""
    for timeout in (30, 60):
        try:
            with http.client(timeout) as c:
                return c.request(method, url, **kw)
        except httpx.TimeoutException:
            continue
    raise ProviderError("Facebook didn't answer in time (tried twice)", retryable=True)


def _get(path: str, params: dict[str, Any]) -> dict[str, Any]:
    r = _send("GET", f"{GRAPH}/{path}", params=params)
    if r.status_code >= 400:
        raise ProviderError(f"Facebook: {http.describe_error(r)}", retryable=r.status_code >= 500)
    return r.json()


def _post(path: str, data: dict[str, Any], method: str = "POST") -> dict[str, Any]:
    r = _send(method, f"{GRAPH}/{path}", data=data)
    if r.status_code >= 400:
        raise ProviderError(f"Facebook: {http.describe_error(r)}", retryable=r.status_code >= 500)
    return r.json() if r.content else {}


def exchange_code(app_id: str, app_secret: str, code: str, redirect_uri: str) -> str:
    """Code, then a short-lived user token, then a long-lived one (whose page tokens don't expire)."""
    short = _get("oauth/access_token", {"client_id": app_id, "client_secret": app_secret, "redirect_uri": redirect_uri, "code": code})
    long = _get("oauth/access_token", {"grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": app_secret,
                                       "fb_exchange_token": short["access_token"]})
    return long["access_token"]


def pages(user_token: str) -> list[dict[str, Any]]:
    data = _get("me/accounts", {"access_token": user_token, "fields": "id,name,access_token,tasks", "limit": 100})
    return [p for p in data.get("data", []) if p.get("access_token")]


def page_token(page_id: str, token: str) -> str:
    """Accept a page token, or exchange a user/system-user token for the page's own token."""
    if token:
        identity = _get("me", {"fields": "id", "access_token": token})
        if str(identity.get("id")) == str(page_id):
            return token  # /me/accounts is only valid for user/system-user identities.
    for p in pages(token) if token else []:
        if str(p["id"]) == str(page_id):
            return p["access_token"]
    ex = _get(page_id, {"fields": "access_token", "access_token": token})
    if ex.get("access_token"):
        return ex["access_token"]
    return token  # it may already be the page's token


def page_identity(page_id: str, token: str) -> dict[str, Any]:
    p = _get(page_id, {"fields": "id,name,picture", "access_token": token})
    return {"external_id": str(p["id"]), "external_name": p.get("name"),
            "info": {"picture": (p.get("picture") or {}).get("data", {}).get("url")}}


def instagram_account(page_id: str, page_token: str) -> dict[str, Any] | None:
    """The Instagram professional account linked to a Facebook Page, if there is one."""
    data = _get(page_id, {"fields": "instagram_business_account{id,username,name}", "access_token": page_token})
    return data.get("instagram_business_account")


def live_comments(video_id: str, ptok: str) -> list[dict[str, Any]]:
    """Recent comments on a live video, oldest first."""
    r = _get(f"{video_id}/comments", {"filter": "stream", "live_filter": "no_filter", "order": "chronological", "limit": 100,
                                      "fields": "id,message,from{name},created_time", "access_token": ptok})
    return [{"id": c["id"], "author": (c.get("from") or {}).get("name", ""), "text": c.get("message", ""), "at": c.get("created_time")}
            for c in r.get("data", []) if c.get("message")]


def reply_comment(comment_id: str, ptok: str, text: str) -> str:
    """Reply to one comment as the Page (needs ``pages_manage_engagement``). Sent once, never retried here: a stall
    could still have posted it, so the caller treats it as unclear."""
    with http.client(30) as c:
        r = c.post(f"{GRAPH}/{comment_id}/comments", data={"message": text, "access_token": ptok})
    if r.status_code >= 400:
        raise ProviderError(f"Facebook: {http.describe_error(r)}", retryable=r.status_code >= 500)
    return str((r.json() if r.content else {}).get("id") or "")


def _total(v: Any) -> int | None:
    try:
        return int(((v or {}).get("summary") or {}).get("total_count"))
    except (TypeError, ValueError, AttributeError):
        return None


def live_stats(live_id: str, ptok: str) -> dict[str, Any]:
    """Reach of a Page live video: viewers right now ("live_views", only while it is live), its comments and reactions,
    and the id of the video it becomes, whose views are read with ``video_views`` afterwards."""
    r = _get(live_id, {"fields": "live_views,status,video,comments.limit(0).summary(true),reactions.limit(0).summary(true)",
                       "access_token": ptok})
    video = r.get("video")
    return {"live_now": r.get("live_views") if (r.get("status") or "").upper() == "LIVE" else None,
            "video_id": str(video.get("id")) if isinstance(video, dict) and video.get("id") else None,
            "comments": _total(r.get("comments")), "likes": _total(r.get("reactions"))}


def video_views(video_id: str, ptok: str) -> int | None:
    """Total views of a Page video (live and replay): the "total_video_views" lifetime insight."""
    r = _get(f"{video_id}/video_insights", {"metric": "total_video_views", "access_token": ptok})
    for row in r.get("data") or []:
        if row.get("name") == "total_video_views":
            for v in row.get("values") or []:
                try:
                    return int(v.get("value"))
                except (TypeError, ValueError):
                    continue
    return None


class FacebookProvider(Provider):
    key, label = "facebook", "Facebook Page"
    primes_early = False  # created minutes before go-live; see module notes
    default_ingest = (("live-api-s.facebook.com", 443),)

    def _ptok(self, ch, secrets) -> str:
        return page_token(ch.external_id or secrets.get("page_id", ""), secrets.get("token", ""))

    def check(self, ch, secrets):
        return page_identity(ch.external_id or secrets.get("page_id", ""), self._ptok(ch, secrets))

    def _create(self, ch, ptok: str, ctx) -> dict[str, Any]:
        body = {"status": "UNPUBLISHED", "title": ctx.title[:250], "access_token": ptok}
        if ctx.description:
            body["description"] = ctx.description
        try:
            resp = _post(f"{ch.external_id}/live_videos", body)
        except ProviderError:
            body.pop("description", None)  # never drop the destination over its description
            resp = _post(f"{ch.external_id}/live_videos", body)
        if not resp.get("id") or not resp.get("secure_stream_url"):
            raise ProviderError("Facebook didn't return a stream address")
        return resp

    def go_live(self, ch, secrets, state, ctx):
        ptok = self._ptok(ch, secrets)
        vid, url = state.get("external_id"), state.get("stream_url")
        if not vid:
            resp = self._create(ch, ptok, ctx)
            vid, url = resp["id"], resp["secure_stream_url"]
        try:
            _post(f"{vid}/", {"status": "LIVE_NOW", "access_token": ptok})
        except ProviderError as e:
            msg = str(e)
            if "PRE_LIVE not allowed" not in msg and "does not exist" not in msg:
                raise
            try:  # the event decayed to a replay: remove it and make a fresh one
                _post(vid, {"access_token": ptok}, method="DELETE")
            except ProviderError:
                pass
            resp = self._create(ch, ptok, ctx)
            vid, url = resp["id"], resp["secure_stream_url"]
            _post(f"{vid}/", {"status": "LIVE_NOW", "access_token": ptok})
        if ctx.description:  # creation-time descriptions can be dropped on the LIVE_NOW transition
            try:
                _post(vid, {"description": ctx.description, "access_token": ptok})
            except ProviderError:
                pass
        state.update(external_id=vid, stream_url=url)
        return {"target": url, "external_id": vid, "watch_url": f"https://www.facebook.com/{vid}",
                "secret": {"stream_url": url}}

    def health(self, ch, secrets, state):
        if not state.get("external_id"):
            return None
        status = _get(state["external_id"], {"fields": "status", "access_token": self._ptok(ch, secrets)}).get("status")
        return False if status in {"LIVE_STOPPED", "VOD", "PROCESSING"} else None  # LIVE alone doesn't prove video is arriving

    def recover(self, ch, secrets, state, ctx):
        if state.get("external_id"):
            try:
                status = _get(state["external_id"], {"fields": "status", "access_token": self._ptok(ch, secrets)}).get("status")
            except ProviderError:
                status = None
            if status in {"LIVE", "UNPUBLISHED", "SCHEDULED_UNPUBLISHED"}:
                return None
        fresh = {k: v for k, v in state.items() if k not in {"external_id", "stream_url"}}
        return self.go_live(ch, secrets, fresh, ctx)  # it ended on Facebook's side: a new live video

    def finish(self, ch, secrets, state, ctx):
        """End the live video so it saves as a replay. Facebook sometimes answers a good end with a transient
        error (seen on the Oct 20 church Page run, where the video had ended), so a server-side error is never
        taken at its word: ask Facebook whether the video has stopped, and only try again if it hasn't. If it
        can't be asked, the original error stands and a person decides."""
        vid = state.get("external_id")
        if not vid:
            return
        ptok = self._ptok(ch, secrets)
        for wait in (*END_RETRY_S, None):
            try:
                _post(f"{vid}/", {"end_live_video": "true", "access_token": ptok})
                return
            except ProviderError as e:
                if not e.retryable:
                    raise
                try:
                    status = _get(vid, {"fields": "status", "access_token": ptok}).get("status")
                except ProviderError:
                    raise e from None
                if status in ENDED:
                    return
                if wait is None:
                    raise
                time.sleep(wait)

    def cancel(self, ch, secrets, state):
        if state.get("external_id"):
            _post(state["external_id"], {"access_token": self._ptok(ch, secrets)}, method="DELETE")
