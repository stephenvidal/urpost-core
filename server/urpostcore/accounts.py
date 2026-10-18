"""Lookups that happen before an organization is chosen (sign-in). Everything after goes through Scope."""

from __future__ import annotations

from sqlalchemy.orm import Session

from .models import Membership


def first_membership(db: Session, user_id: int, org_id: int | None = None) -> Membership | None:
    q = db.query(Membership).filter_by(user_id=user_id)
    if org_id is not None:
        q = q.filter_by(org_id=org_id)
    return q.order_by(Membership.id).first()
