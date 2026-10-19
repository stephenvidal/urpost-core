"""Destination adapters. Each one knows how to prepare a platform event, where to push the
stream, and how to close the event afterwards. The publisher drives them; nothing here runs
ffmpeg or touches the database.

The engine only asks what a provider can do, never which platform it is.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ..models import Channel
from ..platforms import ProviderError


@dataclass
class BroadcastCtx:
    ref: str  # the broadcast, for naming things on the platform
    title: str
    description: str
    publish_at: datetime  # UTC
    privacy: str
    duration_s: float | None
    media_root: Path
    thumbnail_path: Path | None = None  # the approved thumbnail, shown on the event before it starts
    thumbnail_mime: str | None = None


class Provider:
    key = ""
    label = ""
    #: what a person fills in to connect a channel of this kind (kept sealed on the server)
    fields: tuple[str, ...] = ("token",)
    #: Creates a platform event ahead of time (YouTube shows it as upcoming). Others prepare at go-live.
    primes_early = False
    #: Stream servers to test for reachability when there's no event (and so no address) yet.
    default_ingest: tuple[tuple[str, int], ...] = ()

    def check(self, ch: Channel, secrets: dict[str, Any]) -> dict[str, Any]:
        """Verify the connection and return {external_id, external_name, expires_at?, info?}."""
        return {"external_id": ch.external_id, "external_name": ch.external_name}

    def prime(self, ch: Channel, secrets: dict[str, Any], ctx: BroadcastCtx) -> dict[str, Any] | None:
        """Create the scheduled event. Returns {external_id, watch_url, secret: {...}} or None to defer."""
        return None

    def go_live(self, ch: Channel, secrets: dict[str, Any], state: dict[str, Any], ctx: BroadcastCtx) -> dict[str, Any]:
        """Make sure an event exists and is ready to receive video. Returns {target, external_id?, watch_url?, secret?}."""
        raise NotImplementedError

    def output_args(self, target: str) -> list[str]:
        return ["-f", "flv", target]

    def backup_targets(self, state: dict[str, Any]) -> list[str]:
        """Addresses that accept the same stream in parallel, as a hot standby (YouTube's backup ingest)."""
        return []

    def targets(self, state: dict[str, Any], primary: str) -> list[str]:
        """Ingest addresses to try, in order, when connections keep failing. The first is the normal one."""
        return [primary]

    def health(self, ch: Channel, secrets: dict[str, Any], state: dict[str, Any]) -> bool | None:
        """Is the platform receiving video right now? None when it can't tell."""
        return None

    def preflight(self, ch: Channel, secrets: dict[str, Any], state: dict[str, Any], ctx: BroadcastCtx) -> list[dict[str, Any]]:
        """Platform-specific checks before a broadcast: [{label, ok, detail, reprime?}]. reprime asks
        the hub to set the event up again."""
        return []

    def test_target(self, state: dict[str, Any]) -> str | None:
        """Where a short private test stream can go before go-live, if the platform allows one."""
        return None

    def recover(self, ch: Channel, secrets: dict[str, Any], state: dict[str, Any], ctx: BroadcastCtx) -> dict[str, Any] | None:
        """Connections keep failing: if the platform event is gone, set up a new one (same shape as
        go_live's result). None when the event is fine as it is."""
        return None

    def after_push_started(self, ch: Channel, secrets: dict[str, Any], state: dict[str, Any], ctx: BroadcastCtx,
                           log: Callable[[str, dict[str, Any]], None]) -> None:
        """Called while video is flowing (YouTube's testing → live transition happens here)."""

    def finish(self, ch: Channel, secrets: dict[str, Any], state: dict[str, Any], ctx: BroadcastCtx) -> None:
        """Close the event so it becomes a replay. Must be safe to call more than once."""

    def cancel(self, ch: Channel, secrets: dict[str, Any], state: dict[str, Any]) -> None:
        """Remove an event that was primed but will not be used."""


class TestProvider(Provider):
    """Goes through every step of a real broadcast without sending video anywhere."""

    key, label = "test", "Test channel"
    primes_early = True
    __test__ = False  # not a pytest test class, despite the name

    def prime(self, ch, secrets, ctx):
        return {"external_id": f"test-{ctx.ref}", "watch_url": None, "secret": {}}

    def go_live(self, ch, secrets, state, ctx):
        return {"target": "-"}

    def output_args(self, target):
        return ["-f", "null", "-"]


class RtmpProvider(Provider):
    """Any RTMP(S) destination you have a server URL and stream key for."""

    key, label = "rtmp", "Custom stream"
    fields = ("url", "key")

    def go_live(self, ch, secrets, state, ctx):
        url, key = (secrets.get("url") or "").rstrip("/"), secrets.get("key") or ""
        if not url.startswith(("rtmp://", "rtmps://")):
            raise ProviderError("The stream URL must start with rtmp:// or rtmps://", retryable=False)
        return {"target": f"{url}/{key}" if key else url}


def registry() -> dict[str, Provider]:
    from .facebook import FacebookProvider
    from .youtube import YouTubeProvider

    providers: list[Provider] = [TestProvider(), RtmpProvider(), YouTubeProvider(), FacebookProvider()]
    return {p.key: p for p in providers}
