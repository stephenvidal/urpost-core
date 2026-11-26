"""Model lists and "Test connection" for the AI settings forms (text AI and pictures).

The list is asked of the service with the key (typed in the form, else the saved one), so a person picks a model from a
drop-down instead of typing its exact name. When the service can't be asked, a built-in list stands in and the form says
so. Nothing here saves anything, and a key is only ever sent to the address it was saved or typed for.
"""

from __future__ import annotations

import re

import httpx

FALLBACK = {
    "anthropic": ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"],
    "openai": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1"],
    "compatible": [],
    "images": ["gpt-image-1", "dall-e-3", "dall-e-2"],
}
_NOT_CHAT = re.compile(r"(image|dall-e|whisper|tts|audio|realtime|transcribe|embedding|moderation|search|computer-use|davinci|babbage|instruct)", re.I)
_CHAT = re.compile(r"^(gpt-|o\d|chatgpt-)", re.I)
_IMAGE = re.compile(r"(image|dall-e)", re.I)


class CatalogError(Exception):
    pass


def _explain(r: httpx.Response, key: str) -> str:
    if r.status_code in (401, 403):
        return "The service refused the key."
    if r.status_code == 404:
        return "The service has no model list at that address."
    if r.status_code == 429:
        return "The service is busy or out of credit."
    return f"The service answered {r.status_code}."


def fetch(provider: str, base: str, key: str, transport: httpx.BaseTransport | None = None) -> list[str]:
    """Model ids the account can use, newest-first where the service says. Raises CatalogError in plain words."""
    base = base.rstrip("/")
    if not key:
        raise CatalogError("Type a key first, or save one.")
    if not base:
        raise CatalogError("Add the service address first.")
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01"} if provider == "anthropic" else {"Authorization": f"Bearer {key}"}
    url = f"{base}/v1/models?limit=100" if provider == "anthropic" else f"{base}/models"
    try:
        with httpx.Client(transport=transport, timeout=httpx.Timeout(10, read=20)) as c:
            r = c.get(url, headers=headers)
    except httpx.HTTPError as e:
        raise CatalogError(f"Couldn't reach the service ({type(e).__name__}).") from e
    if r.status_code >= 400:
        raise CatalogError(_explain(r, key))
    try:
        rows = r.json().get("data") or []
    except ValueError as e:
        raise CatalogError("The service's model list wasn't readable.") from e
    ids = [str(x.get("id")) for x in rows if isinstance(x, dict) and x.get("id")]
    return sorted(set(ids), key=ids.index)


def choose(kind: str, provider: str, ids: list[str]) -> list[str]:
    """Only the models that make sense for this form."""
    if kind == "images":
        return [i for i in ids if _IMAGE.search(i)]
    if provider == "openai":
        return [i for i in ids if _CHAT.match(i) and not _NOT_CHAT.search(i)]
    return ids


def listing(kind: str, provider: str, base: str, key: str, transport: httpx.BaseTransport | None = None) -> dict:
    """{models, live, note}: the live list when the service answers, else the built-in one, never an error page."""
    try:
        got = choose(kind, provider, fetch(provider, base, key, transport))
        if got:
            return {"models": got, "live": True, "note": ""}
        note = "The service listed no models that fit; showing common ones."
    except CatalogError as e:
        note = f"{e} Showing common models instead."
    return {"models": FALLBACK["images" if kind == "images" else provider], "live": False, "note": note}
