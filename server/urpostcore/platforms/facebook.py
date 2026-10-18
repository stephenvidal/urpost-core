"""Facebook Page posts through the Graph API with the Page's token.

Lessons from real runs (urpost-hub): this works on a Page only, never a personal profile, and needs a Page
token. Text goes to /feed (a link gets a preview card); a picture goes to /photos. Video isn't ported yet.
"""

from __future__ import annotations

from typing import Any

from . import OutItem, PostProvider, ProviderError, http

VERSION = "v26.0"
GRAPH = f"https://graph.facebook.com/{VERSION}"


def _check(r, who: str = "Facebook") -> dict[str, Any]:  # noqa: ANN001
    if r.status_code >= 400:
        raise ProviderError(f"{who}: {http.describe_error(r)}", retryable=r.status_code >= 500)
    return r.json() if r.content else {}


class FacebookPosts(PostProvider):
    key, label = "facebook", "Facebook Page"
    carries = frozenset({"text", "image"})
    max_chars = 63206

    def check(self, ch, secrets):  # noqa: ANN001
        with http.client(30) as c:
            data = _check(c.get(f"{GRAPH}/{ch.external_id}", params={"fields": "id,name", "access_token": secrets.get("token", "")}))
        return {"external_id": str(data.get("id")), "external_name": data.get("name")}

    def send(self, ch, secrets, item: OutItem):  # noqa: ANN001
        tok, page = secrets.get("token", ""), ch.external_id
        with http.client(300) as c:
            if item.media_kind == "image" and item.media_path and not item.link:
                with open(item.media_path, "rb") as f:
                    data = _check(c.post(f"{GRAPH}/{page}/photos", data={"message": item.text, "access_token": tok},
                                         files={"source": (item.media_filename or "image.jpg", f, item.media_mime or "image/jpeg")}))
                pid = data.get("post_id") or data.get("id")
            else:
                body = {"message": item.text, "access_token": tok}
                if item.link:
                    body["link"] = item.link
                pid = _check(c.post(f"{GRAPH}/{page}/feed", data=body)).get("id")
        return {"external_id": pid, "url": f"https://www.facebook.com/{pid}" if pid else None}
