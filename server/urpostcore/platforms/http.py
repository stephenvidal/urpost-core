"""One small HTTP helper for platform APIs, so tests can swap in a fake transport."""

from __future__ import annotations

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
