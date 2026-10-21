from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import security
from ..deps import Auth, get_db, require
from ..models import LoginSession, Membership, User

router = APIRouter(prefix="/api/people", tags=["people"])


class PersonIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    name: str = ""
    password: str = Field(min_length=10, max_length=200)
    role: str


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
def add_person(body: PersonIn, auth: Auth = Depends(require("people.manage")), db: Session = Depends(get_db)):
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
    m = auth.scope.add(Membership(user_id=user.id, role=body.role))
    auth.scope.audit("person.add", user.email, role=body.role)
    return _row(m, user)


def _member(auth: Auth, user_id: int) -> Membership:
    m = auth.scope.one(Membership, Membership.user_id == user_id)
    if not m:
        raise HTTPException(404, "Not a member")
    return m


def _last_owner(auth: Auth, m: Membership) -> bool:
    return m.role == "owner" and len(auth.scope.all(Membership, Membership.role == "owner")) <= 1


@router.patch("/{user_id}")
def change(user_id: int, body: RoleIn, auth: Auth = Depends(require("people.manage")), db: Session = Depends(get_db)):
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
