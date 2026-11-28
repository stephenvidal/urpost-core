"""Post plans: a schedule says what to draft after a service airs; drafts get a suggested day, never approval."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from conftest import add_person, signed_in
from test_addons import addon_client, make_token, upload
from urpostcore import postplan
from urpostcore.models import AuditEvent, Broadcast, CalendarEntry, ContentItem, Job, MediaItem, Revision, as_utc
from urpostcore.scope import Scope


def a_series(owner, **over):
    ch = owner.post("/api/channels", json={"provider": "test", "name": "Church"}).json()["id"]
    r = owner.post("/api/series", json={"name": "Saturday service", "weekday": 5, "time": "11:00", "destinations": [ch]} | over)
    assert r.status_code == 201, r.text
    return r.json(), ch


PLAN = lambda ch: {"enabled": True, "lines": [
    {"purpose": "clip", "weekday": 6, "time": "12:00", "channels": [ch]},
    {"purpose": "clip", "weekday": 0, "time": "18:30", "channels": [ch]},
    {"purpose": "notes", "weekday": 2, "time": "09:00", "channels": []},
]}


def aired(app, owner, series_id, ended=None):
    """A finished broadcast of a recording tagged for the series."""
    media = upload(owner)["id"]
    with app.state.session_factory() as db:
        sc = Scope(db, 1)
        ended = ended or datetime(2026, 11, 28, 17, 0, tzinfo=timezone.utc)  # Saturday 12:00 in New York
        c = sc.add(ContentItem(kind="broadcast", title="Sunday", media_id=media, series_id=series_id))
        r = sc.add(Revision(content_id=c.id, rev=1, body="x"))
        e = sc.add(CalendarEntry(content_id=c.id, revision_id=r.id, scheduled_at=ended - timedelta(hours=1), status="published"))  # it aired
        b = sc.add(Broadcast(entry_id=e.id, revision_id=r.id, media_id=media, publish_at=e.scheduled_at, status="completed",
                             started_at=ended - timedelta(hours=1), ended_at=ended))
        db.commit()
        return b.id, media


def test_plan_is_saved_checked_and_can_be_cleared(owner):
    s, ch = a_series(owner)
    r = owner.put(f"/api/series/{s['id']}/post-plan", json=PLAN(ch))
    assert r.status_code == 200 and len(r.json()["post_plan"]["lines"]) == 3
    assert owner.get("/api/series").json()[0]["post_plan"]["enabled"] is True
    bad = [{"purpose": "poem", "weekday": 1, "time": "10:00"}, {"purpose": "clip", "weekday": 9, "time": "10:00"},
           {"purpose": "clip", "weekday": 1, "time": "25:00"}, {"purpose": "clip", "weekday": 1, "time": "10:00", "channels": [999]}]
    for line in bad:
        assert owner.put(f"/api/series/{s['id']}/post-plan", json={"lines": [line]}).status_code == 422
    assert owner.put(f"/api/series/{s['id']}/post-plan", json={"lines": []}).json()["post_plan"] is None


def test_only_schedule_editors_change_a_plan(owner):
    s, ch = a_series(owner)
    add_person(owner, "v@example.org", "viewer")
    v = signed_in(owner.app, "v@example.org")
    assert v.put(f"/api/series/{s['id']}/post-plan", json=PLAN(ch)).status_code == 403


def test_next_at_is_the_wall_clock_in_the_organization_zone():
    tz = ZoneInfo("America/New_York")
    got = postplan.next_at(datetime(2026, 11, 28, 17, 0, tzinfo=timezone.utc), 6, "12:00", tz)
    assert got.astimezone(tz).weekday() == 6 and got.astimezone(tz).hour == 12 and got > datetime(2026, 11, 28, 17, 0, tzinfo=timezone.utc)
    same_day_later = postplan.next_at(datetime(2026, 11, 28, 17, 0, tzinfo=timezone.utc), 5, "13:00", tz)
    assert same_day_later.astimezone(tz).day == 28


def test_an_aired_service_asks_for_a_transcript_then_drafts_then_suggests(app, owner):
    s, ch = a_series(owner)
    owner.put(f"/api/series/{s['id']}/post-plan", json=PLAN(ch))
    t = make_token(owner, kinds=("transcribe", "draft"))
    bid, media = aired(app, owner, s["id"])
    with app.state.session_factory() as db:
        postplan.on_broadcast_ended(Scope(db, 1), db.get(Broadcast, bid))
        postplan.on_broadcast_ended(Scope(db, 1), db.get(Broadcast, bid))  # once only
        db.commit()
        jobs = db.query(Job).all()
        assert [j.kind for j in jobs] == ["transcribe"] and jobs[0].payload["plan_broadcast_id"] == bid
    w = addon_client(app, t["token"])
    job = w.post("/api/addon/jobs/lease", json={"kinds": ["transcribe"]}).json()["job"]
    w.post("/api/addon/media/%d/derived" % media, params={"filename": "transcript.json", "kind": "document"}, content=b"{}",
           headers={"content-type": "application/json"})
    with app.state.session_factory() as db:
        tid = db.query(MediaItem).filter(MediaItem.filename == "transcript.json").one().id
    assert w.post(f"/api/addon/jobs/{job['id']}/complete", json={"result": {"transcript_media_id": tid, "segments": 5}}).status_code == 200
    with app.state.session_factory() as db:
        d = db.query(Job).filter(Job.kind == "draft").one()
        assert d.payload["parts"] == ["clips", "post"] and d.payload["transcript_media_id"] == tid
        assert d.payload["service_date"] == "November 28, 2026"
    job = w.post("/api/addon/jobs/lease", json={"kinds": ["draft"]}).json()["job"]
    ids = []
    for part in ("clip", "clip", "clip", "article"):
        r = w.post("/api/addon/drafts", json={"title": part, "body": "words", "data": {"ai": {"part": part}}})
        ids.append(r.json()["content_id"])
    assert w.post(f"/api/addon/jobs/{job['id']}/complete", json={"result": {"content_ids": ids}}).status_code == 200
    tz = ZoneInfo(owner.get("/api/auth/me").json()["org"]["timezone"])  # lines are wall-clock times in the organization's zone
    plans = [owner.get(f"/api/content/{i}").json()["plan"] for i in ids]
    assert plans[2] is None  # a third clip has no line: no suggestion
    assert [p["purpose"] for p in plans[:2] + plans[3:]] == ["clip", "clip", "notes"]
    local = [as_utc(datetime.fromisoformat(p["at"])).astimezone(tz) for p in plans[:2] + plans[3:]]
    assert [(x.weekday(), x.hour, x.minute) for x in local] == [(6, 12, 0), (0, 18, 30), (2, 9, 0)]
    assert plans[0]["channels"] == [ch]
    for i in ids:  # drafts only: nothing approved, nothing scheduled
        assert owner.get(f"/api/content/{i}").json()["latest_approved_rev"] is None
    with app.state.session_factory() as db:
        assert db.query(CalendarEntry).count() == 1  # only the service's own


def test_no_plan_or_a_paused_plan_does_nothing(app, owner):
    s, ch = a_series(owner)
    make_token(owner, kinds=("transcribe", "draft"))
    bid, _ = aired(app, owner, s["id"])
    with app.state.session_factory() as db:
        postplan.on_broadcast_ended(Scope(db, 1), db.get(Broadcast, bid))
        assert db.query(Job).count() == 0
    owner.put(f"/api/series/{s['id']}/post-plan", json={**PLAN(ch), "enabled": False})
    with app.state.session_factory() as db:
        postplan.on_broadcast_ended(Scope(db, 1), db.get(Broadcast, bid))
        assert db.query(Job).count() == 0


def test_without_an_addon_nothing_is_queued_and_a_person_is_told(app, owner):
    s, ch = a_series(owner)
    owner.put(f"/api/series/{s['id']}/post-plan", json=PLAN(ch))
    bid, _ = aired(app, owner, s["id"])
    with app.state.session_factory() as db:
        postplan.on_broadcast_ended(Scope(db, 1), db.get(Broadcast, bid))
        db.commit()
        assert db.query(Job).count() == 0
        assert db.query(AuditEvent).filter(AuditEvent.action == "postplan.waiting").count() == 1


def test_a_person_can_ask_for_posts_from_an_aired_service(app, owner):
    s, ch = a_series(owner)  # no plan on this schedule
    t = make_token(owner, kinds=("transcribe", "draft"))
    bid, media = aired(app, owner, s["id"])
    listed = owner.get("/api/postplan/services").json()
    assert listed and listed[0]["broadcast_id"] == bid and listed[0]["state"] == "none" and listed[0]["plan_lines"] == 0
    assert owner.post("/api/postplan/run", json={"broadcast_id": bid}).status_code == 409  # no plan and no parts named
    assert owner.post("/api/postplan/run", json={"broadcast_id": bid, "parts": ["poems"]}).status_code == 422
    assert owner.post("/api/postplan/run", json={"broadcast_id": bid, "parts": ["clips", "post"]}).status_code == 202
    assert owner.post("/api/postplan/run", json={"broadcast_id": bid, "parts": ["clips"]}).status_code == 409  # already working
    assert owner.get("/api/postplan/services").json()[0]["state"] == "working"
    w = addon_client(app, t["token"])
    job = w.post("/api/addon/jobs/lease", json={"kinds": ["transcribe"]}).json()["job"]
    w.post("/api/addon/media/%d/derived" % media, params={"filename": "transcript.json", "kind": "document"}, content=b"{}",
           headers={"content-type": "application/json"})
    with app.state.session_factory() as db:
        tid = db.query(MediaItem).filter(MediaItem.filename == "transcript.json").one().id
    w.post(f"/api/addon/jobs/{job['id']}/complete", json={"result": {"transcript_media_id": tid, "segments": 3}})
    with app.state.session_factory() as db:
        assert db.query(Job).filter(Job.kind == "draft").one().payload["parts"] == ["clips", "post"]


def test_only_those_who_can_queue_jobs_may_ask(app, owner):
    add_person(owner, "v@example.org", "viewer")
    v = signed_in(app, "v@example.org")
    assert v.post("/api/postplan/run", json={"broadcast_id": 1}).status_code == 403
    assert v.get("/api/postplan/services").status_code == 200
