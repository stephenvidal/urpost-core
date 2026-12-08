"""Live comments for the control room (M5). Read-only, off until a person turns it on, and only while a service is on air.

YouTube live chat costs API quota against the channel's daily allowance (10,000 units for the church project): each read
is 5 units, and we read no faster than every 20 s, so a 90-minute service costs about 1,350 units. A daily cap
(DAILY_UNITS, default 3,000) stops it before it could crowd out the broadcast itself. Facebook comments cost no quota.
Prayer requests are marked by plain words (no AI) and a person can mark or unmark any comment.

Replies: a person may answer one comment from the control room. It goes to the place the comment came from (the
YouTube live chat as the channel, or a reply under the Facebook comment as the Page), once: the comment is claimed with
a conditional UPDATE, a refusal frees it to try again, and an unclear answer (no response, a timeout, a server error)
is "unknown" until a person has looked at the chat. A YouTube reply costs 50 units on the same daily ledger as reading,
so replies never take the reads (or the channel's broadcasts) past the cap."""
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
REPLY_UNITS = 50         # liveChat/messages insert
YT_REPLY_MAX = 200       # YouTube refuses longer chat messages
FB_REPLY_MAX = 8000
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
        self._state: dict[int, dict[str, Any]] = {}       # destination id -> how the last read went (shown in the room)
        self.reads = 0

    def state(self, destination_ids: list[int]) -> list[dict[str, Any]]:
        """How reading is going on these destinations, for the control room: a silent reader looked like a quiet chat."""
        return [{"destination_id": i, **self._state[i]} for i in destination_ids if i in self._state]

    def _note(self, d: BroadcastDestination, ch: Channel, ok: bool, detail: str) -> None:
        self._state[d.id] = {"channel": ch.name, "platform": ch.provider, "ok": ok, "detail": detail[:300],
                             "at": datetime.now(timezone.utc).isoformat()}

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
                        page = self._read(db, bc, d, ch)
                        db.commit()
                        if page is not None:  # move on only once what was read is stored
                            self._page[d.id] = page or None
                    except Exception as e:  # noqa: BLE001 - one platform's trouble never stops the other
                        db.rollback()
                        self._tokens.pop(ch.id, None)  # a refused token is fetched afresh next time
                        self._next[d.id] = time.monotonic() + 60
                        self._note(d, ch, False, f"Couldn't read the comments: {e}")
                        log.warning("comments on %s: %s", ch.name, str(e)[:200])

    def _token(self, ch: Channel, secrets: dict[str, Any]) -> str:
        tok, exp = self._tokens.get(ch.id, ("", 0.0))
        if tok and time.monotonic() < exp:
            return tok
        tok = youtube.access_token(secrets) if ch.provider == "youtube" else facebook.page_token(ch.external_id or secrets.get("page_id", ""), secrets.get("token", ""))
        self._tokens[ch.id] = (tok, time.monotonic() + 45 * 60)
        return tok

    def _read(self, db: Session, bc: Broadcast, d: BroadcastDestination, ch: Channel) -> str | None:
        """Reads one page and adds what is new. Returns YouTube's next page token ("" for none) once there is one to
        move on to, else None; the caller moves on only after the new comments are committed."""
        secrets = self.box.open(ch.sealed)
        token = self._token(ch, secrets)
        nxt: str | None = None
        if ch.provider == "youtube":
            if units_used(db, bc.org_id) + YT_UNITS > self.daily_units:
                self._next[d.id] = time.monotonic() + 300
                self._note(d, ch, False, "Paused: today's allowance for reading YouTube chat is used up.")
                return None  # our own daily ceiling for chat reads
            if not self._chat.get(d.id):
                # Asked again until YouTube gives one: a chat id missing early on (before the event is live) must
                # not silence the chat for the rest of the service (Dec 7 2026 staging run).
                self._chat[d.id] = youtube.chat_id(token, d.external_id)
                add_units(db, bc.org_id, 1)
            if not self._chat[d.id]:
                self._next[d.id] = time.monotonic() + POLL_MIN_S
                self._note(d, ch, False, "Waiting for YouTube to open the live chat.")
                return None
            page = youtube.chat_messages(token, self._chat[d.id], self._page.get(d.id))
            add_units(db, bc.org_id, YT_UNITS)
            nxt = page["next"] or ""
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
            have.add(m["id"])
        self._note(d, ch, True, "Reading.")
        return nxt


def reply_text(platform: str, author: str, text: str) -> str:
    """What is posted. YouTube chat has no threads, so the reply names the person (YouTube links an @handle);
    Facebook threads the reply under their comment and needs no name."""
    text = " ".join(text.split()) if platform == "youtube" else text.strip()
    if platform != "youtube":
        return text
    who = (author or "").strip()
    if who and not text.lower().startswith(("@" + who.lstrip("@")).lower()):
        text = f"@{who.lstrip('@')} {text}"
    return text


_NAME = {"youtube": "YouTube", "facebook": "Facebook"}


class ReplyError(Exception):
    def __init__(self, status: int, message: str) -> None:
        self.status = status
        super().__init__(message)


def _words(e: Exception, platform: str) -> str:
    msg = str(e)
    low = msg.lower()
    if platform == "facebook" and ("permission" in low or "(#200)" in low or "(#10)" in low):
        return ("Facebook didn't allow the Page to reply. Sign in to Facebook again in Settings › Channels so urPost may "
                "reply to comments (it asks for the \"manage engagement\" permission). " + msg)
    if platform == "youtube" and ("insufficient" in low or "forbidden" in low):
        return "YouTube didn't allow the reply. Sign in to YouTube again in Settings › Channels. " + msg
    return msg


def send_reply(db: Session, reader: "CommentReader", box, c: LiveComment, text: str, user_id: int | None,  # noqa: ANN001
               *, checked: bool = False) -> LiveComment:
    """Send one reply to where the comment came from. Raises ReplyError with words for a person."""
    from sqlalchemy import update

    from .platforms import ProviderError

    if c.platform not in {"youtube", "facebook"}:
        raise ReplyError(409, "Replies go to YouTube or Facebook only")
    body = reply_text(c.platform, c.author, text)
    if not text.strip():
        raise ReplyError(422, "Write a reply first")
    limit = YT_REPLY_MAX if c.platform == "youtube" else FB_REPLY_MAX
    if len(body) > limit:
        raise ReplyError(422, f"Too long for {'YouTube chat' if c.platform == 'youtube' else 'Facebook'}: {len(body)} of {limit} characters"
                         + (" (the @name counts)" if c.platform == "youtube" else ""))
    bc = db.get(Broadcast, c.broadcast_id)
    if bc is None or bc.status != "live":
        raise ReplyError(409, "The service isn't on air any more, so the chat is closed")
    d = db.scalar(select(BroadcastDestination).where(BroadcastDestination.broadcast_id == bc.id,
                                                     BroadcastDestination.channel_id == c.channel_id))
    ch = db.get(Channel, c.channel_id)
    if d is None or not d.external_id or ch is None or not ch.sealed or ch.status == "removed":
        raise ReplyError(409, "That channel isn't connected to this service any more")
    if c.platform == "youtube" and units_used(db, bc.org_id) + REPLY_UNITS + (0 if reader._chat.get(d.id) else 1) > reader.daily_units:
        raise ReplyError(409, f"Today's YouTube chat allowance is used up ({units_used(db, bc.org_id)} of {reader.daily_units} units). "
                         "Reply in YouTube Studio instead.")
    ok_from = ("", "failed", "unknown") if checked else ("", "failed")
    claimed = db.execute(update(LiveComment).where(LiveComment.id == c.id, LiveComment.reply_state.in_(ok_from))
                         .values(reply_state="sending", reply_text=body, reply_error="", replied_by=user_id)).rowcount == 1
    db.commit()
    if not claimed:
        db.refresh(c)
        raise ReplyError(409, "Already replied" if c.reply_state in ("sent", "sending") else
                         "The last reply may have gone out. Check the chat, then choose “It didn't post, send it”.")

    def finish(state: str, error: str = "", ext: str = "") -> None:
        db.execute(update(LiveComment).where(LiveComment.id == c.id).values(
            reply_state=state, reply_error=error[:500], reply_external_id=ext[:200], replied_at=utcnow() if state == "sent" else None))
        db.commit()
        db.refresh(c)

    try:
        token = reader._token(ch, box.open(ch.sealed))
        if c.platform == "youtube":
            if not reader._chat.get(d.id):
                reader._chat[d.id] = youtube.chat_id(token, d.external_id)
                add_units(db, bc.org_id, 1)
                db.commit()
            if not reader._chat[d.id]:
                finish("failed", "YouTube says this broadcast has no live chat (it may be turned off)")
                raise ReplyError(409, c.reply_error)
    except ReplyError:
        raise
    except Exception as e:  # noqa: BLE001 - nothing was posted yet: a clear failure, free to try again
        finish("failed", _words(e, c.platform))
        raise ReplyError(502, c.reply_error) from e
    try:
        if c.platform == "youtube":
            add_units(db, bc.org_id, REPLY_UNITS)  # YouTube counts it even when it refuses
            db.commit()
            ext = youtube.send_chat(token, reader._chat[d.id], body)
        else:
            ext = facebook.reply_comment(c.external_id, token, body)
    except ProviderError as e:
        if e.retryable:  # a server error: it may have posted
            finish("unknown", f"{_NAME[c.platform]} didn't say whether it posted ({e}). Check the chat before sending again.")
            raise ReplyError(502, c.reply_error) from e
        finish("failed", _words(e, c.platform))
        raise ReplyError(502, c.reply_error) from e
    except Exception as e:  # noqa: BLE001 - no answer at all
        finish("unknown", f"No answer from {_NAME[c.platform]} ({str(e)[:120] or type(e).__name__}). Check the chat before sending again.")
        raise ReplyError(502, c.reply_error) from e
    finish("sent", ext=ext)
    return c
