"""Checks for the container and the deploy timer. Run inside the image:

  python -m urpostcore.healthcheck serve                # exit 0 when the app answers (the container's HEALTHCHECK)
  python -m urpostcore.healthcheck quiet --minutes 120  # exit 0 when no broadcast is on air or about to start;
                                                        # otherwise prints why and exits 1 (the deploy timer waits)
  python -m urpostcore.healthcheck smoke                # exit 0 when the database has every table and column the
                                                        # code expects and each can be read (the deploy smoke check)
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from .config import Settings
from .db import make_engine
from .models import Broadcast, CalendarEntry, ContentItem, StreamboxFeed, as_utc

# On air, being set up right now, or waiting for a person: busy whatever the clock says.
BUSY = ("priming", "starting", "live", "finalizing", "recovery_required")
# Not started yet: busy only once its start time is inside the window. A broadcast is "primed" (its platform events set up)
# a whole day ahead (Settings.prime_lead_s), so counting "primed" as busy held every transcript, clip, NAS copy and deploy
# for the 24 hours before each service (found Dec 11, 2026: a transcript sat queued the day before a Saturday service).
WAITING = ("scheduled", "primed")


def quiet_reason(db: Session, now: datetime, minutes: int) -> str | None:
    """Why it is not a good time to restart the app, or None when it is. A deploy interrupts nothing on air."""
    found = busy(db, now, minutes)
    return found[0] if found else None


def busy(db: Session, now: datetime, minutes: int) -> tuple[str, str, datetime | None] | None:
    """What makes the server busy: (why, in technical words; what: "on_air" | "starts" | "feed"; when it starts), or None."""
    soon = now + timedelta(minutes=minutes)
    for bc in db.scalars(select(Broadcast).where(Broadcast.status.in_(BUSY))):
        return f"a broadcast is {bc.status.replace('_', ' ')} (#{bc.id})", "on_air", None
    for bc in db.scalars(select(Broadcast).where(Broadcast.status.in_(WAITING))):
        if as_utc(bc.publish_at) <= soon:
            ready = "is primed and " if bc.status == "primed" else ""
            return f"a broadcast {ready}starts at {as_utc(bc.publish_at).isoformat()} (#{bc.id})", "starts", as_utc(bc.publish_at)
    entries = db.scalars(
        select(CalendarEntry).join(ContentItem, ContentItem.id == CalendarEntry.content_id)
        .where(ContentItem.kind == "broadcast", CalendarEntry.status.in_(("scheduled", "publishing")))
    )
    for e in entries:
        if as_utc(e.scheduled_at) <= soon:
            return f"a broadcast is scheduled for {as_utc(e.scheduled_at).isoformat()} (entry #{e.id})", "starts", as_utc(e.scheduled_at)
    # A feed coming in from the streambox: heavy work (NAS copies, transcripts, renders) and a deploy wait too, so
    # the box's push and its recording get the server's full attention (Dec 7, 2026).
    for f in db.scalars(select(StreamboxFeed).where(StreamboxFeed.status.in_(("receiving", "finishing")))):
        return f"a streambox feed is coming in (#{f.id})", "feed", None
    return None


def schema_problems(engine) -> list[str]:  # noqa: ANN001
    """Tables or columns the code expects that the database lacks, or tables that can't be read. Empty means fine."""
    from .models import Base

    problems: list[str] = []
    have = inspect(engine)
    tables = set(have.get_table_names())
    with engine.connect() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in tables:
                problems.append(f"table {table.name} is missing")
                continue
            cols = {c["name"] for c in have.get_columns(table.name)}
            problems += [f"{table.name}.{c.name} is missing" for c in table.columns if c.name not in cols]
            try:
                conn.execute(text(f'SELECT 1 FROM "{table.name}" LIMIT 1')).all()
            except Exception as e:  # noqa: BLE001
                problems.append(f"{table.name} can't be read: {type(e).__name__}")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="what", required=True)
    sub.add_parser("serve")
    q = sub.add_parser("quiet")
    q.add_argument("--minutes", type=int, default=120)
    sub.add_parser("smoke")
    args = ap.parse_args(argv)
    settings = Settings()
    if args.what == "serve":
        try:
            return 0 if httpx.get(f"http://127.0.0.1:{settings.port}/api/health", timeout=4).json().get("ok") else 1
        except (httpx.HTTPError, ValueError):
            return 1
    if args.what == "smoke":
        problems = schema_problems(make_engine(settings))
        for p in problems:
            print(p)
        return 1 if problems else 0
    with Session(make_engine(settings)) as db:
        why = quiet_reason(db, datetime.now(timezone.utc), args.minutes)
    if why:
        print(why)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
