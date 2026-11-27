"""Lookups that happen before an organization is chosen (sign-in). Everything after goes through Scope."""

from __future__ import annotations

from sqlalchemy import update
from sqlalchemy.orm import Session

from . import security
from .models import AuditEvent, Invite, Membership, as_utc, now


def first_membership(db: Session, user_id: int, org_id: int | None = None) -> Membership | None:
    q = db.query(Membership).filter_by(user_id=user_id)
    if org_id is not None:
        q = q.filter_by(org_id=org_id)
    return q.order_by(Membership.id).first()


def open_invite(db: Session, token: str) -> Invite | None:
    """The unused, unexpired, unrevoked invite a link's secret names, or None. Found by the secret's hash only."""
    if not token or len(token) > 200:
        return None
    inv = db.query(Invite).filter_by(token_hash=security.token_hash(token)).first()
    if not inv or inv.used_at or inv.revoked_at or as_utc(inv.expires_at) <= now():
        return None
    return inv


def claim_invite(db: Session, inv: Invite) -> bool:
    """Marks the invite used, once: a second tab opening the same link at the same moment loses."""
    done = db.execute(update(Invite).where(Invite.id == inv.id, Invite.used_at.is_(None)).values(used_at=now()))
    return done.rowcount == 1


def join(db: Session, inv: Invite, user_id: int) -> Membership:
    m = Membership(org_id=inv.org_id, user_id=user_id, role=inv.role)
    db.add(m)
    db.add(AuditEvent(org_id=inv.org_id, actor_id=user_id, action="person.joined", subject=str(user_id), detail={"role": inv.role}))
    return m


def has_membership(db: Session, user_id: int, org_id: int) -> bool:
    return db.query(Membership).filter_by(user_id=user_id, org_id=org_id).first() is not None


def team_size(db: Session, org_id: int) -> int:
    return db.query(Membership).filter_by(org_id=org_id, active=True).count()
