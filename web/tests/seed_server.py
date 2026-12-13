"""A real urPost core server with a believable church in it, for browser tests and screenshots of every page.

    cd server && uv run python ../web/tests/seed_server.py PORT DATA_DIR

Serves the built web app (web/dist) and the real API on 127.0.0.1:PORT, signs in as owner@example.org (password
"correct horse battery"), prints "ready" once seeded. Nothing reaches a real platform: channels are the Test provider,
the publisher and broadcaster never start anything, and no add-on, AI or mail service is set up."""
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import uvicorn
from fastapi.testclient import TestClient

from urpostcore import storagekeep
from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_engine

PASSWORD = "correct horse battery"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 18291
DATA = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/tmp/urpost-seed")
FFMPEG = shutil.which("ffmpeg")

storagekeep.disk = lambda settings: {"used": 30, "total": 100, "free": 70, "pct": 30.0}  # same calm disk as the tests


def video(path: Path, seconds: int, colour: str) -> Path:
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s=640x360:d={seconds}:r=25",
                    "-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}", "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def ok(r, code=(200, 201)):
    assert r.status_code in ((code,) if isinstance(code, int) else code), f"{r.request.method} {r.request.url}: {r.status_code} {r.text[:300]}"
    return r.json() if r.content else None


def seed(c: TestClient) -> None:
    ok(c.post("/api/setup", json={"org_name": "Grace Chapel", "slug": "grace", "email": "owner@example.org", "password": PASSWORD}))
    ok(c.post("/api/auth/login", json={"email": "owner@example.org", "password": PASSWORD}))
    c.patch("/api/auth/me", json={"name": "Stephen Vidal"})
    c.put("/api/church", json={"name": "Grace Chapel", "timezone": "America/New_York", "service_name": "Saturday Service", "service_day": 5,
                               "service_time": "11:00", "study_name": "Bible Study", "study_day": 1, "study_time": "19:30",
                               "speaker": "Bishop Curtis", "default_privacy": "public"})
    yt = ok(c.post("/api/channels", json={"provider": "test", "name": "Church YouTube (test)"}))["id"]
    fb = ok(c.post("/api/channels", json={"provider": "test", "name": "Church Facebook Page (test)"}))["id"]
    for ch in (yt, fb):
        c.post(f"/api/channels/{ch}/check")
    ok(c.post("/api/people", json={"email": "producer@example.org", "password": PASSWORD, "role": "producer", "name": "Media volunteer"}))
    # Admins for the browser audit: one per look (each keeps its own light/dark and text size).
    for i in range(1, 9):
        ok(c.post("/api/people", json={"email": f"audit{i}@example.org", "password": PASSWORD, "role": "admin", "name": f"Audit {i}"}))

    tmp = DATA / "seed-media"
    tmp.mkdir(parents=True, exist_ok=True)

    def recording(title: str, colour: str) -> int:
        p = video(tmp / f"{title}.mp4", 6, colour)
        with open(p, "rb") as f:
            return ok(c.post("/api/library", files={"file": (p.name, f, "video/mp4")}, data={"title": title, "kind": "recording"}))["id"]

    sat = ok(c.post("/api/series", json={"name": "Saturday Service", "weekday": 5, "time": "11:00", "destinations": [yt, fb], "privacy": "public", "kind": "service"}))
    ok(c.post("/api/series", json={"name": "Tuesday Bible Study", "weekday": 1, "time": "19:30", "destinations": [yt], "privacy": "public", "kind": "study"}))

    # A service on the calendar in two days, approved; one more waiting for approval with an edit; one that needs words.
    m1 = recording("Walking in the Spirit, Part 7", "navy")
    s1 = ok(c.post("/api/content", json={"kind": "broadcast", "title": "Walking in the Realities of the Spirit, Part 7", "media_id": m1,
                                         "body": "Bishop Curtis continues the series on living by the Spirit, from Galatians 5.\n\nJoin us live and share it with someone who needs it."}))
    ok(c.post(f"/api/content/{s1['id']}/revisions/1/approve"))
    at = (datetime.now(timezone.utc) + timedelta(days=2, hours=3)).replace(minute=0, second=0, microsecond=0)
    ok(c.post("/api/calendar", json={"content_id": s1["id"], "rev": 1, "scheduled_at": at.isoformat(), "destinations": [yt, fb], "privacy": "public"}))
    # Phase 2: an emergency hide on the approved revision, and a blackout and an end saved as revision 2 (waits for approval).
    ok(c.post(f"/api/services/{s1['id']}/hides", json={"start_s": 3, "end_s": 4, "note": "A name that must not go out"}))
    ok(c.put(f"/api/services/{s1['id']}/airs", json={"blackouts": [{"start_s": 1, "end_s": 2, "note": "Announcements"}], "end_s": 5.5}))

    m2 = recording("Walking in the Spirit, Part 8", "darkgreen")
    s2 = ok(c.post("/api/content", json={"kind": "broadcast", "title": "Walking in the Realities of the Spirit, Part 8", "media_id": m2,
                                         "body": "Part 8 of the series.", "series_id": sat["id"]}))
    ok(c.post(f"/api/content/{s2['id']}/revisions/1/approve"))
    ok(c.post(f"/api/content/{s2['id']}/revisions", json={"body": "Part 8: walking it out before we talk it out. Bishop Curtis on Romans 8."}))

    m3 = recording("Bible Study, Part 6", "maroon")
    ok(c.post("/api/content", json={"kind": "broadcast", "title": "Bible Study, Part 6", "media_id": m3, "body": ""}))

    # Posts: one approved and scheduled, one waiting for approval, one approved and not scheduled.
    p1 = ok(c.post("/api/content", json={"kind": "post", "title": "Saturday reminder", "body": "This Saturday at 11, Part 8 of Walking in the Spirit. Bring a friend!"}))
    ok(c.post(f"/api/content/{p1['id']}/revisions/1/approve"))
    ok(c.post("/api/calendar", json={"content_id": p1["id"], "rev": 1, "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(), "destinations": [fb]}))
    ok(c.post("/api/content", json={"kind": "post", "title": "Quote: the Spirit is not a feeling", "body": "“The Spirit is not a feeling; it is a Person who walks with you.” Bishop Curtis"}))
    p3 = ok(c.post("/api/content", json={"kind": "post", "title": "Christmas Eve invitation", "body": "Join us Christmas Eve at 7 PM for carols and the Word."}))
    ok(c.post(f"/api/content/{p3['id']}/revisions/1/approve"))


def receipt_examples(c, app):
    """Optional delivery fixtures for the work list audit. No publisher or live connections."""
    from urpostcore.models import CalendarEntry, Delivery, now
    from urpostcore.scope import Scope

    ok(c.post("/api/content/1/revisions", json={"title": "Pending title for next Saturday", "body": "Words for review"}))
    with app.state.session_factory() as db:
        scope = Scope(db, 1)
        e = scope.one(CalendarEntry, CalendarEntry.content_id == 4)
        e.status, e.destinations = "partial", [1, 2]
        e.scheduled_at = now() - timedelta(hours=1)
        for ch, status in [(1, "sent"), (2, "unknown")]:
            scope.add(Delivery(channel_id=ch, entry_id=e.id, revision_id=e.revision_id,
                               status=status, attempts=1, sent_at=now() if status == "sent" else None))
        db.commit()
    for title, status in [("The study reminder", "held"), ("The welcome post", "failed"), ("Last week", "published")]:
        item = ok(c.post("/api/content", json={"kind": "post", "title": title, "body": "A note for our church."}))
        ok(c.post(f"/api/content/{item['id']}/revisions/1/approve"))
        entry = ok(c.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "destinations": [2],
                                                "scheduled_at": (now() + timedelta(hours=5)).isoformat()}))
        with app.state.session_factory() as db:
            scope = Scope(db, 1)
            e = scope.get(CalendarEntry, entry["id"])
            e.status, e.scheduled_at = status, now() - timedelta(hours=2)
            if status != "held":
                scope.add(Delivery(channel_id=2, entry_id=e.id, revision_id=e.revision_id, attempts=1,
                                   status="sent" if status == "published" else "failed",
                                   sent_at=now() if status == "published" else None))
            db.commit()
        if status == "published":
            ok(c.post(f"/api/content/{item['id']}/revisions", json={"title": "A different edition", "body": "New words."}))
            ok(c.post(f"/api/content/{item['id']}/revisions/2/approve"))


def main() -> None:
    if DATA.exists():
        shutil.rmtree(DATA)
    DATA.mkdir(parents=True)
    settings = Settings(_env_file=None, data_dir=DATA, publisher=False, host="127.0.0.1", port=PORT)
    app = create_app(settings, engine=make_engine(settings))
    with TestClient(app) as c:
        if "--empty" not in sys.argv[3:]:
            seed(c)
        if "--receipts" in sys.argv[3:]:
            receipt_examples(c, app)
    print("ready", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
