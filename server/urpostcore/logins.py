"""Login expiry: say "login expires in N days" on a channel before it breaks, and alert the team in time.

What each platform tells us:
  Facebook Page (and the Instagram account connected through it): `debug_token` gives `expires_at` (0 = never; a Page
      token made from a long-lived user token never expires) and `data_access_expires_at`, the 90-day window after the
      person last signed in, after which Facebook stops answering for that login until someone signs in again.
      It is asked with the organization's app token (app id|secret, from Channels › Add › Facebook) when there is one,
      else with the login itself.
  YouTube: Google answers a refresh with `refresh_token_expires_in` only when the Google app is in Testing mode (those
      logins end after 7 days). A published app's login has no end date, so nothing is shown.
Anything else (Test, custom stream) has no expiry.

`LoginWatcher` asks once a day per channel (and a channel's Check asks at once), stores the answer on the channel, and
writes one `channel.expiring` audit event when a login comes within 14 days and again within 3 days. Reconnecting
(a new end date) starts that over. It never changes a login, never retries anything that sends, and an unanswerable
question leaves the last known date in place.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Channel, OAuthApp, ServerState, as_utc
from .platforms import http
from .scope import Scope

log = logging.getLogger("urpost.logins")

GRAPH = "https://graph.facebook.com/v26.0"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
WARN_DAYS = (14, 3)  # an alert at each of these, once
CHECK_EVERY = timedelta(hours=24)
TICK_S = 3600
KIND_WORDS = {"login": "login", "data_access": "Facebook data access", "google_testing": "Google login (app in Testing mode)"}


class Unknown(Exception):
    """The platform couldn't be asked; keep what we knew."""


def _ts(v: Any) -> datetime | None:
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(n, timezone.utc) if n > 0 else None


def facebook_expiry(token: str, app_token: str | None) -> tuple[datetime | None, str | None]:
    """(when the login stops working, which limit it is), or (None, None) when it doesn't expire."""
    if not token:
        raise Unknown("no login saved")
    with http.client(30) as c:
        r = c.get(f"{GRAPH}/debug_token", params={"input_token": token, "access_token": app_token or token})
    if r.status_code >= 400:
        raise Unknown(f"Facebook: {http.describe_error(r)}")
    d = (r.json() or {}).get("data") or {}
    if d.get("is_valid") is False:
        return datetime.now(timezone.utc), "login"
    found = [(t, k) for t, k in ((_ts(d.get("expires_at")), "login"), (_ts(d.get("data_access_expires_at")), "data_access")) if t]
    return min(found) if found else (None, None)


def google_expiry(secrets: dict[str, Any], now: datetime) -> tuple[datetime | None, str | None]:
    if not secrets.get("refresh_token"):
        raise Unknown("no login saved")
    with http.client(30) as c:
        r = c.post(GOOGLE_TOKEN, data={"client_id": secrets.get("client_id"), "client_secret": secrets.get("client_secret"),
                                       "refresh_token": secrets.get("refresh_token"), "grant_type": "refresh_token"})
    if r.status_code == 400 and "invalid_grant" in r.text:
        return now, "login"  # already expired or revoked
    if r.status_code != 200:
        raise Unknown(f"Google: {http.describe_error(r)}")
    left = (r.json() or {}).get("refresh_token_expires_in")
    return (now + timedelta(seconds=int(left)), "google_testing") if left else (None, None)


def _app_token(db: Session, box, org_id: int) -> str | None:  # noqa: ANN001
    row = Scope(db, org_id).one(OAuthApp, OAuthApp.provider == "facebook")
    sec = box.open(row.sealed) if row and row.sealed else {}
    return f"{row.client_id}|{sec['client_secret']}" if row and sec.get("client_secret") else None


def refresh(db: Session, box, ch: Channel, now: datetime | None = None) -> bool:  # noqa: ANN001
    """Asks the platform when this channel's login ends and stores it. False when it couldn't be asked."""
    now = now or datetime.now(timezone.utc)
    if ch.status == "removed" or not ch.sealed:
        return False
    secrets = box.open(ch.sealed)
    try:
        if ch.provider in ("facebook", "instagram"):
            when, kind = facebook_expiry(secrets.get("token") or secrets.get("page_token") or "", _app_token(db, box, ch.org_id))
        elif ch.provider == "youtube":
            when, kind = google_expiry(secrets, now)
        else:
            when, kind = None, None
    except Unknown as e:
        log.info("login expiry for channel %s not known: %s", ch.id, e)
        ch.login_expiry_checked_at = now
        return False
    except Exception as e:  # noqa: BLE001 - a network hiccup must never touch the login itself
        log.info("login expiry for channel %s not asked: %s", ch.id, type(e).__name__)
        return False
    ch.login_expires_at, ch.login_expiry_kind, ch.login_expiry_checked_at = when, kind, now
    return True


def days_left(ch: Channel, now: datetime | None = None) -> int | None:
    if not ch.login_expires_at:
        return None
    now = now or datetime.now(timezone.utc)
    return max(0, int((as_utc(ch.login_expires_at) - now).total_seconds() // 86400))


def view(ch: Channel, now: datetime | None = None) -> dict:
    return {"login_expires_at": as_utc(ch.login_expires_at).isoformat() if ch.login_expires_at else None,
            "login_expiry_kind": ch.login_expiry_kind, "login_expires_in_days": days_left(ch, now)}


def check_alerts(db: Session, org_id: int, now: datetime | None = None) -> list[int]:
    """One `channel.expiring` audit event per channel at 14 days and again at 3 days; a new end date starts over."""
    now = now or datetime.now(timezone.utc)
    scope = Scope(db, org_id)
    raised = []
    for ch in scope.all(Channel, Channel.status != "removed", Channel.login_expires_at.is_not(None)):
        left = days_left(ch, now)
        key = f"login_alert:{ch.id}"
        row = db.get(ServerState, key)
        stamp = as_utc(ch.login_expires_at).isoformat()
        sent = (row.value or {}) if row and (row.value or {}).get("expires") == stamp else {}
        due = [d for d in WARN_DAYS if left is not None and left <= d]
        if not due:
            continue
        bucket = min(due)
        if sent.get("bucket") is not None and sent["bucket"] <= bucket:
            continue
        value = {"expires": stamp, "bucket": bucket}
        if row is None:
            db.add(ServerState(key=key, value=value))
        else:
            row.value = value
        scope.audit("channel.expiring", str(ch.id), channel=ch.name, provider=ch.provider, days=left,
                    kind=ch.login_expiry_kind, expires_at=stamp)
        raised.append(ch.id)
    return raised


def describe(d: dict[str, Any]) -> tuple[str, str, str]:
    days, name = d.get("days"), d.get("channel") or "a channel"
    what = KIND_WORDS.get(d.get("kind") or "login", "login")
    when = "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"
    title = f"Login expires {when}: {name}" if days else f"Login has expired: {name}"
    body = (f"The {what} for {name} stops working {when}. Open Settings › Channels and sign in again (Reconnect) "
            "so services and posts keep going out." if days else
            f"The {what} for {name} has stopped working. Open Settings › Channels and sign in again (Reconnect); "
            "nothing is sent to it until then.")
    return "problem", title, body


class LoginWatcher:
    """Hourly: asks about any channel not asked in the last day, then raises the 14- and 3-day alerts."""

    def __init__(self, factory, box) -> None:  # noqa: ANN001
        self.factory, self.box = factory, box
        self._stop = threading.Event()

    def tick(self, now: datetime | None = None) -> None:
        now = now or datetime.now(timezone.utc)
        with self.factory() as db:
            for ch in db.scalars(select(Channel).where(Channel.status != "removed")).all():
                if ch.login_expiry_checked_at and now - as_utc(ch.login_expiry_checked_at) < CHECK_EVERY:
                    continue
                refresh(db, self.box, ch, now)
                db.commit()
            for org_id in {c.org_id for c in db.scalars(select(Channel)).all()}:
                check_alerts(db, org_id, now)
            db.commit()

    def run_forever(self) -> None:
        wait = 60
        while not self._stop.wait(wait):
            wait = TICK_S
            try:
                self.tick()
            except Exception:
                log.exception("login expiry pass failed")

    def stop(self) -> None:
        self._stop.set()
