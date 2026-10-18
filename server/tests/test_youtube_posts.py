"""Video uploads to YouTube, and the rule that a lost connection never turns into a second upload."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from conftest import setup_org
from fake_platforms import YT_CHANNEL, FakePlatforms
from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_memory_engine
from urpostcore.platforms import http as platform_http

AT = datetime(2026, 10, 25, 23, 30, tzinfo=timezone.utc)


@pytest.fixture
def fake():
    f = FakePlatforms()
    platform_http.set_transport(f.transport())
    yield f
    platform_http.set_transport(None)


@pytest.fixture
def owner_app(tmp_path):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, publisher=False), engine=make_memory_engine())
    app.state.publisher.retry_delays_s = (0, 0)
    app.state.publisher.clock = lambda: AT + timedelta(minutes=1)
    return app, setup_org(TestClient(app))


def youtube_channel(owner):
    cid = owner.post("/api/channels", json={"provider": "youtube", "name": "Church YouTube", "external_id": YT_CHANNEL[0],
                                            "secrets": {"client_id": "cid", "client_secret": "csec", "refresh_token": "rt"}}).json()["id"]
    assert owner.post(f"/api/channels/{cid}/check").json()["status"] == "connected"
    return cid


def upload(owner, app, privacy="public", kind="recording", name="clip.mp4", mime="video/mp4", text="A short word for the week"):
    m = owner.post("/api/library", files={"file": (name, b"v" * 4096, mime)}, data={"kind": kind}).json()
    item = owner.post("/api/content", json={"title": "Sunday clip", "body": text, "media_id": m["id"]}).json()
    owner.post(f"/api/content/{item['id']}/revisions/1/approve")
    cid = youtube_channel(owner)
    r = owner.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": AT.isoformat(),
                                          "destinations": [cid], "privacy": privacy})
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    pub = app.state.publisher
    assert pub.tick()["started"] == 1
    pub.wait(eid)
    return next(e for e in owner.get("/api/calendar").json() if e["id"] == eid)


def test_a_video_is_uploaded_with_the_approved_text_and_chosen_privacy(owner_app, fake):
    app, owner = owner_app
    e = upload(owner, app, privacy="unlisted")
    d = e["deliveries"][0]
    up = next(iter(fake.yt_uploads.values()))
    assert e["status"] == "published" and d["status"] == "sent" and d["url"] == f"https://www.youtube.com/watch?v={up['video_id']}"
    assert up["meta"]["snippet"]["title"] == "Sunday clip" and up["meta"]["snippet"]["description"] == "A short word for the week"
    assert up["meta"]["status"]["privacyStatus"] == "unlisted" and up["bytes"] == 4096
    shown = owner.get("/api/channels").text
    assert "csec" not in shown and "refresh_token" not in shown  # the login stays sealed


def test_a_picture_or_text_cannot_go_to_youtube(owner_app, fake):
    app, owner = owner_app
    cid = youtube_channel(owner)
    item = owner.post("/api/content", json={"title": "t", "body": "words"}).json()
    owner.post(f"/api/content/{item['id']}/revisions/1/approve")
    eid = owner.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": AT.isoformat(), "destinations": [cid]}).json()["id"]
    app.state.publisher.tick()
    app.state.publisher.wait(eid)
    d = next(e for e in owner.get("/api/calendar").json() if e["id"] == eid)["deliveries"][0]
    assert d["status"] == "skipped" and "needs a video" in d["error"] and not fake.yt_uploads


def test_a_lost_connection_after_the_last_byte_is_confirmed_not_resent(owner_app, fake):
    fake.yt_upload_mode = "drop_complete"  # YouTube got everything, but the answer never came back
    app, owner = owner_app
    d = upload(owner, app)["deliveries"][0]
    assert d["status"] == "sent" and len(fake.yt_uploads) == 1
    assert fake.calls.count("yt.upload.start") == 1 and fake.calls.count("yt.upload.bytes") == 1  # no second upload
    assert "yt.upload.status" in fake.calls  # it asked YouTube instead of guessing


def test_an_upload_that_never_finished_is_tried_again_from_a_fresh_start(owner_app, fake):
    fake.yt_upload_mode = "drop_incomplete"
    app, owner = owner_app
    d = upload(owner, app)["deliveries"][0]
    assert d["status"] == "failed" and d["attempts"] == 1 and "nothing was posted" in d["error"]
    assert fake.calls.count("yt.upload.start") == 3 and not any(u["stored"] for u in fake.yt_uploads.values())  # 1 try + 2 retries


def test_when_youtube_cannot_say_a_person_decides_and_nothing_is_retried(owner_app, fake):
    fake.yt_upload_mode = "drop_unknown"
    app, owner = owner_app
    d = upload(owner, app)["deliveries"][0]
    assert d["status"] == "failed" and "mark it sent or send it again" in d["error"]
    assert fake.calls.count("yt.upload.start") == 1 and fake.calls.count("yt.upload.bytes") == 1  # never blindly repeated


def test_a_refused_upload_is_final(owner_app, fake):
    fake.yt_upload_mode = "reject"
    app, owner = owner_app
    d = upload(owner, app)["deliveries"][0]
    assert d["status"] == "failed" and "permission" in d["error"]


def test_privacy_must_be_one_of_the_three(owner_app, fake):
    app, owner = owner_app
    item = owner.post("/api/content", json={"title": "t", "body": "b"}).json()
    owner.post(f"/api/content/{item['id']}/revisions/1/approve")
    r = owner.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": AT.isoformat(), "destinations": [], "privacy": "everyone"})
    assert r.status_code == 422
