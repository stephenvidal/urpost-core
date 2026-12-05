"""Limits and status: how close the church is to each free or self-set limit, and when each part last showed life.

Meters (each `{key, label, used, limit, unit, pct, level, note}`):
  r2        the R2 bucket's size against Cloudflare's free 10 GB (URPOST_R2_FREE_GB). The bucket is listed at most once
            an hour (ListObjectsV2 is a paid-for "class A" call past a million a month) and the answer is kept in
            ServerState `r2_usage:<org>`; the page never lists it while someone waits.
  disk      the server's own disk (the data folder) used, out of its size.
  youtube   YouTube live-chat units read today against our own ceiling (comments.DAILY_UNITS, 3,000 of 10,000).
  ai        Ask urPost's estimated spend this month against its cap.
  pictures  AI pictures made this month against their cap.

Levels: "ok" under 80%, "near" from 80% (amber), "over" from 95% (an alert, once). Red is kept for parts that are broken,
never for a meter: a full meter is a warning, not a fault.

Parts (each `{key, label, state, last_at, detail}`, state ok | quiet | off | broken): the website player, the outside
heartbeat Worker, the streambox receiver, each add-on (bundled ones run on this server, the rest on another computer
such as the church PC), alerts, the last backup and its off-site copy, and each channel login.

Nothing here changes anything; it only reads, except the hourly R2 size and the "last seen" marks below.
"""

from __future__ import annotations

import logging
import shutil
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import addons, alerts as alerts_mod, askai, backup, comments, heartbeat, images, logins, offsite, r2, storagekeep
from .models import AddonToken, Alert, Channel, Organization, ServerState, as_utc
from .scope import Scope

log = logging.getLogger("urpost.limits")

NEAR, OVER = 80, 95
R2_EVERY = timedelta(hours=1)
TICK_S = 600
SEEN_EVERY_S = 60
HEARTBEAT_QUIET = timedelta(minutes=10)   # the Worker asks every minute
STREAMBOX_QUIET = timedelta(minutes=2)    # the receiver is asked every 5 s
BACKUP_LATE_H, BACKUP_BROKEN_H = 26, 50   # nightly, so a day and a bit is late and two days is broken
ADDON_QUIET = timedelta(minutes=10)

GB = 1024 ** 3


def level(pct: float | None) -> str:
    if pct is None:
        return "ok"
    return "over" if pct >= OVER else "near" if pct >= NEAR else "ok"


def _meter(key: str, label: str, used: float, limit: float, unit: str, note: str = "", period: str = "", **extra) -> dict:
    pct = round(used / limit * 100, 1) if limit > 0 else None
    return {"key": key, "label": label, "used": used, "limit": limit, "unit": unit, "pct": pct, "level": level(pct),
            "note": note, "period": period, **extra}


# ---- "Last seen" marks for things that only call in -----------------------------------------------------------

_seen_cache: dict[str, float] = {}
_seen_lock = threading.Lock()


def note_seen(db: Session, key: str, at: datetime | None = None) -> None:
    """Remembers that `key` (e.g. "heartbeat", "player:<org>") was just asked for, writing at most once a minute so a
    busy public page costs almost nothing. Commits nothing itself: the caller's session does."""
    at = at or datetime.now(timezone.utc)
    stamp = at.timestamp()
    with _seen_lock:
        if stamp - _seen_cache.get(key, 0) < SEEN_EVERY_S:
            return
        _seen_cache[key] = stamp
    row = db.get(ServerState, f"seen:{key}")
    if row is None:
        db.add(ServerState(key=f"seen:{key}", value={"at": at.isoformat()}))
    else:
        row.value = {"at": at.isoformat()}


def seen_at(db: Session, key: str) -> datetime | None:
    row = db.get(ServerState, f"seen:{key}")
    try:
        return as_utc(datetime.fromisoformat((row.value or {})["at"])) if row else None
    except (KeyError, ValueError):
        return None


# ---- R2 size, at most hourly ----------------------------------------------------------------------------------

def r2_usage(db: Session, org_id: int) -> dict:
    row = db.get(ServerState, f"r2_usage:{org_id}")
    return dict(row.value or {}) if row else {}


def refresh_r2(settings, db: Session, box, org_id: int, transport=None, force: bool = False,  # noqa: ANN001
               at: datetime | None = None) -> dict:
    """Lists the bucket if the last listing is over an hour old (or `force`). Keeps the last good size on a failure."""
    at = at or datetime.now(timezone.utc)
    cur = r2_usage(db, org_id)
    last = cur.get("checked_at")
    if not force and last and at - as_utc(datetime.fromisoformat(last)) < R2_EVERY:
        return cur
    client = r2.client(settings, db, box, org_id, transport=transport)
    if client is None:
        value: dict = {}
    else:
        try:
            got = client.usage()
            value = {**got, "at": at.isoformat(), "checked_at": at.isoformat(), "error": None}
        except r2.R2Error as e:
            value = {**cur, "checked_at": at.isoformat(), "error": str(e)[:300]}
    _put_usage(db, org_id, value)
    return value


def _put_usage(db: Session, org_id: int, value: dict) -> None:
    row = db.get(ServerState, f"r2_usage:{org_id}")
    if row is None:
        db.add(ServerState(key=f"r2_usage:{org_id}", value=value))
    else:
        row.value = value


def store_r2_usage(db: Session, org_id: int, usage: dict, at: datetime) -> None:
    """A listing made elsewhere (the R2 tidy) counts as the hourly measurement too."""
    _put_usage(db, org_id, {**usage, "at": at.isoformat(), "checked_at": at.isoformat(), "error": None})


# ---- The report -----------------------------------------------------------------------------------------------

def meters(settings, db: Session, box, org_id: int) -> list[dict]:  # noqa: ANN001
    out: list[dict] = []
    r2_set = r2.client(settings, db, box, org_id) is not None
    use = r2_usage(db, org_id)
    free = settings.r2_free_gb * GB
    if not r2_set:
        out.append(_meter("r2", "R2 storage", 0, free, "bytes", "R2 isn't set up. Add its login in Settings › Streambox.", set=False))
    elif "bytes" not in use:
        out.append(_meter("r2", "R2 storage", 0, free, "bytes", use.get("error") or "Measuring. The bucket is listed once an hour.",
                          set=True, measured=False, error=use.get("error")))
    else:
        note = f"{use.get('objects', 0):,} files in the bucket" + (" (listing stopped early, so this is at least)" if use.get("partial") else "")
        out.append(_meter("r2", "R2 storage", use["bytes"], free, "bytes", note, set=True, measured=True,
                          at=use.get("at"), error=use.get("error")))
    try:
        du = shutil.disk_usage(settings.data_dir)
        out.append(_meter("disk", "Server disk", du.used, du.total, "bytes", f"{du.free / GB:.1f} GB free"))
    except OSError as e:
        out.append(_meter("disk", "Server disk", 0, 0, "bytes", f"Couldn't read the disk: {e}"))
    out.append(_meter("youtube", "YouTube units today", comments.units_used(db, org_id), comments.DAILY_UNITS, "units",
                      "Live chat reads, counted per UTC day. Our own ceiling, kept well under YouTube's 10,000 a day.", period="day"))
    ai = askai.load(settings, db, box, org_id)
    out.append(_meter("ai", "Ask urPost this month", round(askai.spent(db, org_id), 4), float(ai["monthly_cap"]), "usd",
                      f"{askai.calls(db, org_id)} requests. An estimate from the service's token counts, not a bill."
                      if ai["api_key"] else "No AI key is set, so nothing is spent.", period="month", set=bool(ai["api_key"])))
    pic = images.load(settings, db, box, org_id)
    out.append(_meter("pictures", "AI pictures this month", images.used(db, org_id), int(pic["monthly_cap"]), "pictures",
                      "" if pic["api_key"] else "No picture service key is set.", period="month", set=bool(pic["api_key"])))
    return out


def _ago(at: datetime | None, now: datetime) -> float | None:
    return (now - as_utc(at)).total_seconds() if at else None


def parts(settings, db: Session, box, org_id: int, streambox=None, now: datetime | None = None) -> list[dict]:  # noqa: ANN001
    now = now or datetime.now(timezone.utc)
    scope = Scope(db, org_id)
    org = db.get(Organization, org_id)
    out: list[dict] = []

    def add(key: str, label: str, state: str, last_at: datetime | str | None, detail: str, group: str = "") -> None:
        at = last_at.isoformat() if isinstance(last_at, datetime) else last_at
        out.append({"key": key, "label": label, "state": state, "last_at": at, "detail": detail, "group": group})

    # Website player: switched on, and when a page last asked what is on air.
    if org and org.player_slug:
        seen = seen_at(db, f"player:{org_id}")
        add("player", "Website player", "ok" if seen else "quiet", seen,
            "A page asked what is on air." if seen else "Switched on. No page has asked yet; it asks every 20 s while open.")
    else:
        add("player", "Website player", "off", None, "Switched off. Channels › Website player turns it on.")

    # Outside heartbeat (the Cloudflare Worker), which asks every minute.
    hb_set = heartbeat.has_token(db, org_id) or bool(settings.heartbeat_token)
    hb = seen_at(db, "heartbeat")
    if not hb_set:
        add("heartbeat", "Outside check (Worker)", "off", hb, "No token. Settings › Alerts › Outside check makes one.")
    elif hb is None:
        add("heartbeat", "Outside check (Worker)", "quiet", None, "A token is set, but the Worker hasn't asked yet.")
    else:
        late = now - hb > HEARTBEAT_QUIET
        add("heartbeat", "Outside check (Worker)", "broken" if late else "ok", hb,
            "The Worker stopped asking. Check it in Cloudflare." if late else "Asks every minute.")

    # Streambox receiver (MediaMTX), asked every 5 s by the watcher.
    if streambox is None or not streambox.enabled:
        add("streambox", "Streambox receiver", "off", None, "Not set up on this server (URPOST_STREAMBOX_DIR).")
    else:
        ok_at, err = getattr(streambox, "last_ok_at", None), getattr(streambox, "last_error", None)
        if ok_at and now - ok_at <= STREAMBOX_QUIET:
            add("streambox", "Streambox receiver", "ok", ok_at, "The receiver answers.")
        elif ok_at is None and not err:
            add("streambox", "Streambox receiver", "quiet", None, "Starting up.")
        else:
            add("streambox", "Streambox receiver", "broken", ok_at, f"The receiver isn't answering{': ' + err if err else ''}.")

    # Add-ons: each live key. Bundled ones run beside the app; the rest run on another computer (the church PC).
    quiet = addons.quiet_kinds(scope)
    tokens = scope.all(AddonToken, AddonToken.revoked_at.is_(None), order_by=AddonToken.id)
    if not tokens:
        add("addons", "Add-ons", "off", None, "None turned on. Settings › Add-ons.", group="Add-ons")
    for t in tokens:
        where = "On this server" if t.bundle else "On another computer"
        waiting = [k for k in (t.kinds or []) if k in quiet]
        recent = t.last_used_at and now - as_utc(t.last_used_at) <= ADDON_QUIET
        if waiting and not recent:
            state, detail = "broken", f"{where}. Work for {', '.join(alerts_mod.KIND_WORDS.get(k, k) for k in waiting)} is waiting and it hasn't asked for any."
        elif recent:
            state, detail = "ok", f"{where}. Asking for work."
        elif t.last_used_at:
            state, detail = "quiet", f"{where}. Not heard from lately; nothing is waiting for it."
        else:
            state, detail = "quiet", f"{where}. Never started."
        add(f"addon:{t.id}", t.name, state, t.last_used_at, detail, group="Add-ons")

    # Alerts: where they go, and whether the last one got there.
    cfg, sec = alerts_mod.get_config(db, box, org_id)
    where = [k for k, v in alerts_mod.outlets(cfg, sec).items() if v]
    last = db.scalars(select(Alert).where(Alert.org_id == org_id).order_by(Alert.id.desc()).limit(1)).first()
    delivery = (last.delivery or {}) if last else {}
    failed = [f"{k}: {v}" for k, v in delivery.items() if isinstance(v, str) and v.startswith("failed")] + \
             ([str(delivery["error"])] if delivery.get("error") else [])
    if not where:
        add("alerts", "Alerts", "off", last.created_at if last else None, "No Telegram or email is set up, so alerts stay in the app.")
    elif failed:
        add("alerts", "Alerts", "broken", last.created_at, "The last alert didn't get through: " + "; ".join(failed)[:200])
    else:
        add("alerts", "Alerts", "ok", last.created_at if last else None, "Sent to " + " and ".join({"telegram": "Telegram", "email": "email"}.get(w, w) for w in where) + ".")

    # Backups: the newest nightly copy and its encrypted off-site copy.
    age = backup.newest_age_s(settings)
    newest = backup.list_backups(settings)
    made = datetime.fromtimestamp(newest[-1].stat().st_mtime, timezone.utc) if newest else None
    if age is None:
        add("backup", "Nightly backup", "broken", None, "No backup has been made yet.", group="Backups")
    else:
        h = age / 3600
        add("backup", "Nightly backup", "broken" if h > BACKUP_BROKEN_H else "quiet" if h > BACKUP_LATE_H else "ok", made,
            f"{len(newest)} kept on this server." + (" The newest is over a day old." if h > BACKUP_LATE_H else ""), group="Backups")
    off = offsite.status(db, box, org_id)
    if not off["enabled"]:
        add("offsite", "Off-site copy (R2)", "off", None, "Not turned on. Settings › Backups.", group="Backups")
    elif off.get("last_error"):
        add("offsite", "Off-site copy (R2)", "broken", off.get("last_ok_at"), f"The last copy failed: {off['last_error']}", group="Backups")
    elif off.get("last_ok_at"):
        add("offsite", "Off-site copy (R2)", "ok", off["last_ok_at"], "Copied after the last backup.", group="Backups")
    else:
        add("offsite", "Off-site copy (R2)", "quiet", None, "Turned on; the first copy goes after the next backup.", group="Backups")

    # Channel logins.
    for ch in scope.all(Channel, Channel.status != "removed", order_by=Channel.id):
        if ch.status == "error":
            state, detail = "broken", (ch.last_error or "The login stopped working.")[:200]
        elif ch.status == "connected" and logins.days_left(ch) is not None and logins.days_left(ch) <= logins.WARN_DAYS[0]:
            n = logins.days_left(ch)
            state, detail = "quiet", f"Login expires {'today' if n == 0 else 'tomorrow' if n == 1 else f'in {n} days'}. Reconnect it in Channels."
        elif ch.status == "connected":
            state, detail = "ok", "Login checked."
        else:
            state, detail = "quiet", "Not checked yet. Nothing is sent to it until it is."
        add(f"channel:{ch.id}", ch.name, state, ch.last_checked_at, detail, group="Channel logins")
    return out


def report(settings, db: Session, box, org_id: int, streambox=None) -> dict:  # noqa: ANN001
    m = meters(settings, db, box, org_id)
    p = parts(settings, db, box, org_id, streambox)
    return {"meters": m, "parts": p, "near": [x["key"] for x in m if x["level"] != "ok"],
            "broken": [x["key"] for x in p if x["state"] == "broken"], "thresholds": {"near": NEAR, "over": OVER}}


# ---- Alerts at 95% ----------------------------------------------------------------------------------------------

def _period(m: dict, at: datetime) -> str:
    return at.strftime("%Y-%m-%d") if m["period"] == "day" else at.strftime("%Y-%m") if m["period"] == "month" else "while-high"


def check_alerts(settings, db: Session, box, org_id: int, at: datetime | None = None) -> list[str]:  # noqa: ANN001
    """Writes one `limits.over` audit event per meter the first time it reaches 95% in its period (a day for YouTube,
    a month for the AI caps, and for storage until it drops back under 80%). The alerts pass words and sends it."""
    at = at or datetime.now(timezone.utc)
    scope = Scope(db, org_id)
    raised = []
    for m in meters(settings, db, box, org_id):
        key = f"limit_alert:{org_id}:{m['key']}"
        row = db.get(ServerState, key)
        if m["pct"] is not None and m["pct"] >= OVER:
            period = _period(m, at)
            if row is None or (row.value or {}).get("period") != period:
                value = {"period": period, "at": at.isoformat()}
                if row is None:
                    db.add(ServerState(key=key, value=value))
                else:
                    row.value = value
                scope.audit("limits.over", m["key"], label=m["label"], pct=m["pct"], used=m["used"], limit=m["limit"], unit=m["unit"])
                raised.append(m["key"])
        elif row is not None and (m["pct"] is None or m["pct"] < NEAR) and (row.value or {}).get("period") == "while-high":
            db.delete(row)  # storage came back down: the next climb alerts again
    return raised


def _amount(v: float, unit: str) -> str:
    if unit == "bytes":
        return f"{v / GB:.1f} GB"
    if unit == "usd":
        return f"US${v:,.2f}"
    return f"{int(v):,} {unit}"


def describe(d: dict[str, Any]) -> tuple[str, str, str]:
    label, pct = d.get("label") or "A limit", d.get("pct")
    used, limit, unit = d.get("used") or 0, d.get("limit") or 0, d.get("unit") or ""
    body = f"{_amount(used, unit)} of {_amount(limit, unit)} ({pct:.0f}%)." if isinstance(pct, (int, float)) else ""
    return "problem", f"Nearly at the limit: {label}", (body + " Open Settings › Limits and status to see what is using it.").strip()


class LimitsWatcher:
    """Every 10 minutes: list each R2 bucket if its size is over an hour old, then raise any 95% alerts."""

    def __init__(self, settings, factory, box, transport_for=None) -> None:  # noqa: ANN001
        self.settings, self.factory, self.box = settings, factory, box
        self.transport_for = transport_for or (lambda: None)
        self._stop = threading.Event()

    def tick(self) -> None:
        with self.factory() as db:
            for org_id in db.scalars(select(Organization.id)).all():
                try:
                    use = refresh_r2(self.settings, db, self.box, org_id, transport=self.transport_for())
                    budget = storagekeep.load(db, self.settings, org_id)["r2_budget_gb"] * GB
                    if use.get("bytes", 0) > budget and not use.get("error"):
                        storagekeep.tidy(self.settings, db, self.box, org_id, transport=self.transport_for())
                    check_alerts(self.settings, db, self.box, org_id)
                    db.commit()
                except Exception:  # one organization's problem must not stop the others
                    db.rollback()
                    log.exception("limits check failed for organization %s", org_id)

    def run_forever(self) -> None:
        wait = 30  # the first pass soon after a start, then every 10 minutes
        while not self._stop.wait(wait):
            wait = TICK_S
            try:
                self.tick()
            except Exception:
                log.exception("limits pass failed")

    def stop(self) -> None:
        self._stop.set()
