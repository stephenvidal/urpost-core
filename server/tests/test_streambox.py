"""Streambox ingest: keys, the MediaMTX gate, matching a push to a schedule, cadence, filing, missed feeds.
MediaMTX itself is faked (its path list); the recorded segments and ffmpeg are real."""

import os
import subprocess
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from conftest import FFMPEG, add_recording, needs_ffmpeg, setup_org
from urpostcore import alerts
from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_engine
from urpostcore.models import Approval, AuditEvent, ContentItem, MediaItem, Revision, Series, Slot, StreamboxFeed
from urpostcore.scope import Scope
from urpostcore import series as svc

TOKEN = "hook-token"
T0 = datetime(2026, 12, 2, 23, 30, tzinfo=timezone.utc)  # Wednesday evening study starts here


@pytest.fixture
def box(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", publisher=False, streambox_dir=tmp_path / "rec",
                        streambox_token=TOKEN, streambox_grace_s=60)
    app = create_app(settings, engine=make_engine(settings))
    c = setup_org(TestClient(app))
    app.state.live = []
    app.state.streambox.paths = lambda: [{"name": n, "ready": True, "bytesReceived": 1000} for n in app.state.live]
    return c


def make_study(c, cadence="week1", **over):
    ch = c.post("/api/channels", json={"provider": "test", "name": "Church"}).json()["id"]
    body = {"name": "Wednesday Bible Study", "weekday": 2, "time": "18:30", "destinations": [ch], "kind": "study",
            "recording_cadence": cadence, "default_description": "Study for {date}."} | over
    r = c.post("/api/series", json=body)
    assert r.status_code == 201, r.text
    s = r.json()
    # fixed occurrences around T0 so the test never depends on today's date
    with c.app.state.session_factory() as db:
        for x in db.scalars(select(Slot)):
            db.delete(x)
        db.flush()
        sc = Scope(db, 1)
        for week in range(3):
            sc.add(Slot(series_id=s["id"], scheduled_at=T0 + timedelta(weeks=week)))
        db.commit()
    return s


def standing_key(c):
    r = c.post("/api/streambox/keys", json={"label": "Church box"})
    assert r.status_code == 201, r.text
    return r.json()


def segment(box, key_id, video, tmp_path, at):
    """What MediaMTX leaves behind: an MPEG-TS copy of the push, in the folder named after the path."""
    d = tmp_path / "rec" / "in" / f"k{key_id}"
    d.mkdir(parents=True, exist_ok=True)
    out = d / "2026-12-02_23-30-00-000000.ts"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(video), "-c", "copy", "-f", "mpegts", str(out)], check=True)
    os.utime(out, (at.timestamp(), at.timestamp()))  # the test's clock is fixed, so the file's age is too
    return out


def push(c, key_id, at, tmp_path, video):
    """The box starts pushing, stops, and the grace period passes."""
    w = c.app.state.streambox
    c.app.state.live = [f"in/k{key_id}"]
    w.tick(at)
    segment(c, key_id, video, tmp_path, at)
    c.app.state.live = []
    w.tick(at + timedelta(seconds=30))
    w.tick(at + timedelta(seconds=120))
    w.wait()


# ---- the MediaMTX gate ----------------------------------------------------------------------------------

def gate(c, path, password, token=TOKEN, action="publish"):
    return c.post(f"/api/streambox/mtx/auth?t={token}", json={"action": action, "path": path, "password": password, "query": ""})


def test_only_a_live_key_may_publish(box):
    k = standing_key(box)
    path = f"in/k{k['id']}"
    assert gate(box, path, k["secret"]).status_code == 200
    assert gate(box, path, "wrong").status_code == 401
    assert gate(box, path, k["secret"], token="nope").status_code == 401
    assert gate(box, path, k["secret"], action="read").status_code == 401
    assert gate(box, "in/k999", k["secret"]).status_code == 401
    q = box.post(f"/api/streambox/mtx/auth?t={TOKEN}", json={"action": "publish", "path": path, "query": f"pass={k['secret']}"})
    assert q.status_code == 200  # the secret may come as the pass query
    assert box.delete(f"/api/streambox/keys/{k['id']}").status_code == 200
    assert gate(box, path, k["secret"]).status_code == 401


def test_the_gate_needs_no_token_but_refuses_anything_that_came_through_a_proxy(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path / "d", publisher=False, streambox_dir=tmp_path / "rec")
    c = setup_org(TestClient(create_app(settings, engine=make_engine(settings))))
    k = standing_key(c)
    body = {"action": "publish", "path": f"in/k{k['id']}", "password": k["secret"]}
    assert c.post("/api/streambox/mtx/auth", json=body).status_code == 200
    assert c.post("/api/streambox/mtx/auth", json=body, headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 401


def test_the_address_can_be_set_in_the_app(box):
    assert box.put("/api/streambox/host", json={"host": "ingest.example.org"}).json()["address"] == "rtmp://ingest.example.org:1935/in"
    assert box.get("/api/streambox").json()["host"] == "ingest.example.org"
    assert box.put("/api/streambox/host", json={"host": "bad host!"}).status_code == 422
    assert box.put("/api/streambox/host", json={"host": ""}).json()["host"] is None


def test_the_secret_is_shown_once_and_only_its_hash_is_kept(box):
    k = standing_key(box)
    assert k["secret"] in k["stream_key"]
    listed = box.get("/api/streambox").json()
    assert k["secret"] not in str(listed) and listed["keys"][0]["id"] == k["id"]
    with box.app.state.session_factory() as db:
        from urpostcore.models import StreamboxKey

        row = db.get(StreamboxKey, k["id"])
        assert row.secret_hash != k["secret"] and k["secret"] not in row.secret_hash


def test_only_admins_manage_keys(box):
    from conftest import add_person, signed_in

    add_person(box, "prod@example.org", "producer")
    p = signed_in(box.app, "prod@example.org")
    assert p.post("/api/streambox/keys", json={}).status_code == 403
    assert p.get("/api/streambox").status_code == 200


# ---- a push becomes a recording -------------------------------------------------------------------------

@needs_ffmpeg
def test_a_push_during_the_study_is_filed_to_air_a_week_later(box, tmp_path, short_video):
    s = make_study(box)
    k = standing_key(box)
    push(box, k["id"], T0 + timedelta(minutes=5), tmp_path, short_video)
    with box.app.state.session_factory() as db:
        f = db.scalars(select(StreamboxFeed)).one()
        assert f.status == "done" and f.series_id == s["id"], f.note
        m = db.get(MediaItem, f.media_id)
        assert m.kind == "recording" and m.size > 0 and f.detail["video"] == "h264" and f.detail["audio"] == "aac"
        c = db.get(ContentItem, f.content_id)
        assert c.kind == "broadcast" and c.series_id == s["id"] and c.media_id == m.id
        assert c.not_before.replace(tzinfo=timezone.utc) == T0 + timedelta(weeks=1) - timedelta(minutes=1)
        r = db.scalars(select(Revision).where(Revision.content_id == c.id)).one()
        assert r.author_kind == "streambox" and r.body.startswith("Study for December 9, 2026")
        assert db.scalars(select(Approval)).first() is None  # nothing is approved by itself
        assert {e.action for e in db.scalars(select(AuditEvent))} >= {"streambox.started", "streambox.recorded", "streambox.ready"}
    card = box.get("/api/streambox").json()
    assert card["feeds"][0]["goes_to"]["slot"]["scheduled_at"].startswith("2026-12-09")
    assert not (tmp_path / "rec" / "in" / f"k{k['id']}" / "2026-12-02_23-30-00-000000.ts").exists()


@needs_ffmpeg
def test_the_recording_airs_in_the_cadence_week_and_never_earlier(box, tmp_path, short_video):
    make_study(box)
    k = standing_key(box)
    push(box, k["id"], T0 + timedelta(minutes=5), tmp_path, short_video)
    with box.app.state.session_factory() as db:
        c = db.scalars(select(ContentItem)).one()
        cid = c.id
    assert box.post(f"/api/content/{cid}/revisions/1/approve").status_code == 200
    with box.app.state.session_factory() as db:
        sc = Scope(db, 1)
        svc.fill(sc, box.app.state.broadcaster, T0 - timedelta(days=1))
        db.commit()
        slots = {as_dt: x for x in sc.all(Slot) for as_dt in [x.scheduled_at.replace(tzinfo=timezone.utc)]}
        assert slots[T0].status == "open" and slots[T0 + timedelta(weeks=1)].status == "filled"
        assert slots[T0 + timedelta(weeks=2)].status == "open"


@needs_ffmpeg
def test_hold_and_no_match_keep_it_in_the_library_and_ask(box, tmp_path, short_video):
    make_study(box, cadence="hold")
    k = standing_key(box)
    push(box, k["id"], T0 + timedelta(minutes=5), tmp_path, short_video)
    with box.app.state.session_factory() as db:
        f = db.scalars(select(StreamboxFeed)).one()
        assert f.status == "done" and f.media_id and f.content_id is None and f.asked
        ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "streambox.needs_decision")).one()
        (kind, title, _), _ = alerts.derive(db, ev)
        assert kind == "problem" and title.startswith("Where should it go?")
    # far from every schedule: also waits
    push(box, k["id"], T0 + timedelta(days=3), tmp_path, short_video)
    with box.app.state.session_factory() as db:
        assert [f.series_id for f in db.scalars(select(StreamboxFeed).order_by(StreamboxFeed.id))] == [1, None]


@needs_ffmpeg
def test_a_person_can_choose_the_date_or_the_library_for_one_feed(box, tmp_path, short_video):
    make_study(box)
    k = standing_key(box)
    push(box, k["id"], T0 + timedelta(minutes=5), tmp_path, short_video)
    fid = box.get("/api/streambox").json()["feeds"][0]["id"]
    assert box.put(f"/api/streambox/feeds/{fid}/target", json={"slot_id": 999}).status_code == 422
    r = box.put(f"/api/streambox/feeds/{fid}/target", json={"slot_id": 3}).json()
    assert r["chosen"] and r["goes_to"]["slot"]["scheduled_at"].startswith("2026-12-16")
    with box.app.state.session_factory() as db:
        assert db.scalars(select(ContentItem)).one().not_before.replace(tzinfo=timezone.utc) == T0 + timedelta(weeks=2) - timedelta(minutes=1)
    assert box.put(f"/api/streambox/feeds/{fid}/target", json={"library": True}).json()["goes_to"]["where"] == "library"
    with box.app.state.session_factory() as db:
        assert db.scalars(select(ContentItem)).one().series_id is None
    back = box.put(f"/api/streambox/feeds/{fid}/target", json={}).json()
    assert back["goes_to"]["where"] == "slot" and back["chosen"] is False
    with box.app.state.session_factory() as db:
        assert db.scalars(select(ContentItem)).one().series_id == 1


def test_a_key_for_one_date_never_guesses(box):
    s = make_study(box)
    k = box.post("/api/streambox/keys", json={"slot_id": 3}).json()
    w = box.app.state.streambox
    box.app.state.live = [f"in/k{k['id']}"]
    w.tick(T0 + timedelta(days=30))  # nowhere near any time: the key alone says which date
    with box.app.state.session_factory() as db:
        f = db.scalars(select(StreamboxFeed)).one()
        assert f.matched_slot_id == 3 and f.series_id == s["id"]


def test_a_push_that_reconnects_stays_one_feed(box):
    make_study(box)
    k = standing_key(box)
    w = box.app.state.streambox
    box.app.state.live = [f"in/k{k['id']}"]
    w.tick(T0)
    box.app.state.live = []
    w.tick(T0 + timedelta(seconds=20))  # a blip, inside the grace period
    box.app.state.live = [f"in/k{k['id']}"]
    w.tick(T0 + timedelta(seconds=30))
    with box.app.state.session_factory() as db:
        assert len(db.scalars(select(StreamboxFeed)).all()) == 1
    assert box.get("/api/streambox").json()["receiving"]


def test_a_feed_with_nothing_recorded_fails_honestly(box):
    make_study(box)
    k = standing_key(box)
    w = box.app.state.streambox
    box.app.state.live = [f"in/k{k['id']}"]
    w.tick(T0)
    box.app.state.live = []
    w.tick(T0 + timedelta(seconds=120))
    w.wait()
    with box.app.state.session_factory() as db:
        f = db.scalars(select(StreamboxFeed)).one()
        assert f.status == "failed" and "recorded nothing" in f.note
        assert db.scalars(select(AuditEvent).where(AuditEvent.action == "streambox.failed")).one()


# ---- missed weeks ---------------------------------------------------------------------------------------

def test_a_missed_feed_is_said_once_and_the_empty_week_can_take_an_earlier_recording(box, short_video):
    s = make_study(box)
    w = box.app.state.streambox
    w.tick(T0 + timedelta(minutes=5))  # too early to say
    with box.app.state.session_factory() as db:
        assert not db.scalars(select(AuditEvent).where(AuditEvent.action == "streambox.missed")).all()
    w.tick(T0 + timedelta(minutes=15))
    w.tick(T0 + timedelta(minutes=20))
    with box.app.state.session_factory() as db:
        ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "streambox.missed")).one()
        (kind, title, _), _ = alerts.derive(db, ev)
        assert kind == "problem" and title == "No feed arrived: Wednesday Bible Study"
    missed = box.get("/api/streambox").json()["missed"]
    assert len(missed) == 1 and missed[0]["slot"]["id"] == 1 and missed[0]["empty"]["id"] == 2
    old = box.post("/api/content", json={"kind": "broadcast", "title": "Old study", "body": "Join.",
                                         "media_id": add_recording(box, short_video, "Old study")}).json()
    assert box.post("/api/streambox/slots/2/earlier", json={"content_id": old["id"]}).status_code == 201


def test_the_earlier_recording_becomes_a_new_unapproved_draft(box, short_video):
    s = make_study(box, cadence="week1")
    far = datetime.now(timezone.utc) + timedelta(days=9)
    with box.app.state.session_factory() as db:
        sc = Scope(db, 1)
        x = sc.add(Slot(series_id=s["id"], scheduled_at=far))
        db.commit()
        slot_id = x.id
    media = add_recording(box, short_video, "Old study")
    old = box.post("/api/content", json={"kind": "broadcast", "title": "Old study", "body": "Join.", "media_id": media}).json()
    r = box.post(f"/api/streambox/slots/{slot_id}/earlier", json={"content_id": old["id"]})
    assert r.status_code == 201, r.text
    with box.app.state.session_factory() as db:
        c = db.get(ContentItem, r.json()["content_id"])
        assert c.media_id == media and c.series_id == s["id"] and c.id != old["id"]
        assert db.scalars(select(Approval).where(Approval.revision_id.in_(select(Revision.id).where(Revision.content_id == c.id)))).first() is None
    assert box.post(f"/api/streambox/slots/{slot_id}/earlier", json={"content_id": 9999}).status_code == 422


def test_the_card_says_where_the_next_feed_goes(box):
    make_study(box)
    card = box.get("/api/streambox").json()
    assert card["enabled"] is True and card["schedules"][0]["recording_cadence"] == "week1"
    assert card["next"] is None or card["next"]["series"] == "Wednesday Bible Study"


def test_off_by_default_and_checked(owner):
    r = owner.post("/api/series", json={"name": "x", "weekday": 1, "time": "10:00", "recording_cadence": "sometimes"})
    assert r.status_code == 422
    s = owner.post("/api/series", json={"name": "x", "weekday": 1, "time": "10:00"}).json()
    assert s["recording_cadence"] == "off"
    assert owner.get("/api/streambox").json()["enabled"] is False
