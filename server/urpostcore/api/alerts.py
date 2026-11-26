from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import alerts
from ..deps import Auth, current, require
from datetime import timedelta

from ..models import Alert, as_utc, now

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


class TelegramIn(BaseModel):
    enabled: bool = False
    chat_id: str = Field("", max_length=100)
    chat_name: str = Field("", max_length=200)
    token: str | None = None  # None keeps the saved one, "" removes it


class EmailIn(BaseModel):
    enabled: bool = False
    host: str = Field("", max_length=200)
    port: int = Field(587, ge=1, le=65535)
    security: Literal["starttls", "ssl", "none"] = "starttls"
    user: str = Field("", max_length=200)
    sender: str = Field("", max_length=320)
    to: list[str] = Field(default_factory=list, max_length=20)
    password: str | None = None  # None keeps the saved one, "" removes it


class SettingsIn(BaseModel):
    kinds: dict[str, bool] = Field(default_factory=dict)
    telegram: TelegramIn = Field(default_factory=TelegramIn)
    email: EmailIn = Field(default_factory=EmailIn)


def _public(cfg: dict, sec: dict) -> dict:
    """Never a token or a password: only whether one is saved."""
    ready = alerts.outlets(cfg, sec)
    return {
        "kinds": cfg["kinds"],
        "telegram": {**cfg["telegram"], "has_token": bool(sec.get("telegram_token")), "ready": ready["telegram"]},
        "email": {**cfg["email"], "has_password": bool(sec.get("smtp_password")), "ready": ready["email"]},
    }


def _row(a: Alert) -> dict:
    return {"id": a.id, "kind": a.kind, "title": a.title, "body": a.body, "entry_id": a.entry_id,
            "delivery": {k: v for k, v in (a.delivery or {}).items() if k != "pending"},
            "pending": bool((a.delivery or {}).get("pending")), "created_at": as_utc(a.created_at).isoformat()}


@router.get("")
def recent(auth: Auth = Depends(current)):
    return [_row(a) for a in auth.scope.all(Alert, order_by=Alert.id.desc())[:50]]


def _unsent(a: Alert) -> bool:
    return bool((a.delivery or {}).get("pending"))


@router.delete("/{alert_id}")
def dismiss(alert_id: int, auth: Auth = Depends(require("alerts.manage"))):
    """Removes one alert from the list. The audit log it came from stays."""
    a = auth.scope.get(Alert, alert_id)
    if not a:
        raise HTTPException(404, "Not found")
    if _unsent(a):
        raise HTTPException(409, "It is still being sent. Try again in a moment")
    auth.scope.db.delete(a)
    return {"ok": True, "removed": 1}


class ClearIn(BaseModel):
    kind: Literal["problem", "update"] | None = None  # only this kind; none = both
    older_than_days: int | None = Field(None, ge=0, le=3650)  # only alerts at least this old; none = any age


@router.post("/clear")
def clear(body: ClearIn, auth: Auth = Depends(require("alerts.manage"))):
    """Clears alerts from the list in one go: all, one kind, and/or only the older ones. Alerts still being sent are kept.
    The audit log (the record every alert is made from) is never touched."""
    cutoff = now() - timedelta(days=body.older_than_days) if body.older_than_days is not None else None
    rows = [a for a in auth.scope.all(Alert) if not _unsent(a) and (body.kind is None or a.kind == body.kind)
            and (cutoff is None or as_utc(a.created_at) <= cutoff)]
    for a in rows:
        auth.scope.db.delete(a)
    auth.scope.audit("alerts.clear", "", removed=len(rows), kind=body.kind or "all", older_than_days=body.older_than_days)
    return {"ok": True, "removed": len(rows)}


@router.get("/settings")
def get_settings(request: Request, auth: Auth = Depends(current)):
    cfg, sec = alerts.get_config(auth.scope.db, request.app.state.box, auth.org_id)
    return _public(cfg, sec)


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request, auth: Auth = Depends(require("alerts.manage"))):
    to = [x.strip() for x in body.email.to if x.strip()]
    if any("@" not in x for x in to):
        raise HTTPException(422, "Each email address needs an @")
    cfg = {
        "kinds": {k: bool(body.kinds.get(k, True)) for k in alerts.KINDS},
        "telegram": {"enabled": body.telegram.enabled, "chat_id": body.telegram.chat_id.strip(),
                     "chat_name": body.telegram.chat_name.strip()},
        "email": {"enabled": body.email.enabled, "host": body.email.host.strip(), "port": body.email.port,
                  "security": body.email.security, "user": body.email.user.strip(), "sender": body.email.sender.strip(), "to": to},
    }
    secrets = {"telegram_token": body.telegram.token.strip() if body.telegram.token is not None else None,
               "smtp_password": body.email.password if body.email.password is not None else None}
    box = request.app.state.box
    alerts.save_config(auth.scope.db, box, auth.org_id, cfg, secrets, auth.user.id)
    auth.scope.audit("alerts.settings", "", telegram="on" if cfg["telegram"]["enabled"] else "off",
                     email="on" if cfg["email"]["enabled"] else "off")
    return _public(*alerts.get_config(auth.scope.db, box, auth.org_id))


class TestIn(BaseModel):
    outlet: Literal["telegram", "email"] | None = None
    samples: bool = False  # one message with every broadcast alert, worded by the real code


@router.post("/test")
def send_test(body: TestIn, request: Request, auth: Auth = Depends(require("alerts.manage"))):
    cfg, sec = alerts.get_config(auth.scope.db, request.app.state.box, auth.org_id)
    ready = alerts.outlets(cfg, sec)
    if not (ready.get(body.outlet, False) if body.outlet else any(ready.values())):
        raise HTTPException(409, "Turn on Telegram or email and fill it in first")
    if body.samples:
        title = "Sample broadcast alerts"
        text = "These are examples of what you'd receive during a broadcast. Nothing is wrong.\n\n" + \
               "\n\n".join(f"{t}\n{b}" for t, b in alerts.samples())
    else:
        title, text = "Test alert from urPost", "This is where urPost tells you when a broadcast drops, recovers, can't start or needs a decision. Nothing is wrong."
    result = alerts.deliver(cfg, sec, title, text, only=body.outlet)
    auth.scope.audit("alerts.test", body.outlet or "all", samples=body.samples,
                     **{k: ("sent" if v == "sent" else "failed") for k, v in result.items()})
    return {"results": result}


class ChatsIn(BaseModel):
    token: str | None = None  # a token being typed in; else the saved one


@router.post("/telegram/chats")
def find_chats(body: ChatsIn, request: Request, auth: Auth = Depends(require("alerts.manage"))):
    _, sec = alerts.get_config(auth.scope.db, request.app.state.box, auth.org_id)
    token = (body.token or "").strip() or sec.get("telegram_token")
    if not token:
        raise HTTPException(409, "Paste the bot's token first")
    try:
        return {"chats": alerts.telegram_chats(token)}
    except ValueError as e:
        raise HTTPException(502, str(e)) from None
