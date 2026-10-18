"""The one door to organization data.

Routes never query an org-owned model directly. They get a Scope for the signed-in organization, and
every select, get and add goes through it, so a forgotten filter cannot leak another organization's rows.
"""

from __future__ import annotations

from typing import TypeVar

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from .models import ORG_OWNED, AuditEvent

T = TypeVar("T")


class Scope:
    def __init__(self, db: Session, org_id: int, actor_id: int | None = None):
        self.db = db
        self.org_id = org_id
        self.actor_id = actor_id

    def _check(self, model: type) -> None:
        if model not in ORG_OWNED:
            raise TypeError(f"{model.__name__} is not organization data")

    def select(self, model: type[T]) -> Select:
        self._check(model)
        return select(model).where(model.org_id == self.org_id)  # type: ignore[attr-defined]

    def all(self, model: type[T], *where, order_by=None) -> list[T]:
        q = self.select(model).where(*where)
        if order_by is not None:
            q = q.order_by(order_by)
        return list(self.db.scalars(q))

    def one(self, model: type[T], *where) -> T | None:
        return self.db.scalars(self.select(model).where(*where).limit(1)).first()

    def get(self, model: type[T], id_: int) -> T | None:
        return self.one(model, model.id == id_)  # type: ignore[attr-defined]

    def add(self, obj: T) -> T:
        self._check(type(obj))
        obj.org_id = self.org_id  # type: ignore[attr-defined]
        self.db.add(obj)
        self.db.flush()
        return obj

    def audit(self, action: str, subject: str = "", **detail) -> None:
        self.add(AuditEvent(actor_id=self.actor_id, action=action, subject=subject, detail=detail))
