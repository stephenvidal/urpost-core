from __future__ import annotations

import secrets
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import accounts, appearance, church, security
from ..deps import COOKIE, Auth, client_ip, current, get_db
from ..models import LoginSession, Membership, Organization, User

router = APIRouter(prefix="/api", tags=["auth"])

# Wrong-password attempts per visitor address: 10 in 5 minutes, then a wait. Kept in memory; a restart forgives everyone.
_failures: dict[str, list[float]] = defaultdict(list)
MAX_FAILURES, WINDOW_S = 10, 300


class SetupIn(BaseModel):
    setup_code: str = ''
    org_name: str = Field(min_length=1, max_length=200)
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")
    timezone: str = "UTC"
    email: str = Field(min_length=3, max_length=320)
    name: str = ""
    password: str = Field(min_length=10, max_length=200)


class LoginIn(BaseModel):
    email: str
    password: str
    org: str | None = None


def _start_session(request: Request, response: Response, db: Session, user: User, org_id: int) -> None:
    settings = request.app.state.settings
    token = security.new_token()
    db.add(
        LoginSession(
            token_hash=security.token_hash(token),
            user_id=user.id,
            org_id=org_id,
            expires_at=datetime.now(timezone.utc) + timedelta(days=settings.session_days),
        )
    )
    db.commit()  # The very next page can arrive before a yielded dependency finishes.
    response.set_cookie(
        COOKIE, token, httponly=True, samesite="lax", secure=settings.secure_cookies,
        max_age=settings.session_days * 86400,
    )


@router.get("/setup/status")
def setup_status(request: Request, db: Session = Depends(get_db)):
    first = db.query(Organization).first() is None
    settings = request.app.state.settings
    return {"needs_setup": first, **({"code_required": True} if first and settings.setup_code else {}),
            **({"slug": settings.installation_slug} if first and settings.installation_slug else {})}


@router.post("/setup", status_code=201)
def setup(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """First run only: makes the organization and its owner."""
    from sqlalchemy import update
    # Serialize first-run requests even before an organization exists.
    db.execute(update(Organization).where(Organization.id == -1).values(id=-1))
    if db.query(Organization).first():
        raise HTTPException(409, "Already set up")
    settings = request.app.state.settings
    if settings.setup_code and not secrets.compare_digest(settings.setup_code.encode(), body.setup_code.encode()):
        raise HTTPException(403, "Use the setup code supplied for this installation.")
    if settings.installation_slug and body.slug != settings.installation_slug:
        raise HTTPException(409, "Use the short name assigned to this installation.")
    org = Organization(slug=body.slug, name=body.org_name, timezone=body.timezone)
    user = User(email=body.email.lower(), name=body.name, password_hash=security.hash_password(body.password))
    db.add_all([org, user])
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role="owner"))
    _start_session(request, response, db, user, org.id)
    return {"org": org.slug, "email": user.email, "role": "owner"}


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    now = time.monotonic()
    for key in [k for k, times in _failures.items() if not times or now - times[-1] >= WINDOW_S]:
        del _failures[key]  # forget addresses that went quiet, so the table stays small
    recent = [t for t in _failures.get(ip, []) if now - t < WINDOW_S]
    _failures[ip] = recent
    if len(recent) >= MAX_FAILURES:
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    user = db.query(User).filter_by(email=body.email.lower()).first()
    if not user or not security.verify_password(user.password_hash, body.password):
        _failures[ip].append(now)
        raise HTTPException(401, "Wrong email or password")
    org_id = None
    if body.org:
        org = db.query(Organization).filter_by(slug=body.org).first()
        org_id = org.id if org else -1
    member = accounts.first_membership(db, user.id, org_id)
    if not member:
        raise HTTPException(403, "No access to that organization")
    if not member.active:
        raise HTTPException(403, "This account has been switched off. Ask an owner or admin")
    _start_session(request, response, db, user, member.org_id)
    return {"ok": True}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(COOKIE)
    if token:
        db.query(LoginSession).filter_by(token_hash=security.token_hash(token)).delete()
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/auth/me")
def me(request: Request, auth: Auth = Depends(current), db: Session = Depends(get_db)):
    org = db.get(Organization, auth.org_id)
    return {
        "email": auth.user.email,
        "name": auth.user.name,
        "role": auth.role,
        "org": {"id": org.id, "slug": org.slug, "name": org.name, "timezone": org.timezone, "church": church.view(org), "appearance": appearance.org_view(org, request.app.state.settings.fonts_dir)},
        "prefs": appearance.prefs_view(appearance.member_of(db, auth.user.id, auth.org_id)),
        "permissions": sorted(p for p in security.PERMISSIONS if security.can(auth.role, p)),
    }


# ---- Invite links -------------------------------------------------------------------------------------------------
class AcceptIn(BaseModel):
    name: str = Field("", max_length=200)
    password: str = Field(min_length=10, max_length=200)


@router.get("/invites/{token}")
def invite_info(token: str, db: Session = Depends(get_db)):
    """What the invite page shows before the person picks a password. Names the church, the address and the role."""
    inv = accounts.open_invite(db, token)
    if not inv:
        raise HTTPException(404, "This invite link has expired or was already used. Ask for a new one.")
    org = db.get(Organization, inv.org_id)
    existing = db.query(User).filter_by(email=inv.email).first()
    return {"org": org.name, "email": inv.email, "name": inv.name, "role": inv.role,
            "expires_at": inv.expires_at.isoformat(), "has_account": existing is not None}


@router.post("/invites/{token}/accept")
def accept_invite(token: str, body: AcceptIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Joins the team. A new address chooses its password here; an address that already has an account proves it with
    that account's password (never replaced by an invite)."""
    ip = client_ip(request)
    recent = [t for t in _failures.get(ip, []) if time.monotonic() - t < WINDOW_S]
    if len(recent) >= MAX_FAILURES:
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    inv = accounts.open_invite(db, token)
    if not inv:
        raise HTTPException(404, "This invite link has expired or was already used. Ask for a new one.")
    user = db.query(User).filter_by(email=inv.email).first()
    if user:
        if not security.verify_password(user.password_hash, body.password):
            _failures[ip].append(time.monotonic())
            raise HTTPException(401, "That isn't the password for this account")
        if accounts.has_membership(db, user.id, inv.org_id):
            raise HTTPException(409, "You're already on this team. Sign in instead.")
    if not accounts.claim_invite(db, inv):
        raise HTTPException(404, "This invite link was just used. Sign in instead.")
    if not user:
        user = User(email=inv.email, name=(body.name.strip() or inv.name), password_hash=security.hash_password(body.password))
        db.add(user)
        db.flush()
    elif body.name.strip() and not user.name:
        user.name = body.name.strip()
    from .. import capacity
    from ..scope import Scope
    capacity.check_seat(Scope(db, inv.org_id), request.app.state.settings)
    accounts.join(db, inv, user.id)
    _start_session(request, response, db, user, inv.org_id)
    return {"ok": True}


# ---- Your own account ---------------------------------------------------------------------------------------------
class AccountIn(BaseModel):
    name: str = Field(max_length=200)


class PasswordIn(BaseModel):
    current: str
    new: str = Field(min_length=10, max_length=200)


@router.patch("/auth/me")
def rename_me(body: AccountIn, auth: Auth = Depends(current)):
    auth.user.name = body.name.strip()
    return {"name": auth.user.name}


@router.post("/auth/password")
def change_password(body: PasswordIn, request: Request, auth: Auth = Depends(current), db: Session = Depends(get_db)):
    """Changes your password and signs you out everywhere else; this browser stays signed in."""
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(403, "Sign in with your password first")
    if not security.verify_password(auth.user.password_hash, body.current):
        raise HTTPException(401, "Your current password isn't right")
    if body.new == body.current:
        raise HTTPException(422, "Choose a new password, not the same one")
    auth.user.password_hash = security.hash_password(body.new)
    db.query(LoginSession).filter(LoginSession.user_id == auth.user.id,
                                  LoginSession.token_hash != security.token_hash(token)).delete()
    auth.scope.audit("person.password", str(auth.user.id))
    return {"ok": True}
