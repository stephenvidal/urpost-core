"""Live comments for the control room (M5). Read-only, off until a person turns it on, and only while a service is on air.

YouTube live chat costs API quota against the channel's daily allowance (10,000 units for the church project): each read
is 5 units, and we read no faster than every 20 s, so a 90-minute service costs about 1,350 units. A daily cap
(DAILY_UNITS, default 3,000) stops it before it could crowd out the broadcast itself. Facebook comments cost no quota.
Prayer requests are marked by plain words (no AI) and a person can mark or unmark any comment."""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .broadcast import facebook, youtube
from .models import Broadcast, BroadcastDestination, Channel, LiveComment, ServerState, now as utcnow

log = logging.getLogger("urpost.comments")
TICK_S = 5
POLL_MIN_S = 20          # never read a chat faster than this, whatever YouTube allows
YT_UNITS = 5             # liveChat/messages list
DAILY_UNITS = 3000       # our own ceiling for chat reads per day, out of 10,000
PRAYER = re.compile(r"\b(pray|prays|prayed|praying|prayers|prayer|intercede|intercession|lift (?:him|her|them|us|me) up|"
                    r"keep (?:him|her|them|us|me|my \w+) in (?:your )?prayers?)\b", re.I)


def is_prayer(text: str) -> bool:
    return bool(PRAYER.search(text or ""))


def first_name(author: str) -> str:
    return (author or "").strip().split(" ")[0][:40] or "Someone"


# ---- Settings (a switch, and where prayer requests are sent) ------------------------------------------------
def _key(org_id: int) -> str:
    return f"comments:{org_id}"


def get_settings(db: Session, org_id: int) -> dict[str, Any]:
    row = db.get(ServerState, _key(org_id))
    v = (row.value if row else None) or {}
    return {"on": bool(v.get("on", False)), "prayer_chat_id": str(v.get("prayer_chat_id") or "")}


def save_settings(db: Session, org_id: int, *, on: bool | None = None, prayer_chat_id: str | None = None) -> dict[str, Any]:
    cur = get_settings(db, org_id)
    if on is not None:
        cur["on"] = on
    if prayer_chat_id is not None:
        cur["prayer_chat_id"] = prayer_chat_id.strip()
    row = db.get(ServerState, _key(org_id))
    if row is None:
        db.add(ServerState(key=_key(org_id), value=cur))
    else:
        row.value = cur
    return cur


# ---- Quota ledger -------------------------------------------------------------------------------------------
def _day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def units_used(db: Session, org_id: int) -> int:
    row = db.get(ServerState, f"ytchat_used:{org_id}")
    v = (row.value if row else None) or {}
    return int(v.get("units", 0)) if v.get("day") == _day() else 0


def add_units(db: Session, org_id: int, n: int) -> None:
    key, used = f"ytchat_used:{org_id}", units_used(db, org_id)
    row = db.get(ServerState, key)
    value = {"day": _day(), "units": used + n}
    if row is None:
        db.add(ServerState(key=key, value=value))
    else:
        row.value = value


class CommentReader:
    def __init__(self, settings, factory: sessionmaker[Session], box, daily_units: int = DAILY_UNITS) -> None:  # noqa: ANN001
        self.settings, self.factory, self.box, self.daily_units = settings, factory, box, daily_units
        self._stop = threading.Event()
        self._chat: dict[int, str | None] = {}            # destination id -> YouTube live chat id
        self._page: dict[int, str | None] = {}            # destination id -> next page token
        self._next: dict[int, float] = {}                 # destination id -> monotonic time of the next read
        self._tokens: dict[int, tuple[str, float]] = {}   # channel id -> (access token, expires)
        self.reads = 0

    def stop(self) -> None:
        self._stop.set()

    def run_forever(self) -> None:
        while not self._stop.wait(TICK_S):
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - reading comments must never touch a broadcast
                log.exception("comment tick failed")

    def tick(self) -> None:
        with self.factory() as db:
            live = db.scalars(select(Broadcast).where(Broadcast.status == "live")).all()
        for bc in live:
            with self.factory() as db:
                if not get_settings(db, bc.org_id)["on"]:
                    continue
                for d in db.scalars(select(BroadcastDestination).where(
                        BroadcastDestination.broadcast_id == bc.id, BroadcastDestination.external_id.isnot(None))):
                    ch = db.get(Channel, d.channel_id)
                    if ch is None or ch.provider not in {"youtube", "facebook"}:
                        continue
                    if time.monotonic() < self._next.get(d.id, 0):
                        continue
                    try:
                        self._read(db, bc, d, ch)
                        db.commit()
                    except Exception as e:  # noqa: BLE001 - one platform's trouble never stops the other
                        db.rollback()
                        self._next[d.id] = time.monotonic() + 60
                        log.warning("comments on %s: %s", ch.name, str(e)[:200])

    def _token(self, ch: Channel, secrets: dict[str, Any]) -> str:
        tok, exp = self._tokens.get(ch.id, ("", 0.0))
        if tok and time.monotonic() < exp:
            return tok
        tok = youtube.access_token(secrets) if ch.provider == "youtube" else facebook.page_token(ch.external_id or secrets.get("page_id", ""), secrets.get("token", ""))
        self._tokens[ch.id] = (tok, time.monotonic() + 45 * 60)
        return tok

    def _read(self, db: Session, bc: Broadcast, d: BroadcastDestination, ch: Channel) -> None:
        secrets = self.box.open(ch.sealed)
        token = self._token(ch, secrets)
        if ch.provider == "youtube":
            if units_used(db, bc.org_id) + YT_UNITS > self.daily_units:
                self._next[d.id] = time.monotonic() + 300
                return  # our own daily ceiling for chat reads
            if d.id not in self._chat:
                self._chat[d.id] = youtube.chat_id(token, d.external_id)
                add_units(db, bc.org_id, 1)
            if not self._chat[d.id]:
                self._next[d.id] = time.monotonic() + 60
                return
            page = youtube.chat_messages(token, self._chat[d.id], self._page.get(d.id))
            add_units(db, bc.org_id, YT_UNITS)
            self._page[d.id] = page["next"]
            self._next[d.id] = time.monotonic() + max(POLL_MIN_S, page["wait_s"])
            msgs = page["messages"]
        else:
            msgs = facebook.live_comments(d.external_id, token)
            self._next[d.id] = time.monotonic() + POLL_MIN_S
        self.reads += 1
        have = set(db.scalars(select(LiveComment.external_id).where(
            LiveComment.broadcast_id == bc.id, LiveComment.channel_id == ch.id)))
        for m in msgs:
            if not m.get("id") or m["id"] in have or not (m.get("text") or "").strip():
                continue
            try:
                at = datetime.fromisoformat(str(m["at"]).replace("Z", "+00:00").replace("+0000", "+00:00")) if m.get("at") else None
            except ValueError:
                at = None
            db.add(LiveComment(org_id=bc.org_id, broadcast_id=bc.id, channel_id=ch.id, platform=ch.provider, external_id=m["id"],
                               author=(m.get("author") or "")[:200], text=m["text"][:1500], posted_at=at,
                               prayer=is_prayer(m["text"])))
