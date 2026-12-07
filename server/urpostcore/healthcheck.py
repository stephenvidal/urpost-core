"""Checks for the container and the deploy timer. Run inside the image:

  python -m urpostcore.healthcheck serve                # exit 0 when the app answers (the container's HEALTHCHECK)
  python -m urpostcore.healthcheck quiet --minutes 120  # exit 0 when no broadcast is on air or about to start;
                                                        # otherwise prints why and exits 1 (the deploy timer waits)
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .db import make_engine
from .models import Broadcast, CalendarEntry, ContentItem, StreamboxFeed, as_utc

BUSY = ("priming", "primed", "starting", "live", "finalizing", "recovery_required")


def quiet_reason(db: Session, now: datetime, minutes: int) -> str | None:
    """Why it is not a good time to restart the app, or None when it is. A deploy interrupts nothing on air."""
    soon = now + timedelta(minutes=minutes)
    for bc in db.scalars(select(Broadcast).where(Broadcast.status.in_(BUSY))):
        return f"a broadcast is {bc.status.replace('_', ' ')} (#{bc.id})"
    for bc in db.scalars(select(Broadcast).where(Broadcast.status == "scheduled")):
        if as_utc(bc.publish_at) <= soon:
            return f"a broadcast starts at {as_utc(bc.publish_at).isoformat()} (#{bc.id})"
    entries = db.scalars(
        select(CalendarEntry).join(ContentItem, ContentItem.id == CalendarEntry.content_id)
        .where(ContentItem.kind == "broadcast", CalendarEntry.status.in_(("scheduled", "publishing")))
    )
    for e in entries:
        if as_utc(e.scheduled_at) <= soon:
            return f"a broadcast is scheduled for {as_utc(e.scheduled_at).isoformat()} (entry #{e.id})"
    # A feed coming in from the streambox: heavy work (NAS copies, transcripts, renders) and a deploy wait too, so
    # the box's push and its recording get the server's full attention (Dec 7, 2026).
    for f in db.scalars(select(StreamboxFeed).where(StreamboxFeed.status.in_(("receiving", "finishing")))):
        return f"a streambox feed is coming in (#{f.id})"
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="what", required=True)
    sub.add_parser("serve")
    q = sub.add_parser("quiet")
    q.add_argument("--minutes", type=int, default=120)
    args = ap.parse_args(argv)
    settings = Settings()
    if args.what == "serve":
        try:
            return 0 if httpx.get(f"http://127.0.0.1:{settings.port}/api/health", timeout=4).json().get("ok") else 1
        except (httpx.HTTPError, ValueError):
            return 1
    with Session(make_engine(settings)) as db:
        why = quiet_reason(db, datetime.now(timezone.utc), args.minutes)
    if why:
        print(why)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
