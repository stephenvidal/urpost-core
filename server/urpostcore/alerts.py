"""Alerts: turn what the server records into messages the team sees, and send them to Telegram and email.

Ported from the hub's notify.py. Every pass reads audit events after a stored cursor, so nothing is missed across
restarts and nothing is told twice (one Alert per audit event, enforced by a unique column). Each alert is sent to
each outlet once; a failed send is written on the alert, never retried in a loop. An alert that was made but not
yet sent when the server stopped is sent after the restart if it is still recent, and marked skipped if not.

Kinds: "problem" (drops, failed starts, needs a decision, pre-flight problems, posts that didn't go out, and the
recoveries that answer them, so whoever heard about a drop also hears it's back) and "update" (live now, finished,
ready to go, posted).
"""

from __future__ import annotations

import logging
import smtplib
import ssl
import threading
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import addons
from .broadcast.preflight import STAGE_LABEL
from .models import (Alert, AlertSetting, AuditEvent, Broadcast, CalendarEntry, Channel, ContentItem, Delivery,
                     Organization, ServerState, as_utc, now as utcnow)
from .platforms import http
from .scope import Scope
from .series import org_tz

log = logging.getLogger("urpost.alerts")

KINDS = ("problem", "update")
CURSOR = "alerts_cursor"
RESEND_WITHIN = timedelta(minutes=30)  # an alert left unsent by a restart is still worth sending this long after
DEFAULTS: dict[str, Any] = {
    "kinds": {k: True for k in KINDS},
    "telegram": {"enabled": False, "chat_id": "", "chat_name": ""},
    "email": {"enabled": False, "host": "", "port": 587, "security": "starttls", "user": "", "sender": "", "to": []},
}
SECURITY = ("starttls", "ssl", "none")


# ---- Settings ---------------------------------------------------------------------------------------------

def get_config(db: Session, box, org_id: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """(public config, secrets). Secrets: telegram_token, smtp_password. Only the server ever reads the secrets."""
    row = Scope(db, org_id).one(AlertSetting)
    stored = (row.config if row else None) or {}
    cfg = {**DEFAULTS, **stored}
    for k in ("kinds", "telegram", "email"):
        cfg[k] = {**DEFAULTS[k], **(stored.get(k) or {})}
    return cfg, box.open(row.sealed) if row else {}


def save_config(db: Session, box, org_id: int, cfg: dict[str, Any], secrets_patch: dict[str, str | None],
                actor_id: int | None = None) -> None:
    """None keeps what is stored, "" clears it, anything else replaces it."""
    scope = Scope(db, org_id)
    row = scope.one(AlertSetting) or scope.add(AlertSetting())
    current = box.open(row.sealed)
    for k, v in secrets_patch.items():
        if v is None:
            continue
        if v:
            current[k] = v
        else:
            current.pop(k, None)
    row.config, row.sealed, row.updated_by, row.updated_at = cfg, box.seal(current), actor_id, utcnow()


def outlets(cfg: dict[str, Any], sec: dict[str, Any]) -> dict[str, bool]:
    """Which outlets are set up well enough to send."""
    tg, em = cfg["telegram"], cfg["email"]
    return {
        "telegram": bool(tg.get("enabled") and tg.get("chat_id") and sec.get("telegram_token")),
        "email": bool(em.get("enabled") and em.get("host") and em.get("to")),
    }


# ---- Wording: one function for the real alerts and the samples ---------------------------------------------

Found = tuple[str, str, str]  # (kind, title, body)


def describe(action: str, d: dict[str, Any], label: str, *, note: str = "", receipt: dict | None = None,
             channel: str = "") -> Found | None:
    """(kind, title, body) for an event worth telling people about, else None. Pure: the samples use it too."""
    if action == "broadcast.status":
        status = d.get("status")
        if status == "live" and d.get("resumed"):
            return "problem", f"Picked back up: {label}", "The server restarted during the broadcast and rejoined it at the service clock."
        if status == "live":
            return "update", f"Live now: {label}", "Broadcasting to every destination."
        if status == "recovery_required":
            return "problem", f"Needs a decision: {label}", note or "Check each destination, then close the broadcast."
        if status == "completed" and not d.get("closed_by"):
            outcomes = (receipt or {}).get("destinations") or {}
            bad = [n for n, o in outcomes.items() if o.get("status") in {"failed", "interrupted"}]
            if bad:
                body = "; ".join(f"{n}: {outcomes[n].get('summary') or outcomes[n].get('error') or 'failed'}" for n in bad)
                return "problem", f"Finished with problems: {label}", body
            n = len(outcomes)
            return "update", f"Finished: {label}", f"Reached {n} destination{'s' if n != 1 else ''}. Replays are saving."
        return None
    if action == "broadcast.held":
        return "problem", f"Needs a decision: {label}", (d.get("why") or note or "") + " Nothing goes live late on its own; pick a new time."
    if action == "broadcast.checks":
        when = STAGE_LABEL.get(d.get("stage"), "")
        if not d.get("ok"):
            return "problem", f"Pre-flight problem ({when}): {label}", "; ".join(d.get("failed") or [])
        if d.get("stage") in {"hour", "manual"}:
            return "update", f"Ready to go: {label}", f"Every check passed {when}, including a test stream."
        return None
    if action == "broadcast.destination":
        what = {"dropped": "Stream dropped", "back": "Back on air", "retrying": "Couldn't start", "failed": "Not on air",
                "recreated": "New event"}.get(d.get("status"))
        if what is None:
            return None
        return "problem", f"{what} on {d.get('channel') or 'a destination'}: {label}", d.get("detail") or ""
    if action == "delivery.failed":
        return "problem", f"Not posted on {channel or 'a channel'}: {label}", note
    if action == "delivery.unknown":
        return "problem", f"Check {channel or 'a channel'}: {label}", note
    if action == "delivery.sent":
        return "update", f"Posted on {channel or 'a channel'}: {label}", ""
    if action == "calendar.held":
        return "problem", f"On hold: {label}", note or "It missed its time by more than 2 hours, so it was not sent. Pick a new time."
    if action == "service.hide":
        who = d.get("by") or "Someone"
        return ("update", f"Hidden on air without approval: {label}",
                f"{who} hid {d.get('range') or 'a part'}{(' (' + d['note'] + ')') if d.get('note') else ''}. It fades to black "
                "with the sound off. It can only hide; the approved service is otherwise unchanged.")
    if action == "service.unhide":
        who = d.get("by") or "Someone"
        return "update", f"Shown again: {label}", f"{who} removed the emergency hide at {d.get('range') or 'a part'}, so that part airs as approved."
    if action == "series.needs_recording":
        return ("problem", f"No recording yet: {label}",
                "Nothing is ready for it. Tag an approved live broadcast for this service, or skip the week. "
                "A service with no recording does not go live.")
    if action == "series.missed":
        return "problem", f"Nothing went live: {label}", "Its time passed with no recording ready, so nothing was broadcast."
    if action == "series.filled":
        return "update", f"Scheduled: {label}", f"{d.get('title') or 'A recording'} will go live."
    return None


def describe_streambox(action: str, d: dict[str, Any]) -> Found | None:
    title = d.get("title") or d.get("series") or "A recording"
    if action == "streambox.ready":
        return "update", f"Recording filed: {title}", "It is in the library and waiting for approval. It will air by its schedule once an admin approves it."
    if action == "streambox.needs_decision":
        return "problem", f"Where should it go? {title}", (d.get("why") or "It matches no schedule") + ". It is saved in the library; open Streambox to choose a date."
    if action == "streambox.missed":
        return "problem", f"No feed arrived: {d.get('series') or 'a schedule'}", \
            "The streambox did not start recording. Check the box, then use an earlier recording for the empty week or skip it."
    if action == "streambox.failed":
        return "problem", "A streambox recording was not filed", d.get("why") or "Check Streambox."
    if action == "streambox.r2_failed":
        return "problem", "The R2 copy did not finish", (d.get("why") or "") + " The recording itself is safe in the library. Retry from Streambox."
    if action == "streambox.gaps":
        from .streambox import describe_gaps
        return "problem", f"The recording skips: {title}", describe_gaps(int(d.get("drops") or 0), float(d.get("missing_s") or 0))
    if action == "streambox.codec":
        return "problem", f"Check the video format: {title}", \
            f"It arrived as {d.get('video') or '?'}/{d.get('audio') or '?'}, not H.264/AAC. Facebook live needs H.264, so re-encode it before it goes live."
    return None


def _entry_label(db: Session, entry: CalendarEntry | None) -> str:
    if entry is None:
        return "A calendar entry"
    c = db.get(ContentItem, entry.content_id)
    return (c.title.strip() if c and c.title.strip() else "Untitled")[:200]


KIND_WORDS = {"transcribe": "transcripts", "draft": "AI drafts", "clip": "clip videos"}


def derive(db: Session, ev: AuditEvent) -> tuple[Found, int | None] | None:
    """The alert for one audit event and the calendar entry it is about, or None."""
    d = ev.detail or {}
    if ev.action.startswith("broadcast."):
        bc = db.get(Broadcast, int(ev.subject)) if ev.subject.isdigit() else None
        if bc is None:
            return None
        entry = db.get(CalendarEntry, bc.entry_id)
        found = describe(ev.action, d, _entry_label(db, entry), note=bc.note or "", receipt=bc.receipt)
        return (found, bc.entry_id) if found else None
    if ev.action.startswith("delivery."):
        entry_id, _, channel_id = ev.subject.partition(":")
        if not (entry_id.isdigit() and channel_id.isdigit()):
            return None
        entry, ch = db.get(CalendarEntry, int(entry_id)), db.get(Channel, int(channel_id))
        row = db.scalars(select(Delivery).where(Delivery.entry_id == int(entry_id), Delivery.channel_id == int(channel_id))).first()
        found = describe(ev.action, d, _entry_label(db, entry), note=(row.error if row else "") or "", channel=ch.name if ch else "")
        return (found, int(entry_id)) if found else None
    if ev.action == "addon.quiet":
        what = KIND_WORDS.get(ev.subject, ev.subject)
        waited = d.get("minutes") or 0
        return ("problem", f"Waiting on an add-on: {what}",
                f"Work for {what} has waited {waited} minutes and nothing that makes them has checked in for a while. "
                "If it runs on another computer, check that it is on and online. Nothing is lost; the work starts when it returns."), None
    if ev.action == "channel.expiring":
        from .logins import describe as describe_login
        return describe_login(d), None
    if ev.action == "limits.over":
        from .limits import describe as describe_limit
        return describe_limit(d), None
    if ev.action.startswith("streambox."):
        found = describe_streambox(ev.action, d)
        return (found, None) if found else None
    if ev.action.startswith("series."):
        try:
            when = datetime.fromisoformat(d["when"]).astimezone(org_tz(db, ev.org_id))
            label = f"{d.get('series') or 'Service'}, {when:%a %b} {when.day} at {when:%I:%M %p}".replace(" 0", " ")
        except (KeyError, ValueError):
            label = d.get("series") or "Service"
        found = describe(ev.action, d, label)
        return (found, d.get("entry_id")) if found else None
    if ev.action in {"service.hide", "service.unhide"} and ev.subject.isdigit():
        c = db.get(ContentItem, int(ev.subject))
        label = (c.title.strip() if c and c.title.strip() else "A service")[:200]
        found = describe(ev.action, d, label)
        return (found, None) if found else None
    if ev.action == "calendar.held" and ev.subject.isdigit():
        entry = db.get(CalendarEntry, int(ev.subject))
        found = describe(ev.action, d, _entry_label(db, entry), note=(entry.note if entry else "") or "")
        return (found, int(ev.subject)) if found else None
    return None


# ---- Samples ---------------------------------------------------------------------------------------------

SAMPLE_LABEL = "Sunday Service"
_SAMPLES: list[tuple[str, dict[str, Any], str]] = [
    ("broadcast.destination", {"status": "dropped", "channel": "YouTube", "detail": "Dropped at 0:41:12. Reconnecting automatically."}, ""),
    ("broadcast.destination", {"status": "back", "channel": "YouTube", "detail": "Back on air after 0:00:18 off air."}, ""),
    ("broadcast.destination", {"status": "retrying", "channel": "Facebook Page",
                               "detail": "Couldn't start: the platform didn't answer in time. Trying again every 20 seconds."}, ""),
    ("broadcast.destination", {"status": "failed", "channel": "Facebook Page", "detail": "Never got on air: connection refused"}, ""),
    ("broadcast.checks", {"stage": "final", "ok": False, "failed": ["YouTube: the stream servers answer: 0 of 4 answered"]}, ""),
    ("broadcast.held", {"why": "It missed its start by more than 15 minutes."}, ""),
    ("broadcast.status", {"status": "recovery_required"}, "The server restarted during this broadcast. Check each destination, then close it."),
]


def samples() -> list[tuple[str, str]]:
    """(title, body) of each broadcast alert, worded by the same code as the real ones."""
    out = []
    for action, data, note in _SAMPLES:
        found = describe(action, data, SAMPLE_LABEL, note=note)
        if found:
            out.append((found[1], found[2]))
    return out


# ---- Sending ---------------------------------------------------------------------------------------------

def _link(public_url: str | None, entry_id: int | None) -> str:
    if not public_url:
        return ""
    base = public_url.rstrip("/")
    return f"{base}/?entry={entry_id}" if entry_id else f"{base}/"


def deliver(cfg: dict[str, Any], sec: dict[str, Any], title: str, body: str, link: str = "",
            only: str | None = None) -> dict[str, str]:
    """Send to each outlet that is set up (or just `only`). Returns outlet -> "sent" | "failed: why"."""
    ready = outlets(cfg, sec)
    text = "\n".join(x for x in (title, body, link) if x)
    out: dict[str, str] = {}
    if ready["telegram"] and only in (None, "telegram"):
        out["telegram"] = send_telegram(sec["telegram_token"], cfg["telegram"]["chat_id"], text)
    if ready["email"] and only in (None, "email"):
        out["email"] = send_email(cfg["email"], sec.get("smtp_password", ""), title, "\n\n".join(x for x in (body, link) if x))
    return out


def _hide(text: str, *secrets: str) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "•••")
    return text


def send_telegram(token: str, chat_id: str, text: str) -> str:
    try:
        with http.client(15) as c:
            r = c.post(f"https://api.telegram.org/bot{token}/sendMessage",
                       json={"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True})
        return "sent" if r.status_code == 200 else _hide(f"failed: {_telegram_error(r)}", token)[:300]
    except Exception as e:  # the token is in the address, so never let it into the message
        return _hide(f"failed: {e}", token)[:300]


def _telegram_error(r) -> str:
    try:
        return r.json().get("description") or f"HTTP {r.status_code}"
    except ValueError:
        return f"HTTP {r.status_code}"


def telegram_chats(token: str) -> list[dict[str, str]]:
    """Chats that recently messaged the bot or added it, so a person can pick one instead of finding an id."""
    try:
        with http.client(15) as c:
            r = c.get(f"https://api.telegram.org/bot{token}/getUpdates", params={"limit": 100})
    except Exception as e:
        raise ValueError(_hide(f"Couldn't reach Telegram: {e}", token)[:300]) from None
    if r.status_code != 200:
        raise ValueError(_hide(_telegram_error(r), token)[:300])
    seen: dict[str, dict[str, str]] = {}
    for u in r.json().get("result") or []:
        for key in ("message", "channel_post", "my_chat_member", "edited_message"):
            chat = (u.get(key) or {}).get("chat")
            if chat and "id" in chat:
                name = chat.get("title") or " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or chat.get("username") or str(chat["id"])
                seen[str(chat["id"])] = {"id": str(chat["id"]), "name": name, "type": chat.get("type", "")}
    return list(seen.values())


def send_email(em: dict[str, Any], password: str, subject: str, body: str, to: list[str] | None = None) -> str:
    """Sends through the organization's mail login (Alerts › Email). `to` overrides the alert recipients."""
    msg = EmailMessage()
    msg["Subject"] = subject[:200]
    msg["From"] = em.get("sender") or em.get("user")
    msg["To"] = ", ".join(to if to is not None else em["to"])
    msg.set_content(body or subject)
    port = int(em.get("port") or 587)
    security = em.get("security") or "starttls"
    try:
        if security == "ssl":
            smtp: smtplib.SMTP = smtplib.SMTP_SSL(em["host"], port, timeout=20, context=ssl.create_default_context())
        else:
            smtp = smtplib.SMTP(em["host"], port, timeout=20)
        with smtp as s:
            if security == "starttls":
                s.starttls(context=ssl.create_default_context())
            if em.get("user"):
                s.login(em["user"], password)
            s.send_message(msg)
        return "sent"
    except Exception as e:
        return _hide(f"failed: {e}", password)[:300]


# ---- The background pass ---------------------------------------------------------------------------------

class Alerter:
    def __init__(self, settings, session_factory, box) -> None:
        self.settings, self.sf, self.box = settings, session_factory, box
        self._stop = threading.Event()

    def watch_addons(self) -> None:
        """Writes one audit event the first time an add-on that has work waiting goes quiet, and again only after
        it has come back and gone quiet anew. The ordinary pass below turns that event into an alert."""
        with self.sf() as db:
            for org in db.scalars(select(Organization)):
                scope = Scope(db, org.id)
                quiet = addons.quiet_kinds(scope)
                for kind, minutes in quiet.items():
                    key = f"quiet:{org.id}:{kind}"
                    if db.get(ServerState, key) is None:
                        db.add(ServerState(key=key, value={"since": utcnow().isoformat()}))
                        scope.audit("addon.quiet", kind, minutes=minutes)
                for st in db.scalars(select(ServerState).where(ServerState.key.like(f"quiet:{org.id}:%"))):
                    if st.key.split(":", 2)[2] not in quiet:
                        db.delete(st)
            db.commit()

    def pass_once(self) -> list[int]:
        """Read new audit events since the cursor, make alerts, then send them. Returns the new alert ids."""
        try:
            self.watch_addons()
        except Exception:
            log.exception("couldn't check the add-ons")
        with self.sf() as db:
            cur = db.get(ServerState, CURSOR)
            if cur is None:  # first run: start from now, don't replay history
                db.add(ServerState(key=CURSOR, value={"id": db.scalar(select(func.max(AuditEvent.id))) or 0}))
                db.commit()
                return []
            last = int((cur.value or {}).get("id", 0))
            made: list[int] = []
            configs: dict[int, dict[str, Any]] = {}
            for ev in db.scalars(select(AuditEvent).where(AuditEvent.id > last).order_by(AuditEvent.id).limit(500)):
                last = ev.id
                try:
                    got = derive(db, ev)
                except Exception:
                    log.exception("couldn't word alert for audit event %s", ev.id)
                    continue
                if not got:
                    continue
                (kind, title, body), entry_id = got
                if ev.org_id not in configs:
                    configs[ev.org_id] = get_config(db, self.box, ev.org_id)[0]
                if not configs[ev.org_id]["kinds"].get(kind, True):
                    continue
                a = Scope(db, ev.org_id).add(Alert(audit_id=ev.id, kind=kind, title=title[:300], body=body[:1000],
                                                   entry_id=entry_id, delivery={"pending": True}))
                made.append(a.id)
            cur.value = {"id": last}
            db.commit()
        for aid in made:
            self.send(aid)
        return made

    def send(self, alert_id: int) -> dict[str, str]:
        with self.sf() as db:
            a = db.get(Alert, alert_id)
            if a is None or not (a.delivery or {}).get("pending"):
                return {}
            cfg, sec = get_config(db, self.box, a.org_id)
            org = db.get(Organization, a.org_id)
            many = (db.scalar(select(func.count(Organization.id))) or 0) > 1
            title = f"{org.name}: {a.title}" if many and org else a.title
            try:
                result = deliver(cfg, sec, title, a.body, _link(self.settings.public_url, a.entry_id))
            except Exception as e:  # an alert must never take anything else down
                log.exception("alert delivery failed")
                result = {"error": f"failed: {e}"[:300]}
            a.delivery = result or {"none": "no outlet set up"}
            db.commit()
            return a.delivery

    def resend_unsent(self) -> int:
        """After a restart: send alerts that were made but not sent, if still recent; the rest are marked skipped."""
        n = 0
        with self.sf() as db:
            recent = select(Alert).where(Alert.created_at > utcnow() - timedelta(days=2)).order_by(Alert.id)
            pending = [a for a in db.scalars(recent) if (a.delivery or {}).get("pending")]
            fresh = []
            for a in pending:
                if utcnow() - as_utc(a.created_at) > RESEND_WITHIN:
                    a.delivery = {"skipped": "the server was down when this was due"}
                else:
                    fresh.append(a.id)
            db.commit()
        for aid in fresh:
            self.send(aid)
            n += 1
        return n

    def run_forever(self) -> None:
        try:
            self.resend_unsent()
        except Exception:
            log.exception("couldn't resend unsent alerts")
        while not self._stop.wait(self.settings.alert_tick_s):
            try:
                self.pass_once()
            except Exception:
                log.exception("alerts pass failed")

    def stop(self) -> None:
        self._stop.set()
