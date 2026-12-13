"""Scheduling words before a recording exists, from the first keystroke to the approved service."""

from datetime import datetime, timedelta, timezone

from conftest import add_person, add_recording, needs_ffmpeg, signed_in
from test_series import broadcast, make_series, slots
from test_streambox import T0, box, make_study, push, standing_key
from urpostcore import postplan
from urpostcore.models import AuditEvent, Organization, Slot
from urpostcore.scope import Scope


def save(client, slot, **fields):
    return client.patch(f"/api/series/slots/{slot['id']}/details", json={"expected_key": slot["details_key"], **fields})


def use(client, slot, cid, rev, apply=False):
    return client.post(f"/api/series/slots/{slot['id']}/use",
                       json={"content_id": cid, "expected_rev": rev, "expected_key": slot["details_key"], "apply_details": apply})


def test_prepare_one_date_then_clear_one_field_and_follow_new_defaults(owner):
    s = make_series(owner, default_title="Service on {date}", default_description="Join us on {date}.")
    a, b = s["slots"][:2]
    assert "{date}" not in a["default_title"] and a["default_title"] != b["default_title"]
    first = save(owner, a, title="  The light  ", description="First line.\n\nSecond line. ").json()
    assert first["default_title"] == first["prefill_title"] == "The light"
    assert first["description"] == "First line.\n\nSecond line."
    assert first["schedule_description"] == a["description"]
    assert slots(owner)[1] == b
    assert owner.get("/api/calendar").json() == owner.get("/api/content").json() == []
    assert save(owner, a, title="Stale browser").status_code == 409
    reset = save(owner, first, title=" ").json()
    assert reset["prefill_title"] is None and reset["default_title"] == a["default_title"]
    assert reset["description"] == first["description"]
    owner.patch(f"/api/series/{s['id']}", json={"default_title": "Weekly", "default_description": "New weekly text"})
    assert save(owner, reset, description=None).status_code == 409
    a, b = slots(owner)[:2]
    assert a["default_title"] == "Weekly" and a["description"] == first["description"]
    assert b["description"] == "New weekly text"
    assert save(owner, a, description=None).json()["description"] == "New weekly text"
    with owner.app.state.session_factory() as db:
        changes = Scope(db, 1).all(AuditEvent, AuditEvent.action == "series.slot_details")
        assert len(changes) == 3 and "First line" not in str(changes[0].detail)


def test_schedulers_only_open_future_own_dates(owner, app):
    s = make_series(owner)
    slot = s["slots"][0]
    for role, code in [("producer", 200), ("contributor", 403), ("reviewer", 403), ("viewer", 403)]:
        add_person(owner, f"{role}@example.org", role)
        person = signed_in(app, f"{role}@example.org")
        assert save(person, slot, title="Special").status_code == code
    x = slots(owner)[0]
    assert save(owner, x, title="x" * 101).status_code == 422
    assert save(owner, x, description="x" * 5001).status_code == 422
    assert save(owner, x, title="First\nSecond").status_code == 422
    assert owner.post(f"/api/series/slots/{x['id']}/skip").status_code == 200
    assert save(owner, x, title="New").status_code == 409
    assert owner.post(f"/api/series/slots/{x['id']}/reopen").json()["default_title"] == "Special"
    with app.state.session_factory() as db:
        two = Organization(name="Other", slug="other")
        db.add(two)
        db.flush()
        other = Scope(db, two.id).add(Slot(series_id=s["id"], scheduled_at=datetime.now(timezone.utc) + timedelta(hours=8)))
        expired = Scope(db, 1).add(Slot(series_id=s["id"], scheduled_at=datetime.now(timezone.utc) - timedelta(hours=8)))
        db.commit()
    assert save(owner, dict(x, id=other.id), title="Other").status_code == 404
    assert save(owner, dict(x, id=expired.id), title="Late").status_code == 409


def test_reschedule_or_pause_does_not_drop_planned_words(owner):
    s = make_series(owner)
    x = save(owner, s["slots"][1], title="A prepared week").json()
    for patch in [{"time": "14:30"}, {"active": False}, {"active": True}]:
        rows = owner.patch(f"/api/series/{s['id']}", json=patch).json()["slots"]
        kept = next(r for r in rows if r["id"] == x["id"])
        assert kept["scheduled_at"][11:16] == "14:30" and kept["default_title"] == "A prepared week"
        assert kept["scheduled_at"][:10] == x["scheduled_at"][:10]
    assert save(owner, x, description="Stale after move").status_code == 409


@needs_ffmpeg
def test_upload_uses_prepared_words_and_keeps_the_approved_title_for_reminders(live, short_video):
    s = make_series(live, default_title="Every week", default_speaker="Ana")
    slot = save(live, s["slots"][0], title="New beginnings", description="A shared meal.").json()
    media = add_recording(live, short_video)
    data = {"media_id": media, "slot_id": slot["id"], "expected_key": slot["details_key"]}
    assert live.post("/api/content/from-media", json=dict(data, expected_key="stale")).status_code == 409
    draft = live.post("/api/content/from-media", json=data).json()
    assert draft["latest_approved_rev"] is None and draft["title"] == "New beginnings"
    assert draft["revisions"][0]["body"] == "A shared meal." and draft["revisions"][0]["data"]["speaker"] == "Ana"
    assert save(live, slots(live)[0], title="Too late").status_code == 409
    with live.app.state.session_factory() as db:
        assert postplan.next_service(Scope(db, 1), s["id"])["name"] == "New beginnings"
    url = f"/api/content/{draft['id']}/revisions"
    live.post(url, json={"body": "Join us.", "title": "Approved words"})
    assert live.post(url + "/2/approve").status_code == 200
    live.post(url, json={"body": "Other", "title": "Unapproved edit"})
    assert slots(live)[0]["title"] == "Approved words"
    with live.app.state.session_factory() as db:
        assert postplan.next_service(Scope(db, 1), s["id"])["name"] == "Approved words"
    assert save(live, slots(live)[0], description="Too late").status_code == 409


@needs_ffmpeg
def test_existing_video_only_changes_with_explicit_choice_and_needs_new_approval(live, short_video):
    x, y = make_series(live)["slots"][:2]
    x = save(live, x, title="Sunday").json()
    cid = broadcast(live, short_video, "Existing")
    assert use(live, x, cid, 2, True).status_code == 409
    assert use(live, x, cid, 1, True).json()["status"] == "open"
    draft = live.get(f"/api/content/{cid}").json()
    assert draft["latest_approved_rev"] == 1 and draft["latest_rev"] == 2
    assert [r["title"] for r in draft["revisions"]] == ["Existing", "Sunday"]
    assert draft["revisions"][1]["body"] == "Join us."
    assert live.get("/api/calendar").json() == []
    assert live.post(f"/api/content/{cid}/revisions/2/approve").status_code == 200
    assert slots(live)[0]["status"] == "filled"
    y = save(live, y, title="Do not replace").json()
    second = broadcast(live, short_video, "Keep me")
    assert use(live, y, second, 1).json()["title"] == "Keep me"
    assert live.get(f"/api/content/{second}").json()["latest_rev"] == 1


@needs_ffmpeg
def test_streambox_uses_the_air_dates_words_not_the_recording_date(box, tmp_path, short_video):
    make_study(box, cadence="week2")
    target = next(x for x in slots(box) if datetime.fromisoformat(x["scheduled_at"]) == T0 + timedelta(weeks=2))
    assert save(box, target, title="With patience", description="Two weeks later.").status_code == 200
    push(box, standing_key(box)["id"], T0 + timedelta(minutes=5), tmp_path, short_video)
    c, = box.get("/api/content").json()
    assert c["title"] == "With patience" and c["revisions"][0]["body"] == "Two weeks later."
    assert c["airs"]["slot_id"] == target["id"] and c["latest_approved_rev"] is None
    assert box.get("/api/calendar").json() == []


@needs_ffmpeg
def test_simultaneous_first_views_share_one_service(live, short_video, monkeypatch):
    """The first view of a newly uploaded service may arrive from two browser tabs at the same time."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from fastapi.testclient import TestClient
    from urpostcore.models import Service

    cid = broadcast(live, short_video, "First view", approve=False)
    with live.app.state.session_factory() as db:
        assert not Scope(db, 1).all(Service, Service.content_id == cid)
    other = TestClient(live.app)
    other.cookies.update(live.cookies)
    wait_for_both = Barrier(2)
    first_read = Scope.one
    seen = set()

    def concurrent(scope, model, *where):
        row = first_read(scope, model, *where)
        if model is Service and row is None and id(scope) not in seen:
            seen.add(id(scope))
            wait_for_both.wait(timeout=10)
        return row

    monkeypatch.setattr(Scope, "one", concurrent)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda c: c.get(f"/api/services/{cid}"), [live, other]))
    assert all(r.status_code == 200 for r in results)
    assert results[0].json() == results[1].json()
    with live.app.state.session_factory() as db:
        assert len(Scope(db, 1).all(Service, Service.content_id == cid)) == 1
