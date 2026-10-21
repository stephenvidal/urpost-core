from __future__ import annotations

import base64
import binascii
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from . import security
from .models import LoginSession, Membership, User, as_utc
from .scope import Scope

COOKIE = "urpost_core_session"


def _ip(value: str | None) -> IPv4Address | IPv6Address | None:
    try:
        return ip_address((value or "").strip())
    except ValueError:
        return None


def trusted_networks(spec: str | None) -> list[IPv4Network | IPv6Network]:
    return [ip_network(part.strip(), strict=False) for part in (spec or "").split(",") if part.strip()]  # a typo fails loudly


def client_ip(request: Request) -> str:
    """The visitor's address. Proxy headers count only when the direct peer is a trusted proxy, so nobody can pick
    their own address by sending the header themselves."""
    peer = request.client.host if request.client else "?"
    peer_ip = _ip(peer)
    nets = trusted_networks(request.app.state.settings.trusted_proxies)
    if peer_ip is None or not any(peer_ip in net for net in nets):
        return peer
    # Cloudflare sets CF-Connecting-IP itself; proxies append to X-Forwarded-For, so its last entry is the address our
    # proxy actually saw.
    for candidate in (request.headers.get("cf-connecting-ip"), (request.headers.get("x-forwarded-for") or "").split(",")[-1]):
        if (found := _ip(candidate)) is not None:
            return str(found)
    return peer


def get_db(request: Request) -> Iterator[Session]:
    db: Session = request.app.state.session_factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@dataclass
class Auth:
    user: User
    org_id: int
    role: str
    scope: Scope


_basic_failures: dict[str, list[float]] = {}
BASIC_MAX_FAILURES, BASIC_WINDOW_S = 10, 300


def _basic_viewer(request: Request, db: Session) -> Auth:
    """Read-only access for a monitor: HTTP Basic with a Viewer account, GET/HEAD only. Off unless URPOST_BASIC_VIEWER is
    set. It starts no session and writes nothing. Wrong logins are limited per address like the sign-in form."""
    deny = HTTPException(401, "Sign in first")
    header = request.headers.get("authorization", "")
    if not request.app.state.settings.basic_viewer or not header.lower().startswith("basic "):
        raise deny
    if request.method not in ("GET", "HEAD"):
        raise HTTPException(403, "This sign-in is read-only")
    ip, now = client_ip(request), time.monotonic()
    for key in [k for k, times in _basic_failures.items() if not times or now - times[-1] >= BASIC_WINDOW_S]:
        del _basic_failures[key]
    recent = [t for t in _basic_failures.get(ip, []) if now - t < BASIC_WINDOW_S]
    _basic_failures[ip] = recent
    if len(recent) >= BASIC_MAX_FAILURES:
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    try:
        email, _, password = base64.b64decode(header[6:].strip(), validate=True).decode().partition(":")
    except (binascii.Error, UnicodeDecodeError):
        raise deny from None
    user = db.query(User).filter_by(email=email.lower()).first()
    member = db.query(Membership).filter_by(user_id=user.id).order_by(Membership.id).first() if user else None
    if not user or not security.verify_password(user.password_hash, password) or not member or not member.active or member.role not in security.BASIC_ROLES:
        _basic_failures[ip].append(now)  # a wrong password, an unknown account and a non-Viewer role all look the same
        raise deny
    return Auth(user, member.org_id, member.role, Scope(db, member.org_id, user.id))


def current(request: Request, db: Session = Depends(get_db)) -> Auth:
    token = request.cookies.get(COOKIE)
    if not token:
        return _basic_viewer(request, db)
    sess = db.query(LoginSession).filter_by(token_hash=security.token_hash(token)).first()
    if not sess or as_utc(sess.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(401, "Sign in first")
    user = db.get(User, sess.user_id)
    member = db.query(Membership).filter_by(user_id=sess.user_id, org_id=sess.org_id).first()
    if not user or not member or not member.active:
        raise HTTPException(401, "Sign in first")
    return Auth(user, sess.org_id, member.role, Scope(db, sess.org_id, user.id))


def require(permission: str):
    def dep(auth: Auth = Depends(current)) -> Auth:
        if not security.can(auth.role, permission):
            raise HTTPException(403, "Your role can't do that")
        return auth

    return dep
