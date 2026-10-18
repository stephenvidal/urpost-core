"""Instagram posts through the Graph API, for a professional account linked to a Facebook Page.

Instagram fetches the picture or video itself from a public https address, so the hub needs URPOST_PUBLIC_URL.
A post is created as a media container, polled until Instagram has processed it, then published. A video goes
out as a Reel that also shows in the feed. Text-only posts aren't possible on Instagram.
"""

from __future__ import annotations

import time
from typing import Any

from . import OutItem, PostProvider, ProviderError, http
from .facebook import GRAPH, _check


class InstagramPosts(PostProvider):
    key, label = "instagram", "Instagram"
    carries = frozenset({"image", "video"})
    max_chars = 2200
    poll_s = 5.0
    poll_for_s = 300.0

    def cannot(self, media: str | None) -> str | None:
        return None if media in self.carries else "needs a picture or a video: Instagram has no text-only posts"

    def check(self, ch, secrets):  # noqa: ANN001
        with http.client(30) as c:
            data = _check(c.get(f"{GRAPH}/{ch.external_id}", params={"fields": "id,username,name",
                                                                       "access_token": secrets.get("token", "")}), "Instagram")
        name = f"@{data['username']}" if data.get("username") else data.get("name")
        return {"external_id": str(data.get("id")), "external_name": name}

    def send(self, ch, secrets, item: OutItem):  # noqa: ANN001
        if not item.media_url:
            raise ProviderError("Instagram fetches the picture or video from your hub, so the hub needs a public https "
                                "address (set URPOST_PUBLIC_URL).", retryable=False)
        ig, tok = ch.external_id, secrets.get("token", "")
        with http.client(120) as c:
            if item.media_kind == "video":
                body: dict[str, Any] = {"media_type": "REELS", "video_url": item.media_url, "caption": item.text,
                                        "share_to_feed": "true", "access_token": tok}
            else:
                body = {"image_url": item.media_url, "caption": item.text, "access_token": tok}
            container = _check(c.post(f"{GRAPH}/{ig}/media", data=body), "Instagram").get("id")
            if not container:
                raise ProviderError("Instagram didn't accept the media", retryable=False)
            deadline = time.monotonic() + self.poll_for_s
            while True:
                code = _check(c.get(f"{GRAPH}/{container}", params={"fields": "status_code", "access_token": tok}),
                              "Instagram").get("status_code")
                if code in (None, "FINISHED"):
                    break
                if code in ("ERROR", "EXPIRED"):
                    raise ProviderError(f"Instagram couldn't process the media ({code})", retryable=False)
                if time.monotonic() > deadline:
                    # Nothing was published yet, so this is safe to try again.
                    raise ProviderError("Instagram is still processing the video; try again shortly")
                time.sleep(self.poll_s)
            media_id = _check(c.post(f"{GRAPH}/{ig}/media_publish", data={"creation_id": container, "access_token": tok}),
                              "Instagram").get("id")
            link = None
            if media_id:
                try:
                    link = _check(c.get(f"{GRAPH}/{media_id}", params={"fields": "permalink", "access_token": tok}),
                                  "Instagram").get("permalink")
                except ProviderError:
                    pass
        return {"external_id": media_id, "url": link}
