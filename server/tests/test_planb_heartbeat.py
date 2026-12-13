"""Plan B (sent by hand) and the outside heartbeat."""

import time

import pytest

from conftest import add_person, broadcast_done, needs_ffmpeg, schedule_live, setup_org, wait_until, PASSWORD
from test_reliability import Scripted


def one(c, video):
    ch = c.post("/api/channels", json={"provider": "test", "name": "Church YouTube"}).json()
    c.app.state.broadcaster.providers["test"] = Scripted()
    return schedule_live(c, video, [ch["id"]], title="Sunday"), ch


@needs_ffmpeg
def test_the_kit_has_the_approved_words_and_the_recording(live, short_video):
    e, ch = one(live, short_video)
    k = live.get(f"/api/planb/{e['id']}").json()
    assert k["title"] == "Sunday" and k["description"] == "Join us live." and k["can_mark"]
    assert k["copy"].startswith("Sunday") and k["recording"]["download"].startswith("/api/planb/")
    assert live.get(k["recording"]["download"]).content == short_video.read_bytes()
    assert k["channels"][0]["name"] == "Church YouTube" and not k["channels"][0]["sent_by_hand"]


@needs_ffmpeg
def test_sent_by_hand_stands_urpost_down_and_writes_an_honest_receipt(live, short_video):
    e, ch = one(live, short_video)
    r = live.post(f"/api/planb/{e['id']}/sent-by-hand", json={"channel_ids": [ch["id"]], "url": "https://youtube.com/live/x"})
    assert r.status_code == 200 and r.json()["status"] == "published", r.text
    cal = next(x for x in live.get("/api/calendar").json() if x["id"] == e["id"])
    assert cal["status"] == "published" and cal["deliveries"][0]["status"] == "sent"
    assert "by hand" in (cal["note"] or "")
    assert live.get(f"/api/broadcasts/{e['id']}").json()["status"] == "canceled"
    assert not live.app.state.broadcaster.start(e["bid"])  # it can never start the same service again
    assert live.post(f"/api/planb/{e['id']}/sent-by-hand", json={"channel_ids": [ch["id"]]}).status_code == 409


@needs_ffmpeg
def test_sent_by_hand_refuses_a_service_that_is_on_air(live, long_video):
    e, ch = one(live, long_video)
    assert live.app.state.broadcaster.start(e["bid"])
    wait_until(lambda: live.get(f"/api/broadcasts/{e['id']}").json()["status"] in {"starting", "live"}, 20)
    assert live.post(f"/api/planb/{e['id']}/sent-by-hand", json={"channel_ids": [ch["id"]]}).status_code == 409
    broadcast_done(live, e["id"])


@needs_ffmpeg
def test_only_people_who_can_schedule_mark_it(live, short_video):
    e, ch = one(live, short_video)
    add_person(live, "viewer@example.org", "viewer")
    live.post("/api/auth/logout")
    assert live.post("/api/auth/login", json={"email": "viewer@example.org", "password": PASSWORD}).status_code == 200
    assert live.post(f"/api/planb/{e['id']}/sent-by-hand", json={"channel_ids": [ch["id"]]}).status_code == 403


def test_the_heartbeat_needs_its_own_token(live):
    assert live.get("/api/heartbeat").status_code == 401
    assert live.get("/api/heartbeat", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert live.get("/api/heartbeat/settings").json() == {"token_set": False, "env_token": False}
    tok = live.post("/api/heartbeat/token").json()["token"]
    assert tok.startswith("uph_") and live.get("/api/heartbeat/settings").json()["token_set"]
    r = live.get("/api/heartbeat", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200 and r.json()["ok"] and r.json()["on_air"] == 0
    tok2 = live.post("/api/heartbeat/token").json()["token"]  # a new one replaces the old
    assert live.get("/api/heartbeat", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    assert live.get("/api/heartbeat", headers={"Authorization": f"Bearer {tok2}"}).status_code == 200
    live.delete("/api/heartbeat/token")
    assert live.get("/api/heartbeat", headers={"Authorization": f"Bearer {tok2}"}).status_code == 401


@needs_ffmpeg
def test_the_heartbeat_fails_when_a_service_on_air_has_no_broadcaster(live, long_video):
    from sqlalchemy import select
    from urpostcore.models import Broadcast

    e, ch = one(live, long_video)
    tok = live.post("/api/heartbeat/token").json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert live.get("/api/heartbeat", headers=h).json()["next_start_s"] is not None
    with live.app.state.session_factory() as db:  # "live" in the database, but nothing is running it
        row = db.get(Broadcast, e["bid"])
        row.status = "live"
        db.commit()
    r = live.get("/api/heartbeat", headers=h)
    assert r.status_code == 503 and "not running" in r.json()["problem"]
    assert "Sunday" not in r.text and "Church" not in r.text  # names nothing
