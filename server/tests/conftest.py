from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_memory_engine

PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def calm_disk(monkeypatch):
    """The machine running the tests may have a full disk; the app is told it is a third full unless a test says so."""
    from urpostcore import storagekeep

    monkeypatch.setattr(storagekeep, "disk", lambda settings: {"used": 30, "total": 100, "free": 70, "pct": 30.0})


@pytest.fixture
def app(tmp_path):
    return create_app(Settings(_env_file=None, data_dir=tmp_path, publisher=False), engine=make_memory_engine())


@pytest.fixture
def client(app):
    return TestClient(app)


def setup_org(client: TestClient, slug="rore", email="owner@example.org") -> TestClient:
    r = client.post(
        "/api/setup",
        json={"org_name": slug.upper(), "slug": slug, "email": email, "password": PASSWORD},
    )
    assert r.status_code == 201, r.text
    return client


def add_person(owner: TestClient, email: str, role: str) -> None:
    r = owner.post("/api/people", json={"email": email, "password": PASSWORD, "role": role})
    assert r.status_code == 201, r.text


def signed_in(app, email: str, org: str | None = None) -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": PASSWORD, "org": org})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def owner(client):
    return setup_org(client)


# ---- live broadcasts ----------------------------------------------------------------------------------
import os
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone

from urpostcore.db import make_engine

FFMPEG = shutil.which("ffmpeg")
# In CI a missing ffmpeg must fail loudly, never skip the broadcast tests.
needs_ffmpeg = pytest.mark.skipif(FFMPEG is None and not os.environ.get("CI"), reason="ffmpeg is not installed")


@pytest.fixture(scope="session")
def long_video(tmp_path_factory):
    """Twelve seconds of picture and sound: long enough to drop and reconnect, short enough for a test."""
    out = tmp_path_factory.mktemp("media") / "twelve seconds.mp4"
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc=duration=12:size=320x240:rate=25",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=12",
                    "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


@pytest.fixture(scope="session")
def short_video(tmp_path_factory):
    out = tmp_path_factory.mktemp("media") / "five seconds.mp4"
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc=duration=5:size=320x240:rate=25",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
                    "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


@pytest.fixture
def live_app(tmp_path):
    """A server on a real database file: broadcasts run on their own threads, which an in-memory one can't share."""
    settings = Settings(_env_file=None, data_dir=tmp_path, publisher=False)
    return create_app(settings, engine=make_engine(settings))


@pytest.fixture
def live(live_app):
    return setup_org(TestClient(live_app))


def add_recording(c: TestClient, video, title="Faith That Holds") -> int:
    with open(video, "rb") as f:
        r = c.post("/api/library", files={"file": (video.name, f, "video/mp4")}, data={"title": title, "kind": "recording"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def schedule_live(c: TestClient, video, channel_ids, title="Faith That Holds", privacy="public", hours=2.0, body="Join us live."):
    """An approved broadcast of a recording, scheduled `hours` from now. Returns the calendar entry, with its broadcast id."""
    media = add_recording(c, video, title)
    item = c.post("/api/content", json={"kind": "broadcast", "title": title, "body": body, "media_id": media}).json()
    assert c.post(f"/api/content/{item['id']}/revisions/1/approve").status_code == 200
    at = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
    r = c.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": at, "destinations": list(channel_ids),
                                      "privacy": privacy})
    assert r.status_code == 201, r.text
    entry = r.json()
    return {**entry, "bid": c.get(f"/api/broadcasts/{entry['id']}").json()["id"], "content_id": item["id"]}


def wait_until(fn, seconds=60, every=0.3):
    deadline = time.time() + seconds
    while time.time() < deadline:
        got = fn()
        if got:
            return got
        time.sleep(every)
    raise AssertionError("timed out waiting")


def broadcast_done(c: TestClient, entry_id: int, seconds=60):
    def done():
        cur = c.get(f"/api/broadcasts/{entry_id}").json()
        return cur if cur["status"] in {"completed", "recovery_required"} else None
    return wait_until(done, seconds)


def approve_latest(c: TestClient, content_id: int) -> int:
    """Approves the newest revision of a content item (an Admin's tap). Since Phase 2 a change to what airs writes a
    new revision; approving it moves the calendar entry to it. Returns the revision number."""
    rev = c.get(f"/api/content/{content_id}").json()["latest_rev"]
    r = c.post(f"/api/content/{content_id}/revisions/{rev}/approve")
    assert r.status_code == 200, r.text
    return rev
