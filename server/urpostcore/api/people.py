from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import capacity, security, teammail
from ..deps import Auth, get_db, require
from ..models import Invite, LoginSession, Membership, Organization, User, as_utc, now

router = APIRouter(prefix="/api/people", tags=["people"])


class PersonIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    name: str = ""
    password: str = Field(min_length=10, max_length=200)
    role: str
    send_email: bool = False


class RoleIn(BaseModel):
    role: str | None = None
    name: str | None = Field(None, max_length=200)
    active: bool | None = None


def _row(m: Membership, u: User) -> dict:
    return {"user_id": u.id, "email": u.email, "name": u.name, "role": m.role, "active": m.active}


@router.get("")
def list_people(auth: Auth = Depends(require("people.manage")), db: Session = Depends(get_db)):
    members = auth.scope.all(Membership, order_by=Membership.id)
    return [_row(m, db.get(User, m.user_id)) for m in members]


@router.post("", status_code=201)
def add_person(body: PersonIn, request: Request, auth: Auth = Depends(require("people.manage")), db: Session = Depends(get_db)):
    if body.role not in security.ROLES:
        raise HTTPException(422, "Unknown role")
    if body.role == "owner" and auth.role != "owner":
        raise HTTPException(403, "Only an owner can add an owner")
    user = db.query(User).filter_by(email=body.email.lower()).first()
    if not user:
        user = User(email=body.email.lower(), name=body.name, password_hash=security.hash_password(body.password))
        db.add(user)
        db.flush()
    if auth.scope.one(Membership, Membership.user_id == user.id):
        raise HTTPException(409, "Already a member")
    capacity.check_seat(auth.scope, request.app.state.settings)
    m = auth.scope.add(Membership(user_id=user.id, role=body.role))
    auth.scope.audit("person.add", user.email, role=body.role)
    row = _row(m, user)
    if body.send_email:
        row["emailed"] = _mail(auth, request, db, "welcome", user.email, user.name, body.role, f"{_base(request)}/")
    return row


def _member(auth: Auth, user_id: int) -> Membership:
    m = auth.scope.one(Membership, Membership.user_id == user_id)
    if not m:
        raise HTTPException(404, "Not a member")
    return m


def _last_owner(auth: Auth, m: Membership) -> bool:
    return m.active and m.role == "owner" and len(auth.scope.all(Membership, Membership.role == "owner", Membership.active.is_(True))) <= 1


@router.patch("/{user_id}")
def change(user_id: int, body: RoleIn, request: Request, auth: Auth = Depends(require("people.manage")), db: Session = Depends(get_db)):
    m = _member(auth, user_id)
    if body.role is not None and body.role != m.role:
        if body.role not in security.ROLES:
            raise HTTPException(422, "Unknown role")
        if (m.role == "owner" or body.role == "owner") and auth.role != "owner":
            raise HTTPException(403, "Only an owner can change an owner")
        if _last_owner(auth, m):
            raise HTTPException(409, "An organization needs at least one owner")
        m.role = body.role
        auth.scope.audit("person.role", str(user_id), role=body.role)
    user = db.get(User, user_id)
    if body.active is not None and body.active != m.active:
        if body.active:
            capacity.check_seat(auth.scope, request.app.state.settings)
        if m.role == "owner" and auth.role != "owner":
            raise HTTPException(403, "Only an owner can switch an owner off")
        if not body.active:
            if user_id == auth.user.id:
                raise HTTPException(409, "You can't switch yourself off. Ask another owner or admin")
            if _last_owner(auth, m):
                raise HTTPException(409, "An organization needs at least one owner")
            db.query(LoginSession).filter_by(user_id=user_id, org_id=auth.org_id).delete()
        m.active = body.active
        auth.scope.audit("person.on" if body.active else "person.off", user.email)
    if body.name is not None and body.name.strip() != user.name:
        if m.role == "owner" and auth.role != "owner":
            raise HTTPException(403, "Only an owner can change an owner")
        user.name = body.name.strip()
        auth.scope.audit("person.rename", str(user_id))
    return _row(m, user)


@router.delete("/{user_id}")
def remove(user_id: int, auth: Auth = Depends(require("people.manage")), db: Session = Depends(get_db)):
    """Takes a person off this organization and signs them out of it. Their account and everything they made,
    approved or sent stays, so history keeps their name."""
    m = _member(auth, user_id)
    if user_id == auth.user.id:
        raise HTTPException(409, "You can't remove yourself. Ask another owner or admin")
    if m.role == "owner" and auth.role != "owner":
        raise HTTPException(403, "Only an owner can remove an owner")
    if _last_owner(auth, m):
        raise HTTPException(409, "An organization needs at least one owner")
    db.query(LoginSession).filter_by(user_id=user_id, org_id=auth.org_id).delete()
    db.delete(m)
    auth.scope.audit("person.remove", db.get(User, user_id).email)
    return {"ok": True}


# ---- Invite links: the person sets their own password ------------------------------------------------------------
INVITE_DAYS = 7


class InviteIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    name: str = Field("", max_length=200)
    role: str
    send_email: bool = True


def _base(request: Request) -> str:
    return (request.app.state.settings.public_url or "").rstrip("/")


def _mail(auth: Auth, request: Request, db: Session, kind: str, email: str, name: str, role: str, url: str) -> str:
    """Sends the email after the change is committed, so the link already works when it arrives. Returns "sent",
    "failed: why" or "not set up: why"; the outcome (never the link) goes in the audit log."""
    st = teammail.mail_status(db, request.app.state.box, auth.org_id, _base(request))
    if not st["ready"]:
        return f"not set up: {st['why']}"
    db.commit()
    org = db.get(Organization, auth.org_id)
    send = teammail.send_invite if kind == "invite" else teammail.send_welcome
    extra = {"days": INVITE_DAYS} if kind == "invite" else {}
    out = send(db, request.app.state.box, auth.org_id, org=org.name, to=email, name=name,
               inviter=auth.user.name or auth.user.email, role=role, url=url, **extra)
    auth.scope.audit(f"person.{kind}_email", email, outcome="sent" if out == "sent" else "failed")
    return out


@router.get("/mail")
def mail_status(request: Request, auth: Auth = Depends(require("people.manage")), db: Session = Depends(get_db)):
    """Can invites be emailed? Shown on the Invite sheet before anything is made."""
    st = teammail.mail_status(db, request.app.state.box, auth.org_id, _base(request))
    return {"ready": st["ready"], "why": st["why"], "sender": st.get("sender", "")}


def _invite_row(i: Invite) -> dict:
    return {"id": i.id, "email": i.email, "name": i.name, "role": i.role,
            "created_at": as_utc(i.created_at).isoformat(), "expires_at": as_utc(i.expires_at).isoformat()}


def _open_invites(auth: Auth) -> list[Invite]:
    t = now()
    return [i for i in auth.scope.all(Invite, Invite.used_at.is_(None), Invite.revoked_at.is_(None), order_by=Invite.id)
            if as_utc(i.expires_at) > t]


@router.get("/invites")
def list_invites(auth: Auth = Depends(require("people.manage"))):
    return [_invite_row(i) for i in _open_invites(auth)]


@router.post("/invites", status_code=201)
def make_invite(body: InviteIn, request: Request, auth: Auth = Depends(require("people.manage")), db: Session = Depends(get_db)):
    """A one-time link, shown once. Opening it lets the person choose their own password and join with this role."""
    if body.role not in security.ROLES:
        raise HTTPException(422, "Unknown role")
    if body.role == "owner" and auth.role != "owner":
        raise HTTPException(403, "Only an owner can invite an owner")
    email = body.email.strip().lower()
    user = db.query(User).filter_by(email=email).first()
    if user and auth.scope.one(Membership, Membership.user_id == user.id):
        raise HTTPException(409, "Already on the team")
    capacity.check_seat(auth.scope, request.app.state.settings)
    for old in _open_invites(auth):  # a new link for the same address replaces the old one
        if old.email == email:
            old.revoked_at = now()
    token = security.new_token()
    inv = auth.scope.add(Invite(email=email, name=body.name.strip(), role=body.role, token_hash=security.token_hash(token),
                                created_by=auth.user.id, expires_at=now() + timedelta(days=INVITE_DAYS)))
    db.flush()
    auth.scope.audit("person.invite", email, role=body.role)
    base = _base(request)
    url = f"{base}/?invite={token}" if base else ""
    emailed = _mail(auth, request, db, "invite", email, inv.name, body.role, url) if body.send_email else ""
    return {**_invite_row(inv), "path": f"/?invite={token}", "url": url, "emailed": emailed}


@router.delete("/invites/{invite_id}")
def revoke_invite(invite_id: int, auth: Auth = Depends(require("people.manage"))):
    inv = auth.scope.get(Invite, invite_id)
    if not inv or inv.used_at or inv.revoked_at:
        raise HTTPException(404, "No open invite")
    inv.revoked_at = now()
    auth.scope.audit("person.invite_revoked", inv.email)
    return {"ok": True}
