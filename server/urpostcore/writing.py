"""Reserve the maximum configured writing cost in a short transaction. No network I/O under a write lock."""
from __future__ import annotations

import hashlib
import json
import math
import re
from uuid import uuid4

from fastapi import HTTPException

from . import askai
from .deps import Auth
from .models import Organization, WorkspaceNote, now
from .scope import Scope
from .workspace import lock, read, write


def config(auth, request):
    return askai.load(request.app.state.settings, auth.scope.db, request.app.state.box, auth.org_id)


def model(cfg):
    return cfg["model"] or askai.DEFAULTS[cfg["provider"]]["model"]


def maximum(cfg, system, user, limit):
    # Use bytes as a conservative bound for byte-based tokenizers, plus framing and possible reasoning.
    extra = 4000 if cfg["provider"] != "anthropic" and re.match(r"(gpt-5|o\d)", model(cfg)) else 0
    tokens_in = len((system + user).encode()) + 512
    return math.ceil(askai.cost(cfg, tokens_in, limit + extra) * 1e6) / 1e6


def held(auth):
    return sum(n.value["maximum"] for n in auth.scope.all(WorkspaceNote, WorkspaceNote.topic == "writing_hold")
               if n.value["month"] == askai._month())


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def reserve(auth: Auth, cfg, system, user, limit, key=None):
    if not cfg["api_key"]:
        raise HTTPException(409, "Set up writing in Settings › AI providers first, or continue without AI.")
    lock(auth)
    auth.scope.db.expire_all()
    key = key or uuid4().hex
    if read(auth, "writing_hold", key):
        raise HTTPException(409, "This request is already in progress. Return to the service to check it.")
    amount = maximum(cfg, system, user, limit)
    if not 0 < amount or askai.spent(auth.scope.db, auth.org_id) + held(auth) + amount > cfg["monthly_cap"]:
        raise HTTPException(409, f"The monthly writing limit cannot cover this request (up to ${amount:.4f}). Continue manually or check AI providers.")
    write(auth, "writing_hold", {"maximum": amount, "month": askai._month(), "model": model(cfg)}, 0, key)
    auth.scope.db.commit()
    return key


def reconcile(db):
    """At single-process startup a prior reservation has no worker left to settle it."""
    from sqlalchemy import select
    for org_id in db.scalars(select(Organization.id)):
        scope = Scope(db, org_id)
        for hold in scope.all(WorkspaceNote, WorkspaceNote.topic == "writing_hold"):
            _settle(scope, hold, None, uncertain=True)
    db.commit()


def _settle(scope, hold, cost, *, uncertain):
    amount = hold.value["maximum"] if uncertain else cost
    if amount is not None and hold.value["month"] == askai._month():
        askai.add_spent(scope.db, scope.org_id, amount)
    scope.audit("writing.usage", hold.subject, model=hold.value["model"], reserved=hold.value["maximum"],
                estimated=uncertain, charged=amount)
    scope.db.delete(hold)


def complete(auth, key, cost, *, uncertain=False, commit=True):
    lock(auth)
    db = auth.scope.db
    db.expire_all()
    hold = read(auth, "writing_hold", key)
    if hold is None:
        raise HTTPException(409, "The writing reservation has changed. Check activity before trying again.")
    _settle(auth.scope, hold, cost, uncertain=uncertain)
    if commit:
        db.commit()


def suggestions(auth, request, cfg, system, user, limit, *, topic, key, validate, private=False):
    """Reuse checked suggestions, including when two tabs arrive together."""
    lock(auth)
    auth.scope.db.expire_all()
    saved = read(auth, topic, key, private=private)
    if saved:
        return {**saved.value, "reused": True}

    def save(text, usage):
        value = validate(text, usage)
        return write(auth, topic, value, 0, key, private=private).value

    return chat(auth, request, cfg, system, user, limit, key=key, save=save)


def chat(auth, request, cfg, system, user, limit=1500, *, key=None, save=None):
    key = reserve(auth, cfg, system, user, limit, key)
    try:
        text, tin, tout = askai.chat(cfg, system, user, getattr(request.app.state, "ai_transport", None), max_tokens=limit)
    except askai.AIError as exc:
        # An explicit rejection did not run the model. A network timeout has an ambiguous outcome.
        complete(auth, key, None, uncertain="Couldn't reach" in str(exc))
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        complete(auth, key, None, uncertain=True)
        raise HTTPException(502, "The provider returned an unreadable result. Check usage before retrying.") from exc
    cost = askai.cost(cfg, max(tin, 0), max(tout, 0))
    estimated = not tin or not tout or not math.isfinite(cost)
    usage = {"model": model(cfg), "provider": cfg["provider"], "at": now().isoformat(),
             "cost": maximum(cfg, system, user, limit) if estimated else cost, "estimated": estimated}
    complete(auth, key, cost, uncertain=estimated, commit=save is None)
    if save is None:
        return text, usage
    # Settle usage and replace the hold with safe suggestions in one commit.
    # Even an invalid answer consumed tokens. Never cache the provider's raw response.
    db = auth.scope.db
    try:
        with db.begin_nested():
            return save(text, usage)
    finally:
        db.commit()
