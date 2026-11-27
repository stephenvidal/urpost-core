"""White-label look (docs style guide section 6). Two levels: the organization's colour, fonts, name and logo
(everyone sees them; owners and admins change them) and a person's own mode, text size and motion.

Only choices are stored here, never derived colours: the app derives every token from one colour in the browser, so the
contrast floor always applies. Nothing in this module is secret."""

from __future__ import annotations

import re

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


def org_view(org: Organization | None) -> dict:
    raw = (org.appearance if org else None) or {}
    out = {**DEFAULTS, **{k: v for k, v in raw.items() if k in DEFAULTS}}
    out["saved"] = bool(raw)
    return out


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
    if "display_font" in body:
        if body["display_font"] not in DISPLAY_FONTS:
            raise ValueError("That display font isn't in the list.")
        out["display_font"] = body["display_font"]
    if "body_font" in body:
        if body["body_font"] not in BODY_FONTS:
            raise ValueError("That body font isn't in the list.")
        out["body_font"] = body["body_font"]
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
