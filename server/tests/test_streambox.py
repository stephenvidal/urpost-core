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
def _last_study() -> datetime:
    """The latest Wednesday 23:30 UTC that has passed. Requests (approve, series edits) settle slots by the real clock,
    so the week after T0 must still be ahead of it: a fixed Dec 2, 2026 broke these tests once Dec 9 had gone by."""
    n = datetime.now(timezone.utc)
    t = (n - timedelta(days=(n.weekday() - 2) % 7)).replace(hour=23, minute=30, second=0, microsecond=0)
    return t if t <= n else t - timedelta(weeks=1)


T0 = _last_study()  # Wednesday evening study starts here
STAMP = T0.strftime("%Y-%m-%d")  # how MediaMTX names its files
LONG = lambda t: f"{t.strftime('%B')} {t.day}, {t.year}"  # noqa: E731  # the date as descriptions write it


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
    d = tmp_path / "rec" / "in" / f"k{key_id}-abc"
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{STAMP}_23-30-00-000000.ts"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(video), "-c", "copy", "-f", "mpegts", str(out)], check=True)
    os.utime(out, (at.timestamp(), at.timestamp()))  # the test's clock is fixed, so the file's age is too
    return out


def push(c, key_id, at, tmp_path, video):
    """The box starts pushing, stops, and the grace period passes."""
    w = c.app.state.streambox
    c.app.state.live = [f"in/k{key_id}-abc"]
    w.tick(at)
    segment(c, key_id, video, tmp_path, at)
    c.app.state.live = []
    w.tick(at + timedelta(seconds=30))
    w.tick(at + timedelta(seconds=120))
    w.wait()


# ---- the MediaMTX gate ----------------------------------------------------------------------------------

def gate(c, path, token=TOKEN, action="publish"):
    return c.post(f"/api/streambox/mtx/auth?t={token}", json={"action": action, "path": path})


def test_only_a_live_key_may_publish(box):
    k = standing_key(box)
    path = f"in/{k['stream_key']}"
    assert gate(box, path).status_code == 200
    assert gate(box, f"in/k{k['id']}-{'0' * 24}").status_code == 401
    assert gate(box, path, token="nope").status_code == 401
    assert gate(box, path, action="read").status_code == 401
    assert gate(box, f"in/k999-{k['secret']}").status_code == 401
    assert box.delete(f"/api/streambox/keys/{k['id']}").status_code == 200
    assert gate(box, path).status_code == 401


def test_the_gate_needs_no_token_but_refuses_anything_that_came_through_a_proxy(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path / "d", publisher=False, streambox_dir=tmp_path / "rec")
    c = setup_org(TestClient(create_app(settings, engine=make_engine(settings))))
    k = standing_key(c)
    body = {"action": "publish", "path": f"in/{k['stream_key']}"}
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
        assert r.author_kind == "streambox" and r.body.startswith(f"Study for {LONG(T0 + timedelta(weeks=1))}")
        assert db.scalars(select(Approval)).first() is None  # nothing is approved by itself
        assert {e.action for e in db.scalars(select(AuditEvent))} >= {"streambox.started", "streambox.recorded", "streambox.ready"}
    card = box.get("/api/streambox").json()
    assert card["feeds"][0]["goes_to"]["slot"]["scheduled_at"].startswith((T0 + timedelta(weeks=1)).strftime("%Y-%m-%d"))
    assert not (tmp_path / "rec" / "in" / f"k{k['id']}-abc" / f"{STAMP}_23-30-00-000000.ts").exists()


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
        # never earlier: the push's own week is not filled (once T0 has passed by the real clock it reads "missed", not "open")
        assert slots[T0].status in ("open", "missed") and slots[T0].entry_id is None and slots[T0 + timedelta(weeks=1)].status == "filled"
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
    assert r["chosen"] and r["goes_to"]["slot"]["scheduled_at"].startswith((T0 + timedelta(weeks=2)).strftime("%Y-%m-%d"))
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
    box.app.state.live = [f"in/k{k['id']}-abc"]
    w.tick(T0 + timedelta(days=30))  # nowhere near any time: the key alone says which date
    with box.app.state.session_factory() as db:
        f = db.scalars(select(StreamboxFeed)).one()
        assert f.matched_slot_id == 3 and f.series_id == s["id"]


def test_a_push_that_reconnects_stays_one_feed(box):
    make_study(box)
    k = standing_key(box)
    w = box.app.state.streambox
    box.app.state.live = [f"in/k{k['id']}-abc"]
    w.tick(T0)
    box.app.state.live = []
    w.tick(T0 + timedelta(seconds=20))  # a blip, inside the grace period
    box.app.state.live = [f"in/k{k['id']}-abc"]
    w.tick(T0 + timedelta(seconds=30))
    with box.app.state.session_factory() as db:
        assert len(db.scalars(select(StreamboxFeed)).all()) == 1
    assert box.get("/api/streambox").json()["receiving"]


def test_a_feed_with_nothing_recorded_fails_honestly(box):
    make_study(box)
    k = standing_key(box)
    w = box.app.state.streambox
    box.app.state.live = [f"in/k{k['id']}-abc"]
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


# ---- the R2 copy ---------------------------------------------------------------------------------------

def test_the_signer_matches_the_published_aws_example():
    from urpostcore.r2 import sign

    h = {"host": "example.amazonaws.com", "x-amz-date": "20150830T123600Z"}
    got = sign("GET", "/", "", h, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "20150830T123600Z",
               "AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", "us-east-1", "service")
    assert got.endswith("Signature=5fa00fa31553b73ebf1942676e86291e8372ff2a2260956d9b8aae1d763fbf31")


class FakeR2:
    """A bucket in memory: records requests, accepts only the right key, answers HEAD with the stored size."""

    def __init__(self):
        import httpx

        self.objects, self.seen = {}, []
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request):
        import httpx

        self.seen.append((request.method, request.url.path, request.headers.get("authorization", "")))
        if "Credential=GOODKEY/" not in request.headers.get("authorization", ""):
            return httpx.Response(403)
        parts = request.url.path.split("/", 2)
        if parts[1] != "church-bucket":
            return httpx.Response(404)
        name = parts[2] if len(parts) > 2 else ""
        if request.method == "PUT":
            self.objects[name] = request.read()
            return httpx.Response(200)
        if request.method == "HEAD" and name:
            return httpx.Response(200, headers={"content-length": str(len(self.objects[name]))}) if name in self.objects else httpx.Response(404)
        return httpx.Response(200)


def save_r2(c, **over):
    body = {"account_id": "a" * 32, "bucket": "church-bucket", "key_id": "GOODKEY", "secret": "s3cret-value"} | over
    return c.put("/api/streambox/r2", json=body)


def test_the_r2_login_is_saved_sealed_and_never_shown(box):
    r = save_r2(box).json()
    assert r["configured"] and r["secret_set"] and r["key_id_tail"] == "DKEY" and "s3cret-value" not in str(r)
    assert "s3cret-value" not in str(box.get("/api/streambox/r2").json())
    again = box.put("/api/streambox/r2", json={"account_id": "a" * 32, "bucket": "church-bucket"}).json()
    assert again["secret_set"] and again["key_id_tail"] == "DKEY"  # blank keeps what is saved
    assert box.put("/api/streambox/r2", json={"account_id": "x", "bucket": "church-bucket"}).status_code == 422
    assert box.delete("/api/streambox/r2").json()["configured"] is False


def test_the_r2_test_says_why_it_failed(box):
    assert box.post("/api/streambox/r2/test").status_code == 409
    fake = FakeR2()
    box.app.state.r2_transport = fake.transport
    save_r2(box, key_id="WRONG")
    r = box.post("/api/streambox/r2/test")
    assert r.status_code == 502 and "refused the access key" in r.json()["detail"]
    save_r2(box, key_id="GOODKEY")
    assert box.post("/api/streambox/r2/test").json() == {"ok": True}
    save_r2(box, bucket="other-bucket")
    assert "not found" in box.post("/api/streambox/r2/test").json()["detail"]


@needs_ffmpeg
def test_a_filed_recording_is_copied_to_r2_and_a_failure_can_be_retried(box, tmp_path, short_video):
    import httpx

    fake = FakeR2()
    save_r2(box)
    box.app.state.streambox.r2_for = lambda db, org: __import__("urpostcore.r2", fromlist=["x"]).client(
        box.app.state.settings, db, box.app.state.box, org, transport=fake.transport)
    make_study(box)
    k = standing_key(box)
    push(box, k["id"], T0 + timedelta(minutes=5), tmp_path, short_video)
    feed = box.get("/api/streambox").json()["feeds"][0]
    assert feed["r2"] == "copied", feed
    with box.app.state.session_factory() as db:
        f = db.scalars(select(StreamboxFeed)).one()
        m = db.get(MediaItem, f.media_id)
        assert fake.objects[f.detail["r2"]["key"]] == (tmp_path / "data" / "media" / "1" / f"{m.id}-streambox-{f.id}.mp4").read_bytes()
    # a refused login: the recording is still filed, the copy says failed, and a retry works once it is fixed
    fake.objects.clear()
    save_r2(box, key_id="BADKEY")
    box.app.state.streambox.r2_for = lambda db, org: __import__("urpostcore.r2", fromlist=["x"]).client(
        box.app.state.settings, db, box.app.state.box, org, transport=fake.transport)
    assert box.post(f"/api/streambox/feeds/{feed['id']}/r2").status_code == 200
    box.app.state.streambox.wait()
    assert box.get("/api/streambox").json()["feeds"][0]["r2"] == "failed"
    save_r2(box, key_id="GOODKEY")
    box.post(f"/api/streambox/feeds/{feed['id']}/r2")
    box.app.state.streambox.wait()
    assert box.get("/api/streambox").json()["feeds"][0]["r2"] == "copied" and fake.objects


# ---- Dec 7, 2026: a feed that broke and came back -------------------------------------------------------------------
@needs_ffmpeg
def test_a_feed_that_broke_says_where_it_skips_and_how_much_is_missing(box, tmp_path, short_video):
    """The Dec 5 Saturday feed reconnected 41 times; each new connection is a new MediaMTX file and the join hid the
    gaps. Now the gaps are measured, kept on the feed and raised as a problem alert."""
    make_study(box)
    k = standing_key(box)
    w = box.app.state.streambox
    at = T0 + timedelta(minutes=5)
    box.app.state.live = [f"in/k{k['id']}-abc"]
    w.tick(at)
    d = tmp_path / "rec" / "in" / f"k{k['id']}-abc"
    d.mkdir(parents=True, exist_ok=True)
    # 5 s from 23:35:00, then the box was gone 13 s, then 5 s more from 23:35:18, then a 1/2 s blip (not a skip)
    for name in (f"{STAMP}_23-35-00-000000.ts", f"{STAMP}_23-35-18-000000.ts", f"{STAMP}_23-35-23-400000.ts"):
        out = d / name
        subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(short_video), "-c", "copy", "-f", "mpegts", str(out)], check=True)
        os.utime(out, (at.timestamp(), at.timestamp()))
    box.app.state.live = []
    w.tick(at + timedelta(seconds=30))
    w.tick(at + timedelta(seconds=120))
    w.wait()
    feed = box.get("/api/streambox").json()["feeds"][0]
    assert feed["status"] == "done", feed["note"]
    assert feed["drops"] == 1 and 12 <= feed["missing_s"] <= 14
    assert len(feed["gaps"]) == 1 and 4.5 <= feed["gaps"][0]["at"] <= 5.5
    assert "broke 1 time" in feed["note"] and "Replace the recording" in feed["note"]
    with box.app.state.session_factory() as db:
        ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "streambox.gaps")).one()
        kind, title, text = alerts.describe_streambox(ev.action, ev.detail or {})[:3]
        assert kind == "problem" and title.startswith("The recording skips") and "about 13 seconds" in text


@needs_ffmpeg
def test_one_unbroken_push_has_no_gaps(box, tmp_path, short_video):
    make_study(box)
    k = standing_key(box)
    push(box, k["id"], T0 + timedelta(minutes=5), tmp_path, short_video)
    feed = box.get("/api/streambox").json()["feeds"][0]
    assert feed["drops"] == 0 and feed["missing_s"] == 0 and feed["note"] is None
