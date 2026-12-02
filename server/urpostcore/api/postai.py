"""AI help while writing a post, and the content plans posts belong to.

``POST /api/postai`` asks for one kind of help and changes nothing: the answer is shown, a person keeps what they want,
saving makes a revision and an Admin approves it. Uses the organization's own AI key (Settings › Ask urPost, or
URPOST_AI_* in private.env) and counts against the same monthly cost cap.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import askai, brand, plans, postai, postplan
from ..deps import Auth, current, require
from ..models import Channel, ContentItem, ContentPlan, MediaItem, Organization, Revision, Series
from ..storage import media_path

router = APIRouter(tags=["postai"])


def _ai_state(request: Request, auth: Auth) -> dict:
    cfg = askai.load(request.app.state.settings, auth.scope.db, request.app.state.box, auth.org_id)
    spent = askai.spent(auth.scope.db, auth.org_id)
    return {"configured": bool(cfg["api_key"]), "over_cap": spent >= cfg["monthly_cap"], "spent": round(spent, 4),
            "monthly_cap": cfg["monthly_cap"]}


@router.get("/api/postai/status")
def status(request: Request, auth: Auth = Depends(current)):
    """Whether AI writing can be offered, the brand voice it will follow, and the platforms this church posts to."""
    connected = sorted({c.provider for c in auth.scope.all(Channel) if c.status != "removed" and c.provider in postai.PLATFORMS})
    b = brand.approved(auth.scope)
    return {**_ai_state(request, auth), "brand_rev": b[0] if b else None, "platforms": connected,
            "goals": [{"id": k, "words": v} for k, v in postai.GOALS.items()], "hows": list(postai.HOWS)}


class HelpIn(BaseModel):
    task: str
    idea: str = Field(default="", max_length=postai.MAX_IDEA)
    text: str = Field(default="", max_length=postai.MAX_TEXT)
    how: str = ""
    hint: str = Field(default="", max_length=300)
    platforms: list[str] = Field(default_factory=list)
    content_id: int | None = None  # the post being edited (its plan and picture are used)
    plan_id: int | None = None
    plan: plans.PlanIn | None = None  # a plan not saved yet (the New post sheet)
    media_id: int | None = None


@router.post("/api/postai")
def help_write(body: HelpIn, request: Request, auth: Auth = Depends(require("content.write"))):
    if body.task not in postai.TASKS:
        raise HTTPException(422, "Unknown kind of help")
    transcript = ""
    if body.task == "describe":  # a service's title and description from its own transcript
        transcript = _service_transcript(request, auth, body.content_id)
    if body.task == "write" and len(body.idea.strip()) < 3:
        raise HTTPException(422, "Say in a few words what the post is about")
    if body.task not in ("write", "describe") and len(body.text.strip()) < 3:
        raise HTTPException(422, "Write a few words first, then ask for help with them")
    if body.task == "rewrite" and body.how and body.how not in postai.HOWS:
        raise HTTPException(422, "Unknown kind of rewrite")
    if body.task == "rewrite" and not body.how and not body.hint.strip():
        raise HTTPException(422, "Say how to change it")
    bad = [p for p in body.platforms if p not in postai.PLATFORMS]
    if bad:
        raise HTTPException(422, f"Unknown platform: {bad[0]}")
    platforms = list(dict.fromkeys(body.platforms))
    if body.task == "versions" and not platforms:
        raise HTTPException(422, "Pick at least one platform")

    db, st = auth.scope.db, request.app.state.settings
    cfg = askai.load(st, db, request.app.state.box, auth.org_id)
    if not cfg["api_key"]:
        raise HTTPException(409, "Add an AI key in Settings › Ask urPost first.")
    if askai.spent(db, auth.org_id) >= cfg["monthly_cap"]:
        raise HTTPException(409, f"This month's AI limit of ${cfg['monthly_cap']:.2f} is reached. An owner or admin can raise it in Settings › Ask urPost.")

    # What the AI is told about the plan and the post: only this organization's own data, through the scope.
    content = auth.scope.get(ContentItem, body.content_id) if body.content_id else None
    if body.content_id and content is None:
        raise HTTPException(404, "No such post")
    plan = auth.scope.get(ContentPlan, body.plan_id or (content.plan_id if content else 0) or 0)
    if body.plan_id and plan is None:
        raise HTTPException(404, "No such plan")
    plan_ctx = plans.for_ai(auth.scope, plan)
    if plan_ctx is None and body.plan is not None:
        tmp = ContentPlan(goal="other", channels=[])
        plans.apply(auth.scope, tmp, body.plan)
        plan_ctx = plans.for_ai(auth.scope, tmp)
    facts = []
    if content is not None and content.title:
        last = max(auth.scope.all(Revision, Revision.content_id == content.id), key=lambda r: r.rev, default=None)
        t = (last.title if last and last.title else content.title)
        facts.append(f"Title: {t}")
    mid = body.media_id or (content.media_id if content else None)
    m = auth.scope.get(MediaItem, mid) if mid else None
    if m is not None and not m.removed_at:
        facts.append(f"The post carries a {('picture' if m.kind == 'image' else 'video')}" + (f": {m.alt}" if getattr(m, "alt", None) else f" called \"{m.title}\""))

    b = brand.approved(auth.scope)
    org = db.get(Organization, auth.org_id)
    system = postai.context(org.name if org else "", b[1] if b else None, plan_ctx, platforms, postai.today_words(org.timezone if org else "UTC"))
    if body.task == "describe" and content is not None:
        facts += _service_facts(auth, content)
    user = postai.ask_for(body.task, idea=body.idea.strip(), text=transcript or body.text.strip(), how=body.how, hint=body.hint.strip(),
                          platforms=platforms or (["youtube"] if body.task == "describe" else []), facts="\n".join(facts))
    try:
        text, tin, tout = askai.chat(cfg, system, user, getattr(request.app.state, "ai_transport", None),
                                     max_tokens=2500 if body.task in ("write", "versions", "describe") else 1200)
    except askai.AIError as e:
        raise HTTPException(422, str(e)) from e
    askai.add_spent(db, auth.org_id, askai.cost(cfg, tin, tout))  # counted whether or not the answer is usable
    try:
        out = postai.check(body.task, postai.parse(text), b[1] if b else None, platforms)
    except askai.AIError as e:
        db.commit()
        raise HTTPException(422, str(e)) from e
    # The audit line says what kind of help was asked for, never the words.
    auth.scope.audit(f"postai.{body.task}", str(content.id) if content else "", platforms=platforms, how=body.how or None)
    db.commit()
    return {**out, "task": body.task, "brand_rev": b[0] if b else None, "ai": _ai_state(request, auth)}


def _service_transcript(request: Request, auth: Auth, content_id: int | None) -> str:
    """The transcript of a service's recording as timed lines, or a refusal in plain words (before any AI is paid for)."""
    c = auth.scope.get(ContentItem, content_id) if content_id else None
    if c is None or c.kind != "broadcast" or not c.media_id:
        raise HTTPException(422, "Choose the service to write for")
    mid = postplan.source_media(auth.scope, c.media_id)
    rows = [m for m in auth.scope.all(MediaItem, MediaItem.parent_id == mid, MediaItem.removed_at.is_(None), order_by=MediaItem.id)
            if m.filename == "transcript.json"]
    if not rows:
        raise HTTPException(409, "This recording has no transcript yet. Transcribe it first, then try again.")
    try:
        doc = json.loads(media_path(request.app.state.settings.media_dir, rows[-1]).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise HTTPException(409, "The transcript couldn't be read. Transcribe the recording again.") from e
    lines = []
    for s in doc.get("segments") or []:
        t = " ".join(str(s.get("text") or "").split())
        if t and isinstance(s.get("start"), (int, float)):
            sec = int(s["start"])
            lines.append(f"[{sec // 60}:{sec % 60:02d}] {t}")
    text = "\n".join(lines)
    if len(text) < 200:
        raise HTTPException(409, "The transcript has almost no speech in it, so there is nothing to write from.")
    return text[: postai.MAX_TRANSCRIPT]


def _service_facts(auth: Auth, c: ContentItem) -> list[str]:
    """What the AI may name besides the transcript: the schedule, its usual speaker and the date it airs."""
    out = []
    s = auth.scope.get(Series, c.series_id) if c.series_id else None
    if s is not None:
        out.append(f"It is part of: {s.name}")
        if s.default_speaker:
            out.append(f"Usual speaker: {s.default_speaker}")
    return out


# ---- content plans -------------------------------------------------------------------------------------------------------

@router.get("/api/plans")
def list_plans(auth: Auth = Depends(current)):
    return [plans.row(auth.scope, p) for p in auth.scope.all(ContentPlan, order_by=ContentPlan.id.desc()) if not p.archived_at]


@router.get("/api/plans/{plan_id}")
def get_plan(plan_id: int, auth: Auth = Depends(current)):
    p = auth.scope.get(ContentPlan, plan_id)
    if not p:
        raise HTTPException(404, "No such plan")
    return plans.row(auth.scope, p)


@router.patch("/api/plans/{plan_id}")
def edit_plan(plan_id: int, body: plans.PlanIn, auth: Auth = Depends(require("content.write"))):
    """A plan's goal, brief, dates and channels. Changing them never changes a post's words or an approval."""
    p = auth.scope.get(ContentPlan, plan_id)
    if not p or p.archived_at:
        raise HTTPException(404, "No such plan")
    plans.apply(auth.scope, p, body)
    auth.scope.audit("plan.edit", str(p.id), goal=p.goal)
    return plans.row(auth.scope, p)
