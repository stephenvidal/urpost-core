"""One read that answers "is this server ready for a real church service?". It only reads; each row says what is
set up, what is not, and where to fix it. Nothing here changes anything or reaches outside."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Request

from .. import alerts, backup, heartbeat, offsite
from ..deps import Auth, require
from ..models import Broadcast, Channel, as_utc, now
from .alerts import _public

router = APIRouter(prefix="/api/cutover", tags=["cutover"])


def _row(key: str, label: str, state: str, detail: str, fix: str = "") -> dict:
    # state: ok | todo | warn. `fix` names the screen that sets it right.
    return {"key": key, "label": label, "state": state, "detail": detail, "fix": fix}


@router.get("")
def readiness(request: Request, auth: Auth = Depends(require("channels.manage"))):
    s = request.app.state.settings
    db, scope = auth.scope.db, auth.scope
    rows: list[dict] = []

    url = (s.public_url or "").strip()
    rows.append(_row("address", "Public https address", "ok" if url.startswith("https://") else "todo",
                     url if url.startswith("https://") else "URPOST_PUBLIC_URL isn't an https address. Sign-in links, Instagram media and alerts need it."))
    rows.append(_row("cookies", "Secure sign-in cookies", "ok" if s.secure_cookies else "warn",
                     "On" if s.secure_cookies else "URPOST_SECURE_COOKIES is off. Turn it on behind https."))

    chans = [c for c in scope.all(Channel) if c.status != "removed"]
    live_kinds = [c for c in chans if c.provider in ("youtube", "facebook")]
    bad = [c.name for c in live_kinds if c.status != "connected"]
    rows.append(_row("channels", "Live channels connected and checked",
                     "todo" if not live_kinds else "warn" if bad else "ok",
                     "No YouTube or Facebook channel is connected yet." if not live_kinds
                     else (f"Login not checked or failing: {', '.join(bad)}" if bad else ", ".join(c.name for c in live_kinds)), "channels"))

    cfg, sec = alerts.get_config(db, request.app.state.box, auth.org_id)
    pub = _public(cfg, sec)
    ready = bool(pub["telegram"]["ready"] or pub["email"]["ready"])
    rows.append(_row("alerts", "Alerts reach a person", "ok" if ready else "todo",
                     "Telegram or email is set up." if ready else "Neither Telegram nor email is set up.", "alerts"))

    beat = heartbeat.has_token(db, auth.org_id) or bool(s.heartbeat_token)
    rows.append(_row("heartbeat", "Outside check key", "ok" if beat else "warn",
                     "A key exists. Confirm the Cloudflare Worker is running." if beat
                     else "No key yet. Without it nobody is told if urPost itself goes down.", "alerts"))

    age = backup.newest_age_s(s)
    rows.append(_row("backup", "A recent backup", "todo" if age is None else "warn" if age > 2 * 86400 else "ok",
                     "No backup has been made." if age is None else f"Newest is {age / 3600:.0f} hours old."))

    off = offsite.status(db, request.app.state.box, auth.org_id)
    if not off["enabled"]:
        rows.append(_row("offsite", "Off-site backup copy", "todo", "Backups only live on this server's disk. Turn on the copy to R2.", "backups"))
    elif off["last_error"] or not off["last_ok_at"]:
        rows.append(_row("offsite", "Off-site backup copy", "warn", off["last_error"] or "Turned on; no copy has gone up yet.", "backups"))
    elif not off["last_verified_at"]:
        rows.append(_row("offsite", "Off-site backup copy", "warn", "Copies are going up, but a restore test hasn't been run.", "backups"))
    else:
        rows.append(_row("offsite", "Off-site backup copy", "ok", "Copied and restore-tested.", "backups"))

    soon = [b for b in scope.all(Broadcast, Broadcast.status.in_(("scheduled", "primed")), order_by=Broadcast.publish_at)
            if as_utc(b.publish_at) > now() - timedelta(minutes=1)]
    nxt = soon[0] if soon else None
    if nxt is None:
        rows.append(_row("preflight", "Next live service passed its checks", "todo", "No live service is scheduled.", "services"))
    else:
        done = nxt.checks or {}
        last = done[max(done, key=lambda k: done[k].get("at", ""))] if done else None
        rows.append(_row("preflight", "Next live service passed its checks",
                         "warn" if last is None else "ok" if last.get("ok") else "todo",
                         f"{as_utc(nxt.publish_at):%b %d %H:%M} UTC. " + ("Checks haven't run yet; they start the day before." if last is None
                         else "All checks passed." if last.get("ok") else "A check failed. Open the service."), "services"))

    return {"rows": rows, "ready": all(r["state"] == "ok" for r in rows)}
