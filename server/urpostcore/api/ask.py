"""Ask urPost, part 1: one search box for everything in the workspace. No AI is called and nothing is changed.

Finds posts (title or any revision's words), library files and designs, schedules and channels, and says where
each one opens. Only what the signed-in person's organization owns is searched (through the scope), and archived or
removed things are left out.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..deps import Auth, current
from ..models import Channel, ContentItem, Design, MediaItem, Revision, Series, now
from ..security import can

router = APIRouter(prefix="/api/ask", tags=["ask"])

PER_GROUP = 6


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"


def _snippet(text: str, q: str, width: int = 90) -> str:
    flat = " ".join(text.split())
    at = flat.lower().find(q.lower())
    if at < 0:
        return flat[:width]
    start = max(0, at - 25)
    return ("…" if start else "") + flat[start:start + width] + ("…" if start + width < len(flat) else "")


@router.get("/search")
def search(q: str = Query("", max_length=100), auth: Auth = Depends(current)):
    q = " ".join(q.split())
    if len(q) < 2:
        return {"q": q, "groups": []}
    pat = _like(q)
    s = auth.scope
    groups: list[dict] = []

    by_title = s.all(ContentItem, ContentItem.archived_at.is_(None), ContentItem.title.ilike(pat, escape="\\"),
                     order_by=ContentItem.id.desc())
    revs = s.all(Revision, Revision.body.ilike(pat, escape="\\"), order_by=Revision.id.desc())
    seen: dict[int, str] = {c.id: "" for c in by_title}
    kinds = {c.id: c for c in by_title}
    for r in revs:
        if r.content_id in seen and seen[r.content_id]:
            continue
        c = kinds.get(r.content_id) or s.get(ContentItem, r.content_id)
        if not c or c.archived_at is not None:
            continue
        kinds[c.id] = c
        seen[c.id] = _snippet(r.body, q)
    posts = [{"id": cid, "title": kinds[cid].title or f"Post {cid}", "detail": seen[cid] or kinds[cid].kind.capitalize(),
              "go": {"tab": "content", "open": {"content": cid}}} for cid in list(seen)[:PER_GROUP]]
    if posts:
        groups.append({"name": "Posts", "items": posts})

    files = [m for m in s.all(MediaItem, MediaItem.parent_id.is_(None), MediaItem.removed_at.is_(None),
                              MediaItem.title.ilike(pat, escape="\\") | MediaItem.filename.ilike(pat, escape="\\")
                              | MediaItem.alt.ilike(pat, escape="\\"), order_by=MediaItem.id.desc())][:PER_GROUP]
    if files:
        groups.append({"name": "Files", "items": [{"id": m.id, "title": m.title, "detail": m.kind.capitalize() + (" · Generated" if m.generated else ""),
                                                   "go": {"tab": "library", "open": None}} for m in files]})

    designs = s.all(Design, Design.name.ilike(pat, escape="\\"), order_by=Design.id.desc())[:PER_GROUP]
    if designs:
        groups.append({"name": "Designs", "items": [{"id": d.id, "title": d.name, "detail": f"{d.width} × {d.height}",
                                                      "go": {"tab": "library", "open": None}} for d in designs]})

    sched = s.all(Series, Series.removed_at.is_(None), Series.name.ilike(pat, escape="\\"), order_by=Series.id.desc())[:PER_GROUP]
    if sched:
        groups.append({"name": "Schedules", "items": [{"id": x.id, "title": x.name, "detail": "Schedule",
                                                        "go": {"tab": "services", "open": {"view": "schedules"}}} for x in sched]})

    chans = s.all(Channel, Channel.status != "removed", Channel.name.ilike(pat, escape="\\") | Channel.external_name.ilike(pat, escape="\\"),
                  order_by=Channel.id.desc())[:PER_GROUP]
    if chans:
        groups.append({"name": "Channels", "items": [{"id": c.id, "title": c.name, "detail": c.external_name or c.kind,
                                                       "go": {"tab": "channels", "open": None}} for c in chans]})
    return {"q": q, "groups": groups}


# ---- part 2: a sentence becomes a plan, and "Do it" runs exactly that plan ------------------------------------------

from fastapi import HTTPException, Request  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from .. import askai, asksteps, modelcatalog  # noqa: E402
from ..deps import require  # noqa: E402
from ..models import AskPlan, as_utc  # noqa: E402


def _ai_view(request: Request, auth: Auth) -> dict:
    db = auth.scope.db
    v = askai.load(request.app.state.settings, db, request.app.state.box, auth.org_id)
    d = askai.DEFAULTS[v["provider"]]
    return {"configured": bool(v["api_key"]), "key_tail": v["api_key"][-4:] if v["api_key"] else "", "provider": v["provider"],
            "base_url": v["base_url"] or d["base"], "model": v["model"] or d["model"], "monthly_cap": v["monthly_cap"],
            "rate_in": v["rate_in"], "rate_out": v["rate_out"], "spent": round(askai.spent(db, auth.org_id), 4), "calls": askai.calls(db, auth.org_id)}


@router.get("/ai")
def ai_status(request: Request, auth: Auth = Depends(current)):
    return _ai_view(request, auth)


class AIIn(BaseModel):
    provider: str | None = None
    api_key: str | None = None  # blank keeps the saved key
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=100)
    monthly_cap: float | None = Field(default=None, ge=0, le=500)
    rate_in: float | None = Field(default=None, ge=0, le=1000)
    rate_out: float | None = Field(default=None, ge=0, le=1000)


@router.put("/ai")
def ai_save(body: AIIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    db, box, st = auth.scope.db, request.app.state.box, request.app.state.settings
    cur = askai.load(st, db, box, auth.org_id)
    if body.provider is not None and body.provider not in askai.PROVIDERS:
        raise HTTPException(422, "Provider must be anthropic, openai or compatible")
    new = {"provider": body.provider or cur["provider"], "api_key": (body.api_key or "").strip() or cur["api_key"],
           "base_url": cur["base_url"] if body.base_url is None else body.base_url.strip(),
           "model": cur["model"] if body.model is None else body.model.strip(),
           "monthly_cap": cur["monthly_cap"] if body.monthly_cap is None else body.monthly_cap,
           "rate_in": cur["rate_in"] if body.rate_in is None else body.rate_in,
           "rate_out": cur["rate_out"] if body.rate_out is None else body.rate_out}
    if new["base_url"] and not new["base_url"].startswith(("https://", "http://")):
        raise HTTPException(422, "The address starts with https://")
    askai.save(db, box, auth.org_id, new)
    auth.scope.audit("ask.ai.settings", "", provider=new["provider"], monthly_cap=new["monthly_cap"])
    db.commit()
    return _ai_view(request, auth)


class TryIn(BaseModel):
    provider: str | None = None
    api_key: str | None = None  # blank uses the saved key
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=100)


def _resolve(body: TryIn, request: Request, auth: Auth) -> dict:
    """The form as it stands now over what is saved. A saved key only goes to the saved or default address."""
    cur = askai.load(request.app.state.settings, auth.scope.db, request.app.state.box, auth.org_id)
    prov = body.provider or cur["provider"]
    if prov not in askai.PROVIDERS:
        raise HTTPException(422, "Provider must be anthropic, openai or compatible")
    base = (body.base_url if body.base_url is not None else cur["base_url"]).strip() or askai.DEFAULTS[prov]["base"]
    key = (body.api_key or "").strip()
    if not key:
        key = cur["api_key"]
        if key and (prov != cur["provider"] or base != (cur["base_url"] or askai.DEFAULTS[cur["provider"]]["base"])):
            raise HTTPException(422, "Type the key again to use it with a different service or address.")
    if not base.startswith(("https://", "http://")):
        raise HTTPException(422, "The address starts with https://")
    return {**cur, "provider": prov, "base_url": base, "api_key": key, "model": (body.model if body.model is not None else cur["model"]).strip()}


@router.post("/ai/models")
def ai_models(body: TryIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    c = _resolve(body, request, auth)
    return modelcatalog.listing("text", c["provider"], c["base_url"], c["api_key"], getattr(request.app.state, "ai_transport", None))


@router.post("/ai/test")
def ai_test(body: TryIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    """One tiny question with the key and model on the form (nothing is saved). Counted against the monthly cap."""
    c = _resolve(body, request, auth)
    c["model"] = c["model"] or askai.DEFAULTS[c["provider"]]["model"]
    if not c["model"]:
        return {"ok": False, "message": "Pick a model first."}
    try:
        text, tin, tout = askai.chat(c, "Reply with one JSON object only.", 'Reply with {"ok": true} as JSON.', getattr(request.app.state, "ai_transport", None), max_tokens=50)
    except askai.AIError as e:
        return {"ok": False, "message": str(e)}
    askai.add_spent(auth.scope.db, auth.org_id, askai.cost(c, tin, tout))
    auth.scope.audit("ask.ai.test", "", provider=c["provider"], model=c["model"])
    auth.scope.db.commit()
    return {"ok": True, "message": f"Works: {c['model']} answered. This used a few tokens of this month's limit."}


@router.delete("/ai/key")
def ai_forget(request: Request, auth: Auth = Depends(require("library.settings"))):
    askai.forget_key(auth.scope.db, request.app.state.box, auth.org_id, request.app.state.settings)
    auth.scope.audit("ask.ai.key.remove", "")
    auth.scope.db.commit()
    return _ai_view(request, auth)


def _plan_row(p: AskPlan) -> dict:
    return {"id": p.id, "text": p.text, "say": p.say, "status": p.status, "ignored": p.ignored, "created_at": as_utc(p.created_at).isoformat(),
            "done_at": as_utc(p.done_at).isoformat() if p.done_at else None,
            "steps": [{k: s[k] for k in ("action", "label", "ok", "why", "status", "error")} for s in p.steps]}


def _mine(auth: Auth, plan_id: int) -> AskPlan:
    p = auth.scope.get(AskPlan, plan_id)
    if not p or (p.user_id != auth.user.id and auth.role not in ("owner", "admin")):
        raise HTTPException(404, "Not found")
    return p


class PlanIn(BaseModel):
    text: str = Field(min_length=3, max_length=600)


@router.post("/plan", status_code=201)
def make_plan(body: PlanIn, request: Request, auth: Auth = Depends(require("library.write"))):
    """Asks the AI for a plan. Nothing is changed; the plan waits for a person to tap Do it."""
    db, box, st = auth.scope.db, request.app.state.box, request.app.state.settings
    cfg = askai.load(st, db, box, auth.org_id)
    if not cfg["api_key"]:
        raise HTTPException(409, "Add an AI key in Settings › AI providers › Writing first.")
    if askai.spent(db, auth.org_id) >= cfg["monthly_cap"]:
        raise HTTPException(409, f"This month's AI limit of ${cfg['monthly_cap']:.2f} is reached. An owner or admin can raise it in Settings › AI providers › Writing.")
    import json
    user = ("Workspace data (JSON):\n" + json.dumps(asksteps.digest(auth), ensure_ascii=False) + "\n\nThe person's sentence:\n" + " ".join(body.text.split()))
    try:
        text, tin, tout = askai.chat(cfg, asksteps.system_prompt(), user, getattr(request.app.state, "ai_transport", None))
    except askai.AIError as e:
        raise HTTPException(422, str(e)) from e
    askai.add_spent(db, auth.org_id, askai.cost(cfg, tin, tout))  # counted whether or not the answer is usable
    try:
        raw = askai.parse_json(text)
    except askai.AIError as e:
        db.commit()
        raise HTTPException(422, str(e)) from e
    steps, ignored = [], 0
    for item in (raw.get("steps") if isinstance(raw.get("steps"), list) else [])[:8]:
        s = asksteps.check(auth, item) if isinstance(item, dict) else None
        if s is None:
            ignored += 1
        else:
            steps.append(s)
    plan = auth.scope.add(AskPlan(user_id=auth.user.id, text=" ".join(body.text.split())[:600], say=asksteps._text(raw.get("say"), 500),
                                  steps=steps, ignored=ignored))
    auth.scope.audit("ask.plan", str(plan.id), steps=len(steps), ignored=ignored, text=plan.text[:120])
    db.commit()
    return {**_plan_row(plan), **_ai_view(request, auth)}


@router.get("/plans")
def recent_plans(auth: Auth = Depends(current)):
    mine = auth.scope.all(AskPlan, AskPlan.user_id == auth.user.id, AskPlan.status != "dismissed", order_by=AskPlan.id.desc())[:10]
    return [_plan_row(p) for p in mine]


@router.post("/plans/{plan_id}/do")
def do_plan(plan_id: int, request: Request, auth: Auth = Depends(current)):
    """Runs the plan's checked steps, each one again checked against today's data and the person's role."""
    p = _mine(auth, plan_id)
    if p.user_id != auth.user.id:
        raise HTTPException(403, "Only the person who asked can run this plan")
    if p.status != "proposed":
        raise HTTPException(409, "This plan has already been run or put away")
    db, steps, did = auth.scope.db, [], 0
    for s in p.steps:
        s = dict(s)
        if not s["ok"]:
            s["status"] = "skipped"
            steps.append(s)
            continue
        fresh = asksteps.check(auth, {"action": s["action"], **s["params"]})
        if not fresh or not fresh["ok"]:
            s["status"], s["error"] = "failed", (fresh or {}).get("why") or "No longer possible"
            steps.append(s)
            continue
        try:
            with db.begin_nested():
                s["undo"] = asksteps.run_step(request, auth, s)
            s["status"], did = "done", did + 1
        except HTTPException as e:
            s["status"], s["error"] = "failed", str(e.detail)
        steps.append(s)
    p.steps, p.status, p.done_at = steps, "done", now()
    auth.scope.audit("ask.do", str(p.id), done=did, failed=sum(1 for s in steps if s["status"] == "failed"))
    db.commit()
    return _plan_row(p)


@router.post("/plans/{plan_id}/undo")
def undo_plan(plan_id: int, request: Request, auth: Auth = Depends(current)):
    p = _mine(auth, plan_id)
    if p.status != "done":
        raise HTTPException(409, "There is nothing to undo")
    db, steps = auth.scope.db, [dict(s) for s in p.steps]
    for s in reversed(steps):
        if s["status"] != "done" or not s.get("undo"):
            continue
        if not can(auth.role, asksteps.CATALOG[s["action"]][0]):
            s["error"] = "Your role can't undo this"
            continue
        try:
            with db.begin_nested():
                asksteps.undo_step(request, auth, s["undo"])
            s["status"], s["error"] = "undone", ""
        except HTTPException as e:
            s["error"] = f"Couldn't undo: {e.detail}"
    p.steps = steps
    if not any(s["status"] == "done" for s in steps):
        p.status = "undone"
    auth.scope.audit("ask.undo", str(p.id), undone=sum(1 for s in steps if s["status"] == "undone"))
    db.commit()
    return _plan_row(p)


@router.post("/plans/{plan_id}/dismiss")
def dismiss_plan(plan_id: int, auth: Auth = Depends(current)):
    p = _mine(auth, plan_id)
    if p.status == "proposed":
        p.status = "dismissed"
        auth.scope.audit("ask.dismiss", str(p.id))
    return _plan_row(p)
