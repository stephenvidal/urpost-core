from conftest import add_person, signed_in

WHEN = "2026-10-25T19:30:00-04:00"


def approved(owner):
    c = owner.post("/api/content", json={"title": "t", "body": "b"}).json()
    owner.post(f"/api/content/{c['id']}/revisions/1/approve")
    return c["id"]


def test_only_approved_revisions_can_be_scheduled(owner):
    c = owner.post("/api/content", json={"title": "t", "body": "b"}).json()
    r = owner.post("/api/calendar", json={"content_id": c["id"], "rev": 1, "scheduled_at": WHEN})
    assert r.status_code == 409
    owner.post(f"/api/content/{c['id']}/revisions/1/approve")
    ch = owner.post("/api/channels", json={"provider": "test", "name": "Test"}).json()
    r = owner.post("/api/calendar", json={"content_id": c["id"], "rev": 1, "scheduled_at": WHEN, "destinations": [ch["id"]]})
    assert r.status_code == 201
    assert r.json()["scheduled_at"] == "2026-10-25T23:30:00+00:00"


def test_edit_does_not_move_what_is_scheduled(owner):
    cid = approved(owner)
    e = owner.post("/api/calendar", json={"content_id": cid, "rev": 1, "scheduled_at": WHEN}).json()
    owner.post(f"/api/content/{cid}/revisions", json={"body": "changed"})
    assert owner.get("/api/calendar").json()[0]["rev"] == 1
    # moving to the new revision needs it approved first
    assert owner.patch(f"/api/calendar/{e['id']}", json={"rev": 2}).status_code == 409
    owner.post(f"/api/content/{cid}/revisions/2/approve")
    assert owner.patch(f"/api/calendar/{e['id']}", json={"rev": 2}).json()["rev"] == 2


def test_time_zone_required_and_cancel_is_final(owner):
    cid = approved(owner)
    bad = owner.post("/api/calendar", json={"content_id": cid, "rev": 1, "scheduled_at": "2026-10-25T19:30:00"})
    assert bad.status_code == 422
    e = owner.post("/api/calendar", json={"content_id": cid, "rev": 1, "scheduled_at": WHEN}).json()
    assert owner.patch(f"/api/calendar/{e['id']}", json={"status": "cancelled"}).json()["status"] == "cancelled"
    assert owner.patch(f"/api/calendar/{e['id']}", json={"scheduled_at": WHEN}).status_code == 409


def test_viewers_see_the_calendar_but_cannot_change_it(owner, app):
    cid = approved(owner)
    add_person(owner, "v@example.org", "viewer")
    owner.post("/api/calendar", json={"content_id": cid, "rev": 1, "scheduled_at": WHEN})
    viewer = signed_in(app, "v@example.org")
    assert len(viewer.get("/api/calendar").json()) == 1
    assert viewer.post("/api/calendar", json={"content_id": cid, "rev": 1, "scheduled_at": WHEN}).status_code == 403


def test_destinations_must_be_this_organizations_channels(owner):
    cid = approved(owner)
    r = owner.post("/api/calendar", json={"content_id": cid, "rev": 1, "scheduled_at": WHEN, "destinations": [999]})
    assert r.status_code == 422
