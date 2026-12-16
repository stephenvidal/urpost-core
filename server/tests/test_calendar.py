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


def test_a_failed_entry_can_be_marked_reviewed_and_back(owner):
    from urpostcore.models import CalendarEntry, Delivery
    c = owner.post("/api/channels", json={"provider": "test", "name": "T", "token": "t"}).json()["id"]
    item = owner.post("/api/content", json={"title": "Sunday", "body": "b"}).json()
    owner.post(f"/api/content/{item['id']}/revisions/1/approve")
    eid = owner.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": "2026-10-25T19:30:00-04:00", "destinations": [c]}).json()["id"]
    assert owner.post(f"/api/calendar/{eid}/acknowledge", json={}).status_code == 409  # still scheduled
    with owner.app.state.session_factory() as db:
        db.get(CalendarEntry, eid).status = "failed"
        en = db.get(CalendarEntry, eid)
        db.add(Delivery(org_id=en.org_id, entry_id=eid, channel_id=c, revision_id=en.revision_id, status="unknown"))
        db.commit()
    assert owner.post(f"/api/calendar/{eid}/acknowledge", json={}).status_code == 409  # a person must settle unknown first
    with owner.app.state.session_factory() as db:
        for d in db.query(Delivery).filter_by(entry_id=eid):
            d.status = "failed"
        db.commit()
    r = owner.post(f"/api/calendar/{eid}/acknowledge", json={}).json()
    assert r["acknowledged_at"] and r["status"] == "failed"
    assert owner.post(f"/api/calendar/{eid}/acknowledge", json={"undo": True}).json()["acknowledged_at"] is None


def test_withdraw_for_reapproval_is_atomic_and_requires_rescheduling(owner):
    cid = approved(owner)
    url = f"/api/content/{cid}/revisions"
    entry = owner.post("/api/calendar", json={"content_id": cid, "rev": 1, "scheduled_at": "2035-05-01T17:00:00Z"}).json()
    edit = {"body": "new draft", "expected_rev": 1, "withdraw": entry}
    assert owner.post(url, json=edit | {"withdraw": entry | {"scheduled_at": WHEN}}).status_code == 409
    assert owner.post(url, json=edit | {"thumbnail_id": 99999}).status_code in (404, 422)
    assert owner.get("/api/calendar").json()[0]["status"] == "scheduled"
    result = owner.post(url, json=edit)
    assert result.status_code == 201, result.text
    item = result.json()
    assert item["latest_rev"] == 2 and item["latest_approved_rev"] == 1
    assert item["plan"]["at"] == entry["scheduled_at"]
    assert owner.get("/api/calendar").json()[0]["status"] == "cancelled"
    assert owner.post(url + "/2/approve").status_code == 200
    assert owner.get("/api/calendar").json()[0]["status"] == "cancelled"


def test_compose_suggestion_respects_plan_dates_without_booking(owner):
    response = owner.post("/api/content", json={"title": "Reflection", "body": "Review this.", "suggest_time": True,
                                              "plan": {"starts_on": "2035-05-01", "ends_on": "2035-05-03"}})
    assert response.status_code == 201, response.text
    assert response.json()["plan"]["at"].startswith("2035-05-01")
    assert owner.get("/api/calendar").json() == []
