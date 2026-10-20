"""In-memory stand-ins for the YouTube and Facebook APIs, plugged in through httpx.MockTransport.
They record every call so tests can assert the exact sequence the live runs proved."""

from __future__ import annotations

import itertools
import json
from urllib.parse import parse_qs

import httpx

YT_CHANNEL = ("UCchurch123", "Grace & Harbor Church")
FB_PAGE = ("107000000000001", "Grace & Harbor Church")


class FakePlatforms:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.yt_channel = YT_CHANNEL
        self.broadcasts: dict[str, dict] = {}
        self.streams: dict[str, dict] = {}
        self.thumbnails: dict[str, list[bytes]] = {}  # video id -> every picture set on it, in order
        self.fb_videos: dict[str, dict] = {}
        self.fb_decayed: set[str] = set()
        self.fb_end_errors = 0        # how many ends answer with a server error first
        self.fb_end_still_lands = False  # ...and whether such an end happens anyway (it did, on the real Page)
        self.fb_status_down = False   # status questions fail too
        self.ig_pages: dict[str, tuple[str, str]] = {}  # Page id -> (Instagram account id, username) linked to it
        self.ig_media: dict[str, dict] = {}  # container id -> what was asked for and how it ends
        self.ig_polls_before_done = 0
        self.ig_published: list[dict] = []
        self.yt_uploads: dict[str, dict] = {}  # upload id -> {meta, stored, video_id, bytes}
        self.yt_upload_mode = "ok"  # ok | drop_complete | drop_incomplete | drop_unknown | server_error | reject
        self.fb_pages = [FB_PAGE]  # what the signed-in Facebook login manages
        self._ids = itertools.count(1)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def _form(self, req: httpx.Request) -> dict:
        return {k: v[0] for k, v in parse_qs(req.content.decode()).items()} if req.content else {}

    def handle(self, req: httpx.Request) -> httpx.Response:
        host, path, q = req.url.host, req.url.path, dict(req.url.params)
        if host == "oauth2.googleapis.com":
            form = self._form(req)
            self.calls.append(f"google.token:{form.get('grant_type')}")
            if form.get("grant_type") == "authorization_code":
                return httpx.Response(200, json={"access_token": "at-1", "refresh_token": "rt-1", "expires_in": 3600})
            return httpx.Response(200, json={"access_token": "at-2", "expires_in": 3600})
        if host == "www.googleapis.com" and path.startswith("/upload/youtube/v3/videos"):
            return self.yt_upload(req, q)
        if host == "www.googleapis.com":
            return self.youtube(req, path.removeprefix("/youtube/v3/"), q)
        if host == "graph.facebook.com":
            return self.facebook(req, path.split("/", 2)[-1].rstrip("/"), q)
        return httpx.Response(404)

    # ---- YouTube ----------------------------------------------------------------------
    def youtube(self, req, path, q):
        m = req.method
        self.calls.append(f"yt.{m} {path}" + (f" {q.get('broadcastStatus')}" if "transition" in path else ""))
        if path.endswith("thumbnails/set") and m == "POST":
            self.thumbnails.setdefault(q.get("videoId", ""), []).append(req.content)
            return httpx.Response(200, json={"items": [{"default": {"url": "https://i.ytimg.com/x.jpg"}}]})
        if path == "channels":
            return httpx.Response(200, json={"items": [{"id": self.yt_channel[0], "snippet": {"title": self.yt_channel[1]},
                                                        "statistics": {"subscriberCount": "181"}}]})
        if path == "liveBroadcasts" and m == "POST":
            bid = f"b{next(self._ids)}"
            body = json.loads(req.content)
            self.broadcasts[bid] = {**body, "stage": "ready"}  # "status" keeps the privacy was sent
            return httpx.Response(200, json={"id": bid})
        if path == "liveStreams" and m == "POST":
            sid = f"s{next(self._ids)}"
            self.streams[sid] = {"active": False}
            return httpx.Response(200, json={"id": sid, "cdn": {"ingestionInfo": {"rtmpsIngestionAddress": "rtmps://a.rtmps.youtube.com/live2",
                                                                                   "streamName": f"key-{sid}"}}})
        if path == "liveBroadcasts/bind":
            self.broadcasts[q["id"]]["stream"] = q["streamId"]
            self.streams[q["streamId"]]["active"] = True  # pretend video arrives as soon as pushing starts
            return httpx.Response(200, json={"id": q["id"]})
        if path == "liveStreams" and m == "GET":
            s = self.streams.get(q["id"], {})
            return httpx.Response(200, json={"items": [{"status": {"streamStatus": "active" if s.get("active") else "inactive"}}]})
        if path == "liveBroadcasts" and m == "GET":
            b = self.broadcasts.get(q["id"])
            if not b:
                return httpx.Response(200, json={"items": []})
            return httpx.Response(200, json={"items": [{"status": {"lifeCycleStatus": b["stage"]},
                                                        "snippet": {"title": b["snippet"]["title"], "scheduledStartTime": b["snippet"]["scheduledStartTime"]}}]})
        if path == "liveBroadcasts" and m == "PUT":
            body = json.loads(req.content)
            self.broadcasts[body["id"]]["snippet"].update(body["snippet"])
            return httpx.Response(200, json=body)
        if path == "liveBroadcasts/transition":
            b = self.broadcasts[q["id"]]
            want = q["broadcastStatus"]
            if want == "live" and b["stage"] != "testing":
                return httpx.Response(403, json={"error": {"message": "invalidTransition"}})
            b["stage"] = want
            return httpx.Response(200, json={"id": q["id"]})
        if m == "DELETE":
            (self.broadcasts if path == "liveBroadcasts" else self.streams).pop(q.get("id"), None)
            return httpx.Response(204)
        return httpx.Response(404, json={"error": {"message": f"fake has no {m} {path}"}})

    def yt_upload(self, req, q):
        m = req.method
        if m == "POST":
            self.calls.append("yt.upload.start")
            if self.yt_upload_mode == "reject":
                return httpx.Response(403, json={"error": {"message": "The caller does not have permission"}})
            uid = f"u{next(self._ids)}"
            self.yt_uploads[uid] = {"meta": json.loads(req.content), "stored": False, "video_id": f"vid{next(self._ids)}", "bytes": 0}
            return httpx.Response(200, headers={"location": f"https://www.googleapis.com/upload/youtube/v3/videos?upload_id={uid}"})
        up = self.yt_uploads[q["upload_id"]]
        if req.headers.get("content-range", "").startswith("bytes */"):
            self.calls.append("yt.upload.status")
            if self.yt_upload_mode == "drop_unknown":
                raise httpx.ConnectError("network is down")
            return httpx.Response(200, json={"id": up["video_id"]}) if up["stored"] else httpx.Response(308, headers={"range": "bytes=0-99"})
        self.calls.append("yt.upload.bytes")
        if self.yt_upload_mode in ("drop_incomplete", "drop_unknown"):
            raise httpx.ConnectError("connection reset")
        if self.yt_upload_mode == "server_error":
            return httpx.Response(503, json={"error": {"message": "Backend Error"}})
        up["stored"], up["bytes"] = True, len(req.content)
        if self.yt_upload_mode == "drop_complete":
            raise httpx.ReadError("connection reset after the last byte")
        return httpx.Response(200, json={"id": up["video_id"]})

    # ---- Facebook ---------------------------------------------------------------------
    def facebook(self, req, path, q):
        m = req.method
        form = self._form(req)
        label = path if not path.startswith(("v", "1")) or "/" in path else "<id>"
        self.calls.append(f"fb.{m} {label}" + (f" {form.get('status') or ('end' if form.get('end_live_video') else '')}".rstrip()))
        if path == "oauth/access_token":
            return httpx.Response(200, json={"access_token": "user-long" if q.get("grant_type") == "fb_exchange_token" else "user-short"})
        if path == "me" and m == "GET":
            return httpx.Response(200, json={"id": FB_PAGE[0] if q.get("access_token") == "page-token" else "user-123"})
        if path == "me/accounts":
            return httpx.Response(200, json={"data": [{"id": p[0], "name": p[1], "access_token": f"page-token" if p == FB_PAGE else f"token-{p[0]}"}
                                                      for p in self.fb_pages]})
        igs = {i: u for i, u in self.ig_pages.values()}
        if path in igs and m == "GET":
            return httpx.Response(200, json={"id": path, "username": igs[path]})
        if path.endswith("/media") and path.split("/")[0] in igs and m == "POST":
            cid = f"c{next(self._ids)}"
            self.ig_media[cid] = {**form, "polls": 0, "state": "IN_PROGRESS"}
            return httpx.Response(200, json={"id": cid})
        if path in self.ig_media and m == "GET":
            c = self.ig_media[path]
            c["polls"] += 1
            if c["polls"] > self.ig_polls_before_done:
                c["state"] = c.get("force_state", "FINISHED")
            return httpx.Response(200, json={"status_code": c["state"]})
        if path.endswith("/media_publish") and m == "POST":
            c = self.ig_media[form["creation_id"]]
            mid = f"m{next(self._ids)}"
            self.ig_published.append(c)
            return httpx.Response(200, json={"id": mid})
        if path.startswith("m") and path[1:].isdigit() and m == "GET":
            return httpx.Response(200, json={"permalink": f"https://www.instagram.com/p/{path}/"})
        for pid, pname in self.fb_pages:
            if path == pid and m == "GET":
                body = {"id": pid, "name": pname, "access_token": "page-token"}
                if pid in self.ig_pages:
                    body["instagram_business_account"] = {"id": self.ig_pages[pid][0], "username": self.ig_pages[pid][1]}
                return httpx.Response(200, json=body)
        if path == f"{FB_PAGE[0]}/live_videos" and m == "POST":
            vid = f"v{next(self._ids)}"
            self.fb_videos[vid] = {"status": form.get("status"), "description": form.get("description")}
            return httpx.Response(200, json={"id": vid, "secure_stream_url": f"rtmps://live-api-s.facebook.com:443/rtmp/{vid}-key"})
        vid = path
        if m == "DELETE":
            self.fb_videos.pop(vid, None)
            return httpx.Response(200, json={"success": True})
        if vid in self.fb_videos or vid in self.fb_decayed:
            if m == "GET" and "fields" in q:
                if self.fb_status_down:
                    return httpx.Response(500, json={"error": {"message": "An unexpected error has occurred."}})
                return httpx.Response(200, json={"id": vid, "status": self.fb_videos.get(vid, {}).get("status")})
            if form.get("end_live_video") and self.fb_end_errors > 0:
                self.fb_end_errors -= 1
                if self.fb_end_still_lands:
                    self.fb_videos[vid]["status"] = "VOD"
                return httpx.Response(500, json={"error": {"message": "An unexpected error has occurred. Please retry your request later."}})
            if form.get("status") == "LIVE_NOW":
                if vid in self.fb_decayed:
                    return httpx.Response(400, json={"error": {"message": "(#100) Invalid status transition VOD_READY->PRE_LIVE not allowed"}})
                self.fb_videos[vid]["status"] = "LIVE"
            if form.get("end_live_video"):
                self.fb_videos[vid]["status"] = "VOD"
            if "description" in form:
                self.fb_videos[vid]["description"] = form["description"]
            return httpx.Response(200, json={"success": True})
        return httpx.Response(404, json={"error": {"message": f"fake has no {m} {path}"}})
