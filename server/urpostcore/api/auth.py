from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import accounts, security
from ..deps import COOKIE, Auth, current, get_db
from ..models import LoginSession, Membership, Organization, User

router = APIRouter(prefix="/api", tags=["auth"])


class SetupIn(BaseModel):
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
    response.set_cookie(
        COOKIE, token, httponly=True, samesite="lax", secure=settings.secure_cookies,
        max_age=settings.session_days * 86400,
    )


@router.get("/setup/status")
def setup_status(db: Session = Depends(get_db)):
    return {"needs_setup": db.query(Organization).first() is None}


@router.post("/setup", status_code=201)
def setup(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """First run only: makes the organization and its owner."""
    if db.query(Organization).first():
        raise HTTPException(409, "Already set up")
    org = Organization(slug=body.slug, name=body.org_name, timezone=body.timezone)
    user = User(email=body.email.lower(), name=body.name, password_hash=security.hash_password(body.password))
    db.add_all([org, user])
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role="owner"))
    _start_session(request, response, db, user, org.id)
    return {"org": org.slug, "email": user.email, "role": "owner"}


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter_by(email=body.email.lower()).first()
    if not user or not security.verify_password(user.password_hash, body.password):
        raise HTTPException(401, "Wrong email or password")
    org_id = None
    if body.org:
        org = db.query(Organization).filter_by(slug=body.org).first()
        org_id = org.id if org else -1
    member = accounts.first_membership(db, user.id, org_id)
    if not member:
        raise HTTPException(403, "No access to that organization")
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
def me(auth: Auth = Depends(current), db: Session = Depends(get_db)):
    org = db.get(Organization, auth.org_id)
    return {
        "email": auth.user.email,
        "name": auth.user.name,
        "role": auth.role,
        "org": {"id": org.id, "slug": org.slug, "name": org.name, "timezone": org.timezone},
        "permissions": sorted(p for p in security.PERMISSIONS if security.can(auth.role, p)),
    }
