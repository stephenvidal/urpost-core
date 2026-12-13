"""Content plans: what a set of posts is for (a goal, a brief, dates, channels).

Every post written in the app belongs to one. A post written on its own gets a one-item plan made with it; a campaign
(not built yet) is the same plan with ``kind="campaign"``, a ``cadence`` and many items. Plans hold no approval and send
nothing: each item is still its own content with revisions an Admin approves.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .models import ContentItem, ContentPlan, Organization, as_utc
from .postai import GOALS, PLATFORMS

KINDS = ("single", "campaign")


class PlanIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    goal: str | None = None
    brief: str | None = Field(default=None, max_length=1500)
    starts_on: str | None = None  # YYYY-MM-DD in the organization's zone; "" clears it
    ends_on: str | None = None
    channels: list[str] | None = None


def _tz(scope) -> ZoneInfo:  # noqa: ANN001
    org = scope.db.get(Organization, scope.org_id)
    try:
        return ZoneInfo(org.timezone if org else "UTC")
    except Exception:  # noqa: BLE001
        return ZoneInfo("UTC")


def _day(scope, v: str | None) -> datetime | None:  # noqa: ANN001
    if not v:
        return None
    try:
        d = date.fromisoformat(v[:10])
    except ValueError as e:
        raise HTTPException(422, "Dates are written YYYY-MM-DD") from e
    return datetime.combine(d, time(0, 0), tzinfo=_tz(scope))


def day_of(scope, d: datetime | None, tz: ZoneInfo | None = None) -> str | None:  # noqa: ANN001
    return as_utc(d).astimezone(tz or _tz(scope)).date().isoformat() if d else None


def apply(scope, p: ContentPlan, body: PlanIn) -> None:  # noqa: ANN001
    sent = body.model_fields_set
    if body.goal is not None:
        if body.goal not in GOALS:
            raise HTTPException(422, "Unknown goal")
        p.goal = body.goal
    if body.name is not None:
        p.name = body.name.strip()
    if body.brief is not None:
        p.brief = body.brief.strip()
    if "starts_on" in sent:
        p.starts_on = _day(scope, body.starts_on)
    if "ends_on" in sent:
        p.ends_on = _day(scope, body.ends_on)
    if p.starts_on and p.ends_on and as_utc(p.ends_on) < as_utc(p.starts_on):
        raise HTTPException(422, "The plan ends before it starts")
    if body.channels is not None:
        bad = [c for c in body.channels if c not in PLATFORMS]
        if bad:
            raise HTTPException(422, f"Unknown platform: {bad[0]}")
        p.channels = list(dict.fromkeys(body.channels))


def single_for(scope, title: str, body: PlanIn | None, user_id: int | None) -> ContentPlan:  # noqa: ANN001
    p = ContentPlan(kind="single", name=title.strip()[:200], goal="other", channels=[], created_by=user_id)
    apply(scope, p, body or PlanIn())
    return scope.add(p)


def dates_words(scope, p: ContentPlan) -> str:  # noqa: ANN001
    a, b = day_of(scope, p.starts_on), day_of(scope, p.ends_on)
    fmt = lambda s: date.fromisoformat(s).strftime("%A, %B %-d")  # noqa: E731
    if a and b:
        return f"from {fmt(a)} to {fmt(b)}" if a != b else f"on {fmt(a)}"
    return f"from {fmt(a)}" if a else (f"until {fmt(b)}" if b else "")


def rows(scope, plans: list[ContentPlan], items: list[ContentItem] | None = None) -> list[dict]:  # noqa: ANN001
    if not plans:
        return []
    if items is None:
        items = scope.columns(ContentItem, ContentItem.plan_id.in_([p.id for p in plans]),
                          fields=(ContentItem.plan_id, ContentItem.archived_at))
    counts = Counter(c.plan_id for c in items if not c.archived_at)
    tz = _tz(scope)
    return [{"id": p.id, "kind": p.kind, "name": p.name, "goal": p.goal, "brief": p.brief,
             "starts_on": day_of(scope, p.starts_on, tz), "ends_on": day_of(scope, p.ends_on, tz), "channels": p.channels or [],
             "items": counts[p.id], "archived": bool(p.archived_at)} for p in plans]


def row(scope, p: ContentPlan) -> dict:  # noqa: ANN001
    return rows(scope, [p])[0]


def for_ai(scope, p: ContentPlan | None) -> dict | None:  # noqa: ANN001
    return {"goal": p.goal, "brief": p.brief, "dates": dates_words(scope, p)} if p else None
