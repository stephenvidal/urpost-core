"""A recording going out live: claimed once, final when done, held when it can't start on time."""

import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from conftest import broadcast_done, needs_ffmpeg, schedule_live, wait_until
from urpostcore.broadcast.providers import Provider
from urpostcore.models import Approval, Broadcast, Delivery

pytestmark = needs_ffmpeg


def add_test_channel(c, name="Test channel", provider="test"):
    r = c.post("/api/channels", json={"provider": provider, "name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def start_and_finish(c, entry):
    assert c.app.state.broadcaster.start(entry["bid"])
    return broadcast_done(c, entry["id"])


def test_a_recording_goes_live_everywhere_and_is_final(live, short_video):
    a, b = add_test_channel(live, "One"), add_test_channel(live, "Two")
    entry = schedule_live(live, short_video, [a, b])
    assert entry["live"] is True
    done = start_and_finish(live, entry)
    assert done["status"] == "completed" and done["reason"] == "finished"
    assert {d["status"] for d in done["destinations"]} == {"ended"}
    assert abs(done["duration_s"] - 5) < 1
    cal = live.get("/api/calendar").json()[0]
    assert cal["status"] == "published" and {d["status"] for d in cal["deliveries"]} == {"sent"}  # the calendar shows the receipt
    # A completed broadcast is final: nothing starts it again, by hand or by the clock.
    bc = live.app.state.broadcaster
    assert bc.start(entry["bid"]) is False
    bc.clock = lambda: datetime.now(timezone.utc) + timedelta(hours=3)
    assert bc.tick() == {"primed": 0, "started": 0, "missed": 0}


def test_a_broadcast_starts_once_even_when_claimed_twice_at_the_same_moment(live, short_video):
    entry = schedule_live(live, short_video, [add_test_channel(live)])
    bc = live.app.state.broadcaster
    results: list[bool] = []
    gate = threading.Barrier(4)

    def go():
        gate.wait()
        results.append(bc.start(entry["bid"]))

    threads = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count(True) == 1
    assert broadcast_done(live, entry["id"])["status"] == "completed"
    with live.app.state.session_factory() as db:
        assert len(db.scalars(select(Delivery)).all()) == 1  # one receipt, not four


def test_the_clock_primes_then_starts_at_the_scheduled_time(live, short_video):
    entry = schedule_live(live, short_video, [add_test_channel(live)], hours=2)
    bc = live.app.state.broadcaster
    at = datetime.fromisoformat(entry["scheduled_at"])
    bc.clock = lambda: at - timedelta(hours=1)
    assert bc.tick()["primed"] == 1
    wait_until(lambda: (d := live.get(f"/api/broadcasts/{entry['id']}").json()["destinations"])
               and d[0]["status"] == "primed")  # priming runs on its own thread
    bc.clock = lambda: at
    assert bc.tick()["started"] == 1
    assert broadcast_done(live, entry["id"])["status"] == "completed"


def test_a_missed_start_waits_for_a_person_who_picks_a_new_time(live, short_video):
    entry = schedule_live(live, short_video, [add_test_channel(live)])
    bc = live.app.state.broadcaster
    at = datetime.fromisoformat(entry["scheduled_at"])
    bc.clock = lambda: at + timedelta(minutes=20)  # past the 15-minute grace
    assert bc.tick()["missed"] == 1 and bc.tick()["started"] == 0
    cal = live.get("/api/calendar").json()[0]
    assert cal["status"] == "held" and "Choose what to do" in cal["note"]
    assert live.get(f"/api/broadcasts/{entry['id']}").json()["status"] == "canceled"
    assert bc.start(entry["bid"]) is False  # never goes live late on its own
    later = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()
    r = live.patch(f"/api/calendar/{entry['id']}", json={"scheduled_at": later, "status": "scheduled"})
    assert r.status_code == 200 and r.json()["status"] == "scheduled"
    assert live.get(f"/api/broadcasts/{entry['id']}").json()["status"] == "scheduled"  # it can go live at the new time


def test_it_only_starts_while_the_approved_text_is_still_approved(live, short_video, live_app):
    entry = schedule_live(live, short_video, [add_test_channel(live)])
    with live_app.state.session_factory() as db:
        db.delete(db.scalars(select(Approval)).first())  # an approval is withdrawn by hand in the database
        db.commit()
    assert live.app.state.broadcaster.start(entry["bid"]) is False
    bc = live.app.state.broadcaster
    bc.clock = lambda: datetime.fromisoformat(entry["scheduled_at"])
    assert bc.tick()["missed"] == 1
    assert "no longer approved" in live.get("/api/calendar").json()[0]["note"]


def test_only_channels_that_take_a_live_stream_can_be_chosen(live, short_video):
    from conftest import add_recording

    class PostsOnly:
        key, label, carries, needs_login, max_chars = "postsonly", "Posts only", frozenset({"text"}), False, None

    live.app.state.publisher.providers["postsonly"] = PostsOnly()
    ch = add_test_channel(live, "Posts", "postsonly")
    media = add_recording(live, short_video)
    item = live.post("/api/content", json={"kind": "broadcast", "title": "T", "body": "b", "media_id": media}).json()
    live.post(f"/api/content/{item['id']}/revisions/1/approve")
    at = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    r = live.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": at, "destinations": [ch]})
    assert r.status_code == 422 and "can't take a live broadcast" in r.text


def test_a_live_entry_is_never_sent_as_a_post_or_retried(live, short_video):
    entry = schedule_live(live, short_video, [add_test_channel(live)], hours=-1)  # already due
    pub = live.app.state.publisher
    pub.settings.late_hold_s = 10**9
    assert pub.tick() == {"held": 0, "started": 0}  # the post clock leaves it to the broadcast clock
    assert live.post(f"/api/calendar/{entry['id']}/retry").status_code == 409


def test_cancelling_removes_the_platform_event_that_was_set_up(live, short_video):
    class Tracks(Provider):
        key, label, primes_early = "test", "Test channel", True

        def __init__(self):
            self.cancelled = 0

        def prime(self, ch, secrets, ctx):
            return {"external_id": "ev-1", "watch_url": None, "secret": {"stream_url": "x"}}

        def cancel(self, ch, secrets, state):
            self.cancelled += 1

    prov = Tracks()
    live.app.state.broadcaster.providers["test"] = prov
    entry = schedule_live(live, short_video, [add_test_channel(live)])
    bc = live.app.state.broadcaster
    assert bc.prime(entry["bid"]) and bc.wait(entry["bid"]) is None
    assert live.get(f"/api/broadcasts/{entry['id']}").json()["status"] == "primed"
    assert live.patch(f"/api/calendar/{entry['id']}", json={"status": "cancelled"}).status_code == 200
    assert prov.cancelled == 1
    assert live.get(f"/api/broadcasts/{entry['id']}").json()["status"] == "canceled"


def test_nothing_in_the_broadcast_view_shows_a_stream_key(live, short_video):
    ch = live.post("/api/channels", json={"provider": "rtmp", "name": "Custom", "secrets": {"url": "rtmp://127.0.0.1:9/live", "key": "TOPSECRETKEY"}}).json()
    entry = schedule_live(live, short_video, [ch["id"]])
    assert live.app.state.broadcaster.start(entry["bid"])
    broadcast_done(live, entry["id"])
    for path in (f"/api/broadcasts/{entry['id']}", "/api/calendar", "/api/channels"):
        assert "TOPSECRETKEY" not in live.get(path).text


def test_another_organization_cannot_see_a_broadcast(live, short_video, live_app):
    from fastapi.testclient import TestClient

    from conftest import PASSWORD, signed_in
    from urpostcore import models
    from urpostcore.security import hash_password

    entry = schedule_live(live, short_video, [add_test_channel(live)])
    with live_app.state.session_factory() as db:
        org = models.Organization(slug="two", name="Two")
        user = models.User(email="b@two.org", password_hash=hash_password(PASSWORD))
        db.add_all([org, user])
        db.flush()
        db.add(models.Membership(org_id=org.id, user_id=user.id, role="owner"))
        db.commit()
    two = signed_in(live_app, "b@two.org")
    assert two.get(f"/api/broadcasts/{entry['id']}").status_code == 404
    assert two.post(f"/api/broadcasts/{entry['id']}/stop").status_code == 404
    assert two.get("/api/calendar").json() == []
