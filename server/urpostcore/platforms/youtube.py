"""YouTube video uploads: a library recording or clip goes up as a normal video (a vertical one under three minutes
YouTube shows as a Short by itself). Uses the same channel login as live broadcasts.

An upload that failed before any bytes were accepted is safe to try again. One that failed while the bytes were
going up is not guessed at: the hub asks YouTube whether that upload finished (a resumable-upload status check),
so a video is never uploaded twice by a blind retry. When even that can't be confirmed, a person decides.
"""

from __future__ import annotations

from typing import Any

import httpx

from ..broadcast import youtube as yt
from . import OutItem, PostProvider, ProviderError, http

UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
CHUNK = 8 * 1024 * 1024


def _chunks(path, size: int):  # noqa: ANN001
    with open(path, "rb") as f:
        while block := f.read(CHUNK):
            yield block


class YouTubePosts(PostProvider):
    key, label = "youtube", "YouTube"
    carries = frozenset({"video"})
    max_chars = 5000

    def cannot(self, media: str | None) -> str | None:
        return None if media == "video" else "needs a video: a text or picture post can't go to YouTube"

    def check(self, ch, secrets):  # noqa: ANN001
        return yt.my_channel(yt.access_token(secrets))

    def send(self, ch, secrets, item: OutItem):  # noqa: ANN001
        if item.media_kind != "video" or not item.media_path:
            raise ProviderError("YouTube needs a video", retryable=False)
        token = yt.access_token(secrets)
        mime = item.media_mime or "video/mp4"
        title = (item.title or item.text.split("\n", 1)[0])[:100] or "Video"
        privacy = item.privacy if item.privacy in yt.PRIVACY else "public"
        meta = {"snippet": {"title": title, "description": item.text[:5000], "categoryId": "22"},
                "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
        size = item.media_path.stat().st_size
        with http.client(900) as c:
            r = c.post(UPLOAD, params={"uploadType": "resumable", "part": "snippet,status"}, json=meta,
                       headers={"authorization": f"Bearer {token}", "x-upload-content-type": mime,
                                "x-upload-content-length": str(size)})
            if r.status_code >= 400 or not r.headers.get("location"):
                raise ProviderError(f"YouTube upload: {http.describe_error(r)}", retryable=r.status_code >= 500)
            session = r.headers["location"]  # nothing exists on YouTube until the bytes arrive, so retrying this is safe
            try:
                r = c.put(session, content=_chunks(item.media_path, size),
                          headers={"content-type": mime, "content-length": str(size)})
                if r.status_code < 500:
                    return self._with_thumbnail(token, item, self._done(r))
                lost = f"YouTube answered {r.status_code}"
            except httpx.HTTPError as e:
                lost = f"the connection broke ({type(e).__name__})"
            return self._with_thumbnail(token, item, self._ask_youtube(c, session, size, lost))

    @staticmethod
    def _with_thumbnail(token: str, item: OutItem, res: dict[str, Any]) -> dict[str, Any]:
        """The video is up whatever happens here; a thumbnail YouTube refuses is noted on the receipt, never retried."""
        if item.thumbnail_path and res.get("external_id"):
            res["thumbnail"] = yt.set_thumbnail(token, res["external_id"], item.thumbnail_path, item.thumbnail_mime)
        return res

    @staticmethod
    def _done(r: httpx.Response) -> dict[str, Any]:
        if r.status_code >= 400:
            raise ProviderError(f"YouTube upload: {http.describe_error(r)}", retryable=False)
        vid = r.json().get("id")
        return {"external_id": vid, "url": f"https://www.youtube.com/watch?v={vid}" if vid else None}

    def _ask_youtube(self, c: httpx.Client, session: str, size: int, lost: str) -> dict[str, Any]:
        """The upload's outcome is unclear: ask YouTube about this exact upload instead of guessing."""
        try:
            r = c.put(session, headers={"content-range": f"bytes */{size}", "content-length": "0"})
        except httpx.HTTPError:
            r = None
        if r is not None and r.status_code in (200, 201):
            return self._done(r)  # it had finished
        if r is not None and r.status_code == 308:
            # YouTube has only part of it and no video exists, so a fresh attempt can't double-post.
            raise ProviderError(f"YouTube upload didn't finish ({lost}); nothing was posted", retryable=True)
        raise ProviderError(f"YouTube upload: {lost}, and YouTube couldn't say whether the video arrived. Check the channel "
                            "in YouTube Studio, then mark it sent or send it again.", retryable=False)
