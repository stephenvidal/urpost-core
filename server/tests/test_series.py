"""Recurring services: weekly slots, filled only from approved broadcasts a person tagged for the series."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from conftest import PASSWORD, add_person, needs_ffmpeg, add_recording, signed_in
from urpostcore import alerts, series as svc
from urpostcore.models import AuditEvent, Series, Slot, as_utc
from urpostcore.scope import Scope


def channel(c, name="Church", provider="test"):
    r = c.post("/api/channels", json={"provider": provider, "name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def make_series(c, **over):
    body = {"name": "Saturday service", "weekday": 5, "time": "11:00", "destinations": [channel(c)], "privacy": "unlisted"} | over
    r = c.post("/api/series", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def broadcast(c, video, title, series_id=None, approve=True):
    media = add_recording(c, video, title)
    item = c.post("/api/content", json={"kind": "broadcast", "title": title, "body": "Join us.", "media_id": media,
                                        "series_id": series_id}).json()
    if approve:
        assert c.post(f"/api/content/{item['id']}/revisions/1/approve").status_code == 200
    return item["id"]


def run(c, now=None):
    """The clock's pass, for the signed-in organization."""
    with c.app.state.session_factory() as db:
        svc.tick_org(Scope(db, 1), c.app.state.broadcaster, now)
        db.commit()


def slots(c):
    return c.get("/api/series").json()[0]["slots"]


def test_occurrences_follow_the_wall_clock_across_the_clock_change():
    tz = ZoneInfo("America/New_York")
    s = Series(weekday=5, time="11:00")
    got = svc.occurrences(s, tz, datetime(2026, 10, 20, 12, 0, tzinfo=timezone.utc), days=28)
    local = [g.astimezone(tz) for g in got]
    assert [(x.weekday(), x.hour, x.minute) for x in local] == [(5, 11, 0)] * 4
    assert [g.hour for g in got] == [15, 15, 16, 16]  # 11:00 is 15:00 UTC in daylight time and 16:00 after Nov 1


def test_a_series_makes_its_coming_weeks(owner):
    s = make_series(owner)
    assert 4 <= len(s["slots"]) <= 5 and all(x["status"] == "open" for x in s["slots"])
    for x in s["slots"]:
        at = datetime.fromisoformat(x["scheduled_at"])
        assert (at.weekday(), at.hour, at.minute) == (5, 11, 0)
    run(owner)
    assert len(slots(owner)) == len(s["slots"])  # running again makes no duplicates


def test_bad_input_is_refused(owner):
    assert owner.post("/api/series", json={"name": "x", "weekday": 7, "time": "11:00"}).status_code == 422
    assert owner.post("/api/series", json={"name": "x", "weekday": 1, "time": "25:00"}).status_code == 422
    assert owner.post("/api/series", json={"name": "x", "weekday": 1, "time": "11:00", "privacy": "secret"}).status_code == 422
    assert owner.post("/api/series", json={"name": "x", "weekday": 1, "time": "11:00", "destinations": [99]}).status_code == 422


def test_only_people_who_schedule_can_make_a_series(owner, app):
    add_person(owner, "viewer@example.org", "viewer")
    viewer = signed_in(app, "viewer@example.org")
    assert viewer.post("/api/series", json={"name": "x", "weekday": 1, "time": "11:00"}).status_code == 403
    assert viewer.get("/api/series").status_code == 200


@needs_ffmpeg
def test_tagged_approved_recordings_fill_the_next_empty_weeks_in_order(live, short_video):
    s = make_series(live)
    first = broadcast(live, short_video, "First sermon", s["id"])
    second = broadcast(live, short_video, "Second sermon", s["id"])
    broadcast(live, short_video, "Untagged sermon")  # approved, but not meant for this service
    run(live)
    got = slots(live)
    assert [x["status"] for x in got[:3]] == ["filled", "filled", "open"]
    assert [x["title"] for x in got[:2]] == ["First sermon", "Second sermon"]
    entry = live.get("/api/calendar").json()[0]
    assert entry["content_id"] == first and entry["live"] is True and entry["scheduled_at"].startswith(got[0]["scheduled_at"][:16])
    assert entry["destinations"] == s["destinations"]
    assert {e["content_id"] for e in live.get("/api/calendar").json()} == {first, second}
    run(live)
    assert len(live.get("/api/calendar").json()) == 2  # nothing is scheduled twice


@needs_ffmpeg
def test_approving_a_tagged_broadcast_fills_a_week_at_once(live, short_video):
    s = make_series(live)
    broadcast(live, short_video, "Sermon", s["id"])  # approved by the helper, with no clock pass after it
    assert [x["status"] for x in slots(live)[:2]] == ["filled", "open"]


@needs_ffmpeg
def test_nothing_unapproved_is_ever_scheduled(live, short_video):
    s = make_series(live)
    pending = broadcast(live, short_video, "Not approved yet", s["id"], approve=False)
    run(live)
    assert live.get("/api/calendar").json() == []
    live.post(f"/api/content/{pending}/revisions/1/approve")
    run(live)
    assert len(live.get("/api/calendar").json()) == 1
    # An edit makes revision 2, which is not approved: a recording that is edited waits for approval again.
    again = broadcast(live, short_video, "Edited later", s["id"], approve=False)
    live.post(f"/api/content/{again}/revisions", json={"body": "changed"})
    live.post(f"/api/content/{again}/revisions/1/approve")  # revision 1 is approved, but revision 2 is the latest
    run(live)
    assert {e["content_id"] for e in live.get("/api/calendar").json()} == {pending}


@needs_ffmpeg
def test_tagging_after_the_fact_and_untagging(live, short_video):
    s = make_series(live)
    cid = broadcast(live, short_video, "Later tag")
    run(live)
    assert live.get("/api/calendar").json() == []
    assert live.put(f"/api/content/{cid}/series", json={"series_id": s["id"]}).status_code == 200
    assert len(live.get("/api/calendar").json()) == 1  # tagging fills at once, without waiting for the clock
    post = live.post("/api/content", json={"kind": "post", "title": "p", "body": "b"}).json()["id"]
    assert live.put(f"/api/content/{post}/series", json={"series_id": s["id"]}).status_code == 422  # only broadcasts
    assert live.put(f"/api/content/{cid}/series", json={"series_id": 999}).status_code == 422


@needs_ffmpeg
def test_a_cancelled_week_stays_skipped_and_its_recording_goes_to_the_next(live, short_video):
    s = make_series(live)
    broadcast(live, short_video, "Only sermon", s["id"])
    run(live)
    eid = live.get("/api/calendar").json()[0]["id"]
    assert live.patch(f"/api/calendar/{eid}", json={"status": "cancelled"}).status_code == 200
    run(live)
    got = slots(live)
    assert got[0]["status"] == "skipped"  # a person cancelled it: never quietly refilled
    assert got[1]["status"] == "filled" and got[1]["title"] == "Only sermon"  # the recording was never aired, so it moves on


@needs_ffmpeg
def test_skip_and_reopen_a_week(live, short_video):
    make_series(live)
    first = slots(live)[0]
    assert live.post(f"/api/series/slots/{first['id']}/skip").json()["status"] == "skipped"
    assert live.post(f"/api/series/slots/{first['id']}/skip").status_code == 409
    broadcast(live, short_video, "Sermon", live.get("/api/series").json()[0]["id"])
    run(live)
    assert [x["status"] for x in slots(live)[:2]] == ["skipped", "filled"]
    assert live.post(f"/api/series/slots/{first['id']}/reopen").json()["status"] == "open"
    assert live.post(f"/api/series/slots/{slots(live)[1]['id']}/skip").status_code == 409  # filled: cancel its entry instead


def test_an_empty_week_warns_once_and_a_missed_one_says_so(owner):
    s = make_series(owner)
    first = datetime.fromisoformat(slots(owner)[0]["scheduled_at"])
    run(owner, first - timedelta(hours=30))
    run(owner, first - timedelta(hours=29))
    with owner.app.state.session_factory() as db:
        events = list(db.scalars(select(AuditEvent).where(AuditEvent.action == "series.needs_recording")))
        assert len(events) == 1
        (kind, title, body), entry = alerts.derive(db, events[0])
        assert kind == "problem" and title.startswith("No recording yet: Saturday service, ")
        assert "does not go live" in body and entry is None
    run(owner, first + timedelta(minutes=1))
    assert slots(owner)[0]["status"] != "open" or first < datetime.now(timezone.utc)
    with owner.app.state.session_factory() as db:
        missed = db.scalars(select(AuditEvent).where(AuditEvent.action == "series.missed")).all()
        assert len(missed) == 1
        (kind, title, _), _ = alerts.derive(db, missed[0])
        assert kind == "problem" and title.startswith("Nothing went live: Saturday service")
        slot = db.scalars(select(Slot).where(Slot.id == int(missed[0].subject))).one()
        assert slot.status == "missed"


def test_changing_the_time_remakes_the_empty_weeks(owner):
    s = make_series(owner)
    owner.patch(f"/api/series/{s['id']}", json={"time": "09:30"})
    times = {datetime.fromisoformat(x["scheduled_at"]).strftime("%H:%M") for x in slots(owner)}
    assert times == {"09:30"}
    assert len(slots(owner)) >= 4


def test_pausing_and_removing(owner):
    s = make_series(owner)
    owner.patch(f"/api/series/{s['id']}", json={"active": False})
    assert {x["status"] for x in slots(owner)} == {"skipped"}
    owner.patch(f"/api/series/{s['id']}", json={"active": True})
    assert "open" in {x["status"] for x in slots(owner)}
    assert owner.delete(f"/api/series/{s['id']}").status_code == 200
    assert owner.get("/api/series").json() == []
    assert owner.patch(f"/api/series/{s['id']}", json={"name": "x"}).status_code == 404
