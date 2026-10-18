from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import security
from ..deps import Auth, get_db, require
from ..models import Membership, User

router = APIRouter(prefix="/api/people", tags=["people"])


class PersonIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    name: str = ""
    password: str = Field(min_length=10, max_length=200)
    role: str


class RoleIn(BaseModel):
    role: str


def _row(m: Membership, u: User) -> dict:
    return {"user_id": u.id, "email": u.email, "name": u.name, "role": m.role}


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


@router.patch("/{user_id}")
def change_role(user_id: int, body: RoleIn, auth: Auth = Depends(require("people.manage")), db: Session = Depends(get_db)):
    if body.role not in security.ROLES:
        raise HTTPException(422, "Unknown role")
    m = auth.scope.one(Membership, Membership.user_id == user_id)
    if not m:
        raise HTTPException(404, "Not a member")
    if (m.role == "owner" or body.role == "owner") and auth.role != "owner":
        raise HTTPException(403, "Only an owner can change an owner")
    if m.role == "owner" and body.role != "owner":
        owners = auth.scope.all(Membership, Membership.role == "owner")
        if len(owners) <= 1:
            raise HTTPException(409, "An organization needs at least one owner")
    m.role = body.role
    auth.scope.audit("person.role", str(user_id), role=body.role)
    return _row(m, db.get(User, user_id))
