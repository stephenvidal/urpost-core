"""Channels that take posts. An adapter says what it can carry and sends one post; the publisher owns
approval, timing, retries and receipts. Nothing here touches the database."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..models import Channel


class ProviderError(Exception):
    def __init__(self, message: str, retryable: bool = True) -> None:
        self.retryable = retryable
        super().__init__(message)


@dataclass
class OutItem:
    title: str
    text: str
    link: str | None = None
    media_kind: str | None = None  # image | video
    media_path: Path | None = None
    media_mime: str | None = None
    media_filename: str | None = None
    privacy: str = "public"  # public | unlisted | private, for channels that have it (YouTube)
    media_url: str | None = None  # a temporary public https address, for channels that fetch the file themselves
    thumbnail_path: Path | None = None  # the approved thumbnail, for channels that show one before play (YouTube)
    thumbnail_mime: str | None = None
    website: dict | None = None  # trusted article delivery options, supplied only by the publisher


class PostProvider:
    key = ""
    label = ""
    carries: frozenset[str] = frozenset({"text"})
    #: a channel of this kind must have had its login checked ('connected') before anything is sent to it
    needs_login = True
    max_chars: int | None = None

    def cannot(self, media: str | None) -> str | None:
        if media and media not in self.carries:
            return f"can't post a {'video' if media == 'video' else 'picture'} yet"
        return None

    def check(self, ch: Channel, secrets: dict[str, Any]) -> dict[str, Any]:
        """Verify the login and return {external_id, external_name}. Raise ProviderError if it doesn't work."""
        return {"external_id": ch.external_id, "external_name": ch.external_name}

    def send(self, ch: Channel, secrets: dict[str, Any], item: OutItem) -> dict[str, Any]:
        """Publish one post. Returns {external_id, url}. Raise ProviderError on failure."""
        raise NotImplementedError


def registry() -> dict[str, PostProvider]:
    from .facebook import FacebookPosts
    from .instagram import InstagramPosts
    from .testing import TestProvider
    from .youtube import YouTubePosts
    from .wordpress import WordPressPosts

    return {p.key: p for p in (FacebookPosts(), InstagramPosts(), YouTubePosts(), WordPressPosts(), TestProvider())}
