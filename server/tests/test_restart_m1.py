"""Restart M1: schedule types, one-date schedules, Admin-only approval and the Recently removed bin."""

from datetime import datetime, timedelta, timezone

from conftest import add_person, signed_in
from test_series import channel, make_series


def test_a_schedule_has_a_type_and_defaults(owner):
    s = make_series(owner, kind="study", default_title="Midweek Bible Study", default_speaker="Pastor A",
                    default_description="Join us on {date}.")
    assert s["kind"] == "study" and s["default_title"] == "Midweek Bible Study" and s["one_date"] is None
    slot = s["slots"][0]
    assert slot["speaker"] == "Pastor A" and "{date}" not in slot["description"] and "Join us on " in slot["description"]
    assert owner.post("/api/series", json={"name": "x", "weekday": 1, "time": "11:00", "kind": "party"}).status_code == 422
    r = owner.patch(f"/api/series/{s['id']}", json={"kind": "special", "default_speaker": None})
    assert r.json()["kind"] == "special" and r.json()["default_speaker"] is None


def test_a_one_date_schedule_makes_one_slot(owner):
    day = (datetime.now(timezone.utc) + timedelta(days=60)).date()
    s = make_series(owner, kind="special", name="Christmas Eve", one_date=day.isoformat(), weekday=0)
    assert len(s["slots"]) == 1 and s["weekday"] == day.weekday()
    assert datetime.fromisoformat(s["slots"][0]["scheduled_at"]).astimezone().date() in (day, day + timedelta(days=1))
    assert owner.post("/api/series", json={"name": "x", "weekday": 1, "time": "11:00", "one_date": "2026-13-45"}).status_code == 422


def test_only_an_admin_approves(owner, app):
    add_person(owner, "prod@example.org", "producer")
    item = owner.post("/api/content", json={"title": "Post", "body": "Hello"}).json()
    producer = signed_in(app, "prod@example.org")
    assert producer.post(f"/api/content/{item['id']}/revisions/1/approve").status_code == 403
    assert owner.post(f"/api/content/{item['id']}/revisions/1/approve").status_code == 200


def test_removed_schedules_and_content_can_be_restored(owner):
    s = make_series(owner)
    assert owner.delete(f"/api/series/{s['id']}").status_code == 200
    assert owner.get("/api/series").json() == []
    bin_ = owner.get("/api/bin").json()
    assert [(b["kind"], b["id"]) for b in bin_] == [("schedule", s["id"])]
    assert owner.post(f"/api/bin/schedule/{s['id']}/restore").status_code == 200
    back = owner.get("/api/series").json()
    assert back[0]["id"] == s["id"] and back[0]["active"] and back[0]["slots"] and owner.get("/api/bin").json() == []

    item = owner.post("/api/content", json={"title": "Old post", "body": "x"}).json()
    assert owner.post(f"/api/content/{item['id']}/archive").status_code == 200
    assert [b["kind"] for b in owner.get("/api/bin").json()] == ["content"]
    assert owner.post(f"/api/bin/content/{item['id']}/restore").status_code == 200
    assert owner.post(f"/api/bin/content/{item['id']}/restore").status_code == 404
