"""One small HTTP helper for platform APIs, so tests can swap in a fake transport."""

from __future__ import annotations

import re
from typing import Any

import httpx

_transport: httpx.BaseTransport | None = None


def set_transport(transport: httpx.BaseTransport | None) -> None:
    global _transport
    _transport = transport


def client(timeout: float = 45.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, transport=_transport)


def describe_error(r: httpx.Response) -> str:
    try:
        body: Any = r.json()
    except ValueError:
        return f"HTTP {r.status_code}"
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        if err.get("error_user_msg"):
            return f"{err.get('error_user_title') or err.get('message')}: {err['error_user_msg']}"[:500]
        return err.get("message") or str(err)[:300]
    return str(err or body)[:300]


_STREAM_URL = re.compile(r"\b(rtmps?|rtsp|srt)://([^/\s'\"|]+)(/[^\s'\"|]*)?", re.IGNORECASE)


def mask_stream_urls(text: str) -> str:
    """Hide stream keys in text from ffmpeg or a platform: rtmp://host/live2/KEY -> rtmp://host/live2/•••.
    Keeps the host and, when there is more after it, the first path part. Everything shown in logs,
    receipts, the app or alerts goes through this."""
    def mask(m: re.Match) -> str:
        scheme, host, path = m.group(1), m.group(2), m.group(3) or ""
        parts = [x for x in path.split("/") if x]
        if not parts:
            return m.group(0)
        keep = f"/{parts[0]}" if len(parts) > 1 and "?" not in parts[0] else ""
        return f"{scheme}://{host}{keep}/•••"
    return _STREAM_URL.sub(mask, text or "")
