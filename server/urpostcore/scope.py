"""The one door to organization data.

Routes never query an org-owned model directly. They get a Scope for the signed-in organization, and
every select, get and add goes through it, so a forgotten filter cannot leak another organization's rows.
"""

from __future__ import annotations

from typing import TypeVar

from sqlalchemy import Select, select, update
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

    def columns(self, model: type[T], *where, fields, order_by=None):
        """Read a few fields of one scoped table without loading a partial ORM object into the session."""
        if not fields or any(getattr(field, "class_", None) is not model for field in fields):
            raise TypeError("Choose columns from the scoped table")
        q = self.select(model).with_only_columns(*fields).where(*where)
        if order_by is not None:
            q = q.order_by(order_by)
        return self.db.execute(q).all()

    def all(self, model: type[T], *where, order_by=None) -> list[T]:
        q = self.select(model).where(*where)
        if order_by is not None:
            q = q.order_by(order_by)
        return list(self.db.scalars(q))

    def one(self, model: type[T], *where, order_by=None) -> T | None:
        query = self.select(model).where(*where)
        if order_by is not None:
            query = query.order_by(order_by)
        return self.db.scalars(query.limit(1)).first()

    def get(self, model: type[T], id_: int) -> T | None:
        return self.one(model, model.id == id_)  # type: ignore[attr-defined]

    def lock_content(self, id_: int) -> None:
        """Serialize content mutations against other cover writers on SQLite."""
        from .models import ContentItem
        self.db.execute(update(ContentItem).where(ContentItem.org_id == self.org_id, ContentItem.id == id_)
                        .values(id=ContentItem.id))

    def lock_media(self, id_: int) -> None:
        """Serialize deletion against binding this organization's media."""
        from .models import MediaItem
        self.db.execute(update(MediaItem).where(MediaItem.org_id == self.org_id, MediaItem.id == id_)
                        .values(id=MediaItem.id))

    def lock_slot(self, id_: int) -> None:
        """Read the date and its prepared words under the same SQLite write lock as the subsequent change."""
        from .models import Slot
        self.db.execute(update(Slot).where(Slot.org_id == self.org_id, Slot.id == id_).values(id=Slot.id))

    def add(self, obj: T) -> T:
        self._check(type(obj))
        obj.org_id = self.org_id  # type: ignore[attr-defined]
        self.db.add(obj)
        self.db.flush()
        return obj

    def audit(self, action: str, subject: str = "", **detail) -> None:
        self.add(AuditEvent(actor_id=self.actor_id, action=action, subject=subject, detail=detail))
