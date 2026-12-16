"""Church-wide defaults and the time zone. Read by anyone signed in (it only holds wording and times); changed by
owners and admins (`library.settings`)."""

from __future__ import annotations

from zoneinfo import available_timezones

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import church
from ..deps import Auth, current, get_db, require
from ..models import Organization

router = APIRouter(prefix="/api/church", tags=["church"])


class ChurchIn(BaseModel):
    broadcast_name: str | None = None
    service_name: str | None = None
    service_day: int | None = None
    service_time: str | None = None
    study_name: str | None = None
    study_day: int | None = None
    study_time: str | None = None
    speaker: str | None = None
    default_privacy: str | None = None
    writing_direction: str | None = None
    design_direction: str | None = None
    teaching_guidance: str | None = None
    retired_words: str | None = None
    service_mix: str | None = None
    study_mix: str | None = None
    special_mix: str | None = None
    timezone: str | None = None
    name: str | None = None


def _out(org: Organization) -> dict:
    return {**church.view(org), "name": org.name, "timezone": org.timezone}


@router.get("")
def read(auth: Auth = Depends(current), db: Session = Depends(get_db)):
    return _out(db.get(Organization, auth.org_id))


@router.put("")
def save(body: ChurchIn, auth: Auth = Depends(require("library.settings")), db: Session = Depends(get_db)):
    org = db.get(Organization, auth.org_id)
    sent = body.model_dump(exclude_unset=True)
    tz, name = sent.pop("timezone", None), sent.pop("name", None)
    try:
        fields = church.clean({k: v for k, v in sent.items() if v is not None})
    except ValueError as e:
        raise HTTPException(422, str(e))
    if tz is not None:
        if tz not in available_timezones():
            raise HTTPException(422, "That time zone isn't one urPost knows. Try one like America/New_York.")
        org.timezone = tz
    if name is not None:
        if not name.strip():
            raise HTTPException(422, "The church needs a name.")
        org.name = name.strip()[:200]
    if fields:
        org.church = {**(org.church or {}), **fields}
    auth.scope.audit("church.defaults", str(org.id), fields=sorted(fields) + (["timezone"] if tz is not None else []) + (["name"] if name is not None else []))
    db.commit()
    return _out(org)
