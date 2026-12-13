"""Optional limits for an isolated church. Never interrupt a capture or an existing delivery."""
from __future__ import annotations

import time
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import func, update

from .models import MediaItem, Membership, Organization, Upload, WorkspaceNote

MB = 1024**2
BILLING = "installation_billing"


def configured(settings):
    mode = settings.billing_mode
    if mode not in ("test", "live") or not (settings.stripe_key or "").startswith("sk_" + mode + "_"):
        return False
    try:
        root = urlsplit(settings.public_url or "")
        if not (root.scheme == "https" and root.hostname and not root.username and not root.password
                and root.path in ("", "/") and not root.query and not root.fragment):
            return False
    except ValueError:
        return False
    return bool((settings.stripe_price or "").startswith("price_") and
                (settings.stripe_webhook_secret or "").startswith("whsec_") and
                settings.environment != "demo" and (mode == "test" or
                    (settings.environment == "production" and settings.secure_cookies)))


def serialize(scope):
    scope.db.execute(update(Organization).where(Organization.id == scope.org_id).values(id=Organization.id))


def state(scope):
    return scope.one(WorkspaceNote, WorkspaceNote.topic == BILLING, WorkspaceNote.subject == "", WorkspaceNote.user_id == 0)


def plan(scope, settings):
    enabled = configured(settings)
    note = state(scope) if enabled else None
    billing = note.value if note and note.value.get("mode") == settings.billing_mode else {}
    active = (billing.get("status") in ("active", "trialing") and billing.get("price") == settings.stripe_price
              and billing.get("until", 0) > time.time())
    seats = settings.team_seats if active else settings.pilot_seats
    mb = settings.team_library_mb if active else settings.pilot_library_mb
    return {"name": "Team" if active else "Pilot" if enabled or settings.installation_slug or seats or mb else "Self-managed",
            "seats": max(0, seats), "library_bytes": MB * max(0, mb),
            "mode": settings.billing_mode if enabled else "off", "status": billing.get("status"),
            "until": billing.get("until"), "customer": bool(billing.get("customer")),
            "team_seats": max(0, settings.team_seats), "team_bytes": MB * max(0, settings.team_library_mb)}


def usage(scope):
    def total(model, field, *filters):
        q = scope.select(model).with_only_columns(func.sum(field)).where(*filters)
        return int(scope.db.scalar(q) or 0)
    seats = len(scope.columns(Membership, Membership.active.is_(True), fields=(Membership.id,)))
    used = total(MediaItem, MediaItem.size, MediaItem.removed_at.is_(None))
    reserved = total(Upload, Upload.size)
    return {"people": seats, "used": used, "reserved": reserved}


def check_seat(scope, settings):
    if settings.pilot_seats <= 0 and settings.team_seats <= 0:
        return
    serialize(scope)
    seats = plan(scope, settings)["seats"]
    if seats and len(scope.columns(Membership, Membership.active.is_(True), fields=(Membership.id,))) >= seats:
        raise HTTPException(409, "All active seats are in use. Ask the Owner to review the team or its plan.")


def check_space(scope, settings, size):
    if settings.pilot_library_mb <= 0 and settings.team_library_mb <= 0:
        return
    serialize(scope)
    capacity = plan(scope, settings)["library_bytes"]
    if capacity:
        counter = usage(scope)
        if counter["used"] + counter["reserved"] + size > capacity:
            raise HTTPException(413, "The library allowance includes pending uploads. Free space or review your plan. Booked services are unaffected.")
