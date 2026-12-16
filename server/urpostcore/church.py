"""Church-wide defaults: the words and times the app would otherwise have to guess ("Sunday service", 11 AM).

Kept as one JSON value on the organization (additive column). Anyone signed in reads it, so placeholders and template
text can use it; owners and admins change it. Nothing here is secret."""

from __future__ import annotations

import re

from .models import Organization

TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
PRIVACY = ("public", "unlisted", "private")
# Built-in defaults for a church that hasn't said anything yet: neutral wording, no day assumed to be "the" day beyond a
# starting weekday (0 = Monday … 6 = Sunday) that the owner is asked to confirm.
DEFAULTS: dict = {
    "service_name": "Weekly service",
    "service_day": 6,
    "service_time": "10:00",
    "study_name": "Bible study",
    "study_day": 2,
    "study_time": "19:00",
    "speaker": "",
    "broadcast_name": "",
    "default_privacy": "public",
    "saved": False,
}
TEXT_KEYS = {"broadcast_name": 48, "service_name": 80, "study_name": 80, "speaker": 120}


def view(org: Organization | None) -> dict:
    raw = (org.church if org else None) or {}
    out = {**DEFAULTS, **{k: v for k, v in raw.items() if k in DEFAULTS}}
    out["saved"] = bool(raw)
    return out


def clean(body: dict) -> dict:
    """Checks the fields a person sent; raises ValueError with words for them."""
    out: dict = {}
    for k, cap in TEXT_KEYS.items():
        if k in body:
            v = str(body[k] or "").strip()
            if k not in ("speaker", "broadcast_name") and not v:
                raise ValueError("A name can't be empty.")
            out[k] = v[:cap]
    for k in ("service_day", "study_day"):
        if k in body:
            if not isinstance(body[k], int) or isinstance(body[k], bool) or not 0 <= body[k] <= 6:
                raise ValueError("Pick a day of the week.")
            out[k] = body[k]
    for k in ("service_time", "study_time"):
        if k in body:
            if not isinstance(body[k], str) or not TIME.match(body[k]):
                raise ValueError("A time looks like 10:30.")
            out[k] = body[k]
    if "default_privacy" in body:
        if body["default_privacy"] not in PRIVACY:
            raise ValueError("Privacy is public, unlisted or private.")
        out["default_privacy"] = body["default_privacy"]
    return out
