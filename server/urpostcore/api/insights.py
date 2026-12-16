"""One human-directed learning cycle. Recording an outcome never changes the approved voice."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import brand, insights, postreach, versions
from ..deps import Auth, current, require
from ..models import Organization, Slot, WorkspaceNote, as_utc, now
from ..security import can
from ..workspace import lock, read, write

router = APIRouter(prefix="/api/insights", tags=["insights"])
TOPIC = "weekly_experiment"


def _report(auth, request):
    return insights.report(auth.scope, sample=request.app.state.settings.environment == "demo")


def _history(auth):
    return [{"version": n.version, **n.value} for n in auth.scope.all(
        WorkspaceNote, WorkspaceNote.topic == TOPIC, WorkspaceNote.user_id == 0, order_by=WorkspaceNote.id.desc())]


@router.get("")
def view(request: Request, auth: Auth = Depends(current)):
    comparisons, count = _report(auth, request)
    team = can(auth.role, "brand.write")
    return {"post_times": postreach.report(auth.scope), "groups": comparisons, "count": count, "ideas": insights.EXPERIMENTS,
            "experiments": _history(auth)[:15] if team else []}


@router.get("/current")
def current_experiment(auth: Auth = Depends(require("brand.write"))):
    return {"active": next((n for n in _history(auth) if not n.get("outcome")), None)}


class Trial(BaseModel):
    observation: str = Field(pattern="^[a-f0-9]{64}$")
    idea: int = Field(ge=0, lt=len(insights.EXPERIMENTS))
    question: str = Field(min_length=5, max_length=240)
    method: str = Field(min_length=5, max_length=600)


@router.post("/experiments", status_code=201)
def start(body: Trial, request: Request, auth: Auth = Depends(require("brand.write"))):
    if not body.question.strip() or not body.method.strip():
        raise HTTPException(422, "Enter a question and a way to check it.")
    lock(auth)
    observation = next((g for g in _report(auth, request)[0] if g["id"] == body.observation), None)
    if not observation:
        raise HTTPException(409, "New readings arrived. Review the comparison again.")
    if current_experiment(auth)["active"] or read(auth, TOPIC, body.observation):
        raise HTTPException(409, "This comparison was already used or another experiment is open.")
    next_date = auth.scope.one(Slot, Slot.series_id == observation["series_id"], Slot.status.in_(["open", "filled"]),
                               Slot.scheduled_at > now(), order_by=Slot.scheduled_at)
    idea = insights.EXPERIMENTS[body.idea]
    data = {**body.model_dump(), "title": idea["name"], "suggested": idea["rule"], "channel": observation["channel"],
            "series": observation["series"], "before": observation["before"], "recent": observation["recent"],
            "owner": auth.user.name or "Team member", "started": now().isoformat(), "rows": observation["rows"],
            "target": as_utc(next_date.scheduled_at).isoformat() if next_date else None}
    write(auth, TOPIC, data, 0, body.observation)
    auth.scope.audit("experiment.start", body.observation, idea=body.idea)
    return {"version": 1, **data}


class Finding(BaseModel):
    version: int
    outcome: Literal["helpful", "uncertain", "stop"]
    note: str = Field(min_length=1, max_length=600)


def _trial(auth, key):
    lock(auth)
    n = read(auth, TOPIC, key)
    if not n:
        raise HTTPException(404, "This experiment could not be found.")
    return n


@router.post("/experiments/{key}/outcome")
def finish(key: str, body: Finding, auth: Auth = Depends(require("brand.write"))):
    n = _trial(auth, key)
    if n.value.get("outcome"):
        raise HTTPException(409, "An outcome already exists.")
    if not body.note.strip():
        raise HTTPException(422, "Record what was learned.")
    row = write(auth, TOPIC, {**n.value, "outcome": body.outcome, "note": body.note.strip(), "closed": now().isoformat()},
                body.version, key)
    auth.scope.audit("experiment.outcome", key, outcome=body.outcome)
    return {"version": row.version, **row.value}


class Proposal(BaseModel):
    version: int
    rule: str = Field(min_length=5, max_length=200)


@router.post("/experiments/{key}/propose")
def propose(key: str, body: Proposal, auth: Auth = Depends(require("brand.write"))):
    n = _trial(auth, key)
    rule = " ".join(body.rule.split())
    if len(rule) < 5 or n.value.get("outcome") != "helpful" or n.value.get("proposed"):
        raise HTTPException(409, "Choose a helpful result and a new writing preference.")
    starter = None
    if not versions.current(auth.scope, brand.SCOPE):
        starter = brand.starter(auth.scope.db.get(Organization, auth.org_id).name).model_dump()
    draft = versions.start_draft(auth.scope, brand.SCOPE, auth.user.id, starter)
    data = brand.clean(draft.data).model_dump()
    learned = data["learned"]
    if rule not in learned:
        if len(learned) >= brand.MAX_LEARNED:
            raise HTTPException(409, "Review the learned preferences in Brand voice to make room.")
        data["learned"] = [*learned, rule]
        versions.edit_draft(draft, data, draft.edits)
    write(auth, TOPIC, {**n.value, "proposed": draft.rev, "rule": rule}, body.version, key)
    auth.scope.audit("experiment.propose", key, draft=draft.rev)
    return {"rev": draft.rev, "approved": False}
