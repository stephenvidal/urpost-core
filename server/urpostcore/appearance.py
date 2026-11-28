"""White-label look (docs style guide section 6). Two levels: the organization's colour, fonts, name and logo
(everyone sees them; owners and admins change them) and a person's own mode, text size and motion.

Only choices are stored here, never derived colours: the app derives every token from one colour in the browser, so the
contrast floor always applies. Nothing in this module is secret."""

from __future__ import annotations

import re

from pathlib import Path

from . import gfonts
from .models import Membership, Organization

COLOURS = ("year", "advent", "feast", "ordinary", "pentecost", "custom")
DISPLAY_FONTS = ("bodoni", "playfair", "young", "fraunces", "bricolage", "montserrat")
BODY_FONTS = ("hanken", "instrument", "inter", "source", "atkinson", "nunito")
MODES = ("auto", "light", "dark")
MOTION = ("auto", "reduce", "full")
TEXT_SIZES = (90, 100, 112, 125, 140)
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

DEFAULTS: dict = {"colour": "year", "custom": "#4B44C2", "display_font": "bodoni", "body_font": "hanken", "app_name": "", "logo_media_id": None, "saved": False}
PREF_DEFAULTS: dict = {"mode": "auto", "text_size": 100, "motion": "auto"}


def google_id(value: str) -> str | None:
    """`g:lora` names a Google font that core downloaded; anything else is one of the bundled fonts."""
    return value[2:] if isinstance(value, str) and value.startswith("g:") else None


def org_view(org: Organization | None, fonts_dir: Path | None = None) -> dict:
    """The church look. With `fonts_dir`, also `google`: for each chosen Google font, the files core serves for it."""
    raw = (org.appearance if org else None) or {}
    out = {**DEFAULTS, **{k: v for k, v in raw.items() if k in DEFAULTS}}
    out["saved"] = bool(raw)
    out["google"] = {}
    if org and fonts_dir:
        for key, kind in (("display_font", "display"), ("body_font", "body")):
            gid = google_id(out[key])
            if gid and (i := gfonts.info(fonts_dir, org.id, org.slug, gid, kind)):
                out["google"][gid] = i
    return out


def in_use(org: Organization | None) -> set[str]:
    a = (org.appearance if org else None) or {}
    return {g for k in ("display_font", "body_font") if (g := google_id(a.get(k, "")))}


def member_of(db, user_id: int, org_id: int) -> Membership | None:
    return db.query(Membership).filter_by(user_id=user_id, org_id=org_id).first()


def prefs_view(member: Membership | None) -> dict:
    raw = (member.prefs if member else None) or {}
    return {**PREF_DEFAULTS, **{k: v for k, v in raw.items() if k in PREF_DEFAULTS}}


def clean_org(body: dict) -> dict:
    """Checks what an owner or admin sent; raises ValueError with words for them. The logo is checked by the route."""
    out: dict = {}
    if "colour" in body:
        if body["colour"] not in COLOURS:
            raise ValueError("Pick the church year, one of the four seasons or a custom colour.")
        out["colour"] = body["colour"]
    if "custom" in body:
        if not isinstance(body["custom"], str) or not HEX.match(body["custom"]):
            raise ValueError("A colour looks like #4B44C2.")
        out["custom"] = body["custom"].upper()
    for key, bundled, what in (("display_font", DISPLAY_FONTS, "display"), ("body_font", BODY_FONTS, "body")):
        if key in body:
            v = body[key]
            if not (v in bundled or (google_id(v) and gfonts.find(google_id(v)))):
                raise ValueError(f"That {what} font isn't in the list.")
            out[key] = v
    if "app_name" in body:
        out["app_name"] = str(body["app_name"] or "").strip()[:40]
    return out


def clean_prefs(body: dict) -> dict:
    out: dict = {}
    if "mode" in body:
        if body["mode"] not in MODES:
            raise ValueError("Mode is match device, light or dark.")
        out["mode"] = body["mode"]
    if "text_size" in body:
        if body["text_size"] not in TEXT_SIZES or isinstance(body["text_size"], bool):
            raise ValueError("Text size is 90, 100, 112, 125 or 140 percent.")
        out["text_size"] = body["text_size"]
    if "motion" in body:
        if body["motion"] not in MOTION:
            raise ValueError("Motion follows the device, is reduced or is full.")
        out["motion"] = body["motion"]
    return out
