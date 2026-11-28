"""Puts the YouTube link into a post once the video exists.

A post written from a recording can't have its video link yet: the video is scheduled afterwards, and the post is
approved a day or so after that. The AI drafts add-on leaves two placeholders in the text (`{{video}}` and `{{t:SECONDS}}`,
kept in `data.ai.article.template`). Every minute this finds the YouTube video made from the post's recording (the live
event, or an uploaded video) and writes the next revision with the link filled in.

It only ever adds a draft revision, which needs approval like any other. It leaves a post alone when a person has edited
it (their text is theirs) or has already approved it (an approved revision never changes).
"""

from __future__ import annotations

import copy
import logging
import re
import threading
from datetime import timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from . import addons
from .models import Approval, Broadcast, BroadcastDestination, CalendarEntry, Channel, ContentItem, Delivery, Organization, Revision, as_utc
from .scope import Scope

log = logging.getLogger("urpost.videolink")

TICK_S = 60
VIDEO = "{{video}}"
DATE = "{{date}}"
SHOWN = ("public", "unlisted")  # a private video shows nothing to a visitor, so it isn't linked
_T = re.compile(r"\{\{t:(\d+)\}\}")


def render(template: str, url: str, date: str = "") -> str:
    """The text with the video address, the service date and the chapter links filled in (the add-on writes the link-free form)."""
    sep = "&" if "?" in url else "?"
    template = template.replace(f" · {DATE}", f" · {date}" if date else "").replace(DATE, date)

    def stamp(m: re.Match) -> str:
        s = int(m.group(1))
        label = f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"
        return f"[{label}]({url}{sep}t={s}s)"

    return _T.sub(stamp, template.replace(VIDEO, url))


def youtube_video(scope: Scope, media_id: int) -> dict | None:
    """The newest public or unlisted YouTube video made from this recording: a live event first, else an upload."""
    for b in scope.all(Broadcast, Broadcast.media_id == media_id, Broadcast.status != "canceled", order_by=Broadcast.id.desc()):
        if b.privacy not in SHOWN:
            continue
        for d in scope.all(BroadcastDestination, BroadcastDestination.broadcast_id == b.id, BroadcastDestination.status != "failed"):
            ch = scope.get(Channel, d.channel_id)
            if ch and ch.provider == "youtube" and d.watch_url and d.external_id:
                return {"url": d.watch_url, "id": d.external_id, "source": "live", "privacy": b.privacy, "at": b.publish_at}
    for d in scope.all(Delivery, Delivery.status == "sent", order_by=Delivery.id.desc()):
        ch, entry, rev = scope.get(Channel, d.channel_id), scope.get(CalendarEntry, d.entry_id), scope.get(Revision, d.revision_id)
        item = scope.get(ContentItem, entry.content_id) if entry else None
        if ch and ch.provider == "youtube" and d.url and entry and entry.privacy in SHOWN and item \
                and (rev.media_id if rev and rev.media_id else item.media_id) == media_id:
            return {"url": d.url, "id": d.external_id, "source": "upload", "privacy": entry.privacy, "at": d.sent_at or entry.scheduled_at}
    return None


def _date(scope: Scope, when) -> str:  # noqa: ANN001
    org = scope.db.get(Organization, scope.org_id)
    try:
        zone = ZoneInfo(org.timezone) if org else timezone.utc
    except Exception:  # noqa: BLE001 - an unknown zone name falls back to UTC
        zone = timezone.utc
    d = as_utc(when).astimezone(zone)
    return f"{d:%B} {d.day}, {d.year}"


def link_org(scope: Scope) -> int:
    """Adds the linked revision to every waiting post that can have one. Returns how many."""
    done = 0
    for item in scope.all(ContentItem, ContentItem.archived_at.is_(None)):
        revs = scope.all(Revision, Revision.content_id == item.id, order_by=Revision.rev)
        last = revs[-1] if revs else None
        ai = ((last.data or {}).get("ai") or {}) if last else {}
        art = ai.get("article") or {}
        if not last or ai.get("part") != "article" or not art.get("template") or VIDEO not in art["template"]:
            continue
        if last.author_kind != "addon" or scope.one(Approval, Approval.revision_id == last.id):
            continue  # a person's edit or an approved revision is left exactly as it is
        found = youtube_video(scope, int(ai.get("recording_id") or 0))
        if not found:
            continue
        data = copy.deepcopy(last.data)
        a = data["ai"]
        date = _date(scope, found["at"]) if DATE in art["template"] and found.get("at") else ""
        a["article"]["video"] = {"url": found["url"], "source": found["source"], "privacy": found["privacy"]}
        a["article"]["template"] = art["template"].replace(VIDEO, found["url"]).replace(DATE, date)  # filled: nothing left to wait for
        if date:
            a["article"]["service_date"] = date

        def settle(c: dict) -> dict:
            if c["text"].startswith("The YouTube video"):
                return {**c, "status": "pass", "detail": "Linked automatically to the YouTube video."}
            if c["text"].startswith("Title") and c["status"] == "wait" and date:
                speaker = re.search(r"Speaker .*$", c["detail"])
                return {**c, "status": "pass", "detail": f"Service date {date} (from when the video was scheduled)." + (f" {speaker.group(0)}" if speaker else "")}
            return c

        a["checklist"] = [settle(c) for c in a.get("checklist", [])]
        a["flags"] = [f for f in a.get("flags", []) if not f.startswith("Details: the service date")]
        scope.add(Revision(content_id=item.id, rev=last.rev + 1, body=render(art["template"], found["url"], date), title=last.title, data=data,
                           media_id=last.media_id, thumbnail_id=last.thumbnail_id,
                           upcoming_thumbnail_mode=last.upcoming_thumbnail_mode, thumbnail_default_version=last.thumbnail_default_version,
                           replay_thumbnail_id=last.replay_thumbnail_id, replay_thumbnail_intent=last.replay_thumbnail_intent,
                           author_kind="system", author_id=None))
        addons.emit(scope, "revision.created", content_id=item.id, rev=last.rev + 1, by="system")
        scope.audit("post.video_linked", str(item.id), rev=last.rev + 1, source=found["source"])
        done += 1
    return done


class VideoLinker:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self.factory = factory
        self._stop = threading.Event()

    def tick(self) -> None:
        with self.factory() as db:
            org_ids = sorted(set(db.scalars(select(ContentItem.org_id))))
        for org_id in org_ids:
            with self.factory() as db:
                try:
                    link_org(Scope(db, org_id))
                    db.commit()
                except Exception:  # noqa: BLE001 - one organization's trouble never stops the others
                    db.rollback()
                    log.exception("video linking failed for org %s", org_id)

    def run_forever(self) -> None:
        while not self._stop.wait(TICK_S):
            self.tick()

    def stop(self) -> None:
        self._stop.set()
