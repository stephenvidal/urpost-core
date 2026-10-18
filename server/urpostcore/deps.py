from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from . import security
from .models import LoginSession, Membership, User, as_utc
from .scope import Scope

COOKIE = "urpost_core_session"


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


def current(request: Request, db: Session = Depends(get_db)) -> Auth:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in first")
    sess = db.query(LoginSession).filter_by(token_hash=security.token_hash(token)).first()
    if not sess or as_utc(sess.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(401, "Sign in first")
    user = db.get(User, sess.user_id)
    member = db.query(Membership).filter_by(user_id=sess.user_id, org_id=sess.org_id).first()
    if not user or not member:
        raise HTTPException(401, "Sign in first")
    return Auth(user, sess.org_id, member.role, Scope(db, sess.org_id, user.id))


def require(permission: str):
    def dep(auth: Auth = Depends(current)) -> Auth:
        if not security.can(auth.role, permission):
            raise HTTPException(403, "Your role can't do that")
        return auth

    return dep
