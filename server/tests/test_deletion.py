"""Delete for good (archived content that never went out), clearing alerts, and the 'waiting for a date' list."""

from conftest import add_person, signed_in
from urpostcore.models import Alert, AuditEvent, ContentItem, Delivery, MediaItem, Revision, StreamboxFeed
from sqlalchemy import select

WHEN = "2026-12-25T19:30:00-04:00"


def post(c, title="Draft", media_id=None):
    return c.post("/api/content", json={"title": title, "body": "words", "media_id": media_id}).json()


def lib(c, name="a.txt"):
    return c.post("/api/library", files={"file": (name, b"hello", "text/plain")}, data={"title": name}).json()


def test_only_archived_content_can_be_deleted_and_only_by_owner_or_admin(app, owner):
    c = post(owner)
    assert owner.delete(f"/api/content/{c['id']}").status_code == 409  # archive first
    owner.post(f"/api/content/{c['id']}/archive")
    add_person(owner, "p@example.org", "producer")
    assert signed_in(app, "p@example.org").delete(f"/api/content/{c['id']}").status_code == 403
    assert owner.delete(f"/api/content/{c['id']}").json()["ok"] is True
    assert owner.get(f"/api/content/{c['id']}").status_code == 404
    assert owner.delete(f"/api/content/{c['id']}").status_code == 404
    with app.state.session_factory() as db:  # the audit trail keeps a line, and the words are gone
        ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "content.delete")).all()
        assert len(ev) == 1 and ev[0].detail["title"] == "Draft"
        assert db.scalars(select(Revision)).all() == []


def test_deleting_removes_its_schedule_entries_and_the_file_only_it_used(app, owner):
    ch = owner.post("/api/channels", json={"provider": "test", "name": "T", "token": "x"}).json()["id"]
    m = lib(owner)
    c = post(owner, media_id=m["id"])
    owner.post(f"/api/content/{c['id']}/revisions/1/approve")
    owner.post("/api/calendar", json={"content_id": c["id"], "rev": 1, "scheduled_at": WHEN, "destinations": [ch]})
    owner.post(f"/api/content/{c['id']}/archive")
    r = owner.delete(f"/api/content/{c['id']}").json()
    assert r["files_removed"] == 1
    assert owner.get("/api/calendar").json() == []
    assert owner.get(f"/api/library/{m['id']}").status_code == 404


def test_a_file_another_post_still_uses_is_kept(owner):
    m = lib(owner)
    a, b = post(owner, "A", m["id"]), post(owner, "B", m["id"])
    owner.post(f"/api/content/{a['id']}/archive")
    r = owner.delete(f"/api/content/{a['id']}").json()
    assert r["files_removed"] == 0 and r["files_kept"] == 1
    assert owner.get(f"/api/library/{m['id']}").status_code == 200


def test_content_with_a_receipt_cannot_be_deleted(app, owner):
    ch = owner.post("/api/channels", json={"provider": "test", "name": "T", "token": "x"}).json()["id"]
    c = post(owner)
    owner.post(f"/api/content/{c['id']}/revisions/1/approve")
    e = owner.post("/api/calendar", json={"content_id": c["id"], "rev": 1, "scheduled_at": WHEN, "destinations": [ch]}).json()
    with app.state.session_factory() as db:  # it was sent once
        db.add(Delivery(org_id=1, entry_id=e["id"], channel_id=ch, revision_id=db.scalars(select(Revision)).first().id, status="sent"))
        db.commit()
    with app.state.session_factory() as db:
        from urpostcore.models import CalendarEntry
        db.get(CalendarEntry, e["id"]).status = "published"
        db.commit()
    assert owner.post(f"/api/content/{c['id']}/archive").status_code == 200
    r = owner.delete(f"/api/content/{c['id']}")
    assert r.status_code == 409 and "receipts" in r.json()["detail"]
    assert owner.get(f"/api/content/{c['id']}").status_code == 200


def _alerts(app, kinds):
    with app.state.session_factory() as db:
        db.add_all([Alert(org_id=1, kind=k, title=f"{k}{i}", delivery={"pending": p}, created_at=at) for i, (k, p, at) in enumerate(kinds)])
        db.commit()


def test_alerts_can_be_dismissed_and_cleared_by_kind_and_age(app, owner):
    from datetime import timedelta
    from urpostcore.models import now
    old, new = now() - timedelta(days=40), now()
    _alerts(app, [("problem", False, old), ("update", False, old), ("update", False, new), ("problem", True, old)])
    ids = {a["title"]: a["id"] for a in owner.get("/api/alerts").json()}
    assert owner.delete(f"/api/alerts/{ids['problem3']}").status_code == 409  # still being sent
    assert owner.delete(f"/api/alerts/{ids['update2']}").json()["removed"] == 1
    assert owner.post("/api/alerts/clear", json={"older_than_days": 30, "kind": "update"}).json()["removed"] == 1
    assert owner.post("/api/alerts/clear", json={}).json()["removed"] == 1  # the old problem; the unsent one stays
    assert [a["title"] for a in owner.get("/api/alerts").json()] == ["problem3"]
    with app.state.session_factory() as db:  # clearing is itself on the audit log, which is never cleared
        assert db.scalars(select(AuditEvent).where(AuditEvent.action == "alerts.clear")).all()


def test_only_owners_and_admins_clear_alerts(app, owner):
    add_person(owner, "p@example.org", "producer")
    p = signed_in(app, "p@example.org")
    assert p.post("/api/alerts/clear", json={}).status_code == 403
    assert p.delete("/api/alerts/1").status_code == 403


def test_the_audit_log_has_no_delete(owner):
    for method in ("delete", "post"):
        assert getattr(owner, method)("/api/activity").status_code in (404, 405)


def test_a_feed_whose_recording_is_gone_is_not_waiting_for_a_date(app, owner):
    m = lib(owner)
    c = post(owner, media_id=m["id"])
    with app.state.session_factory() as db:
        db.add(StreamboxFeed(org_id=1, key_id=1, status="done", media_id=m["id"], content_id=c["id"]))
        db.add(StreamboxFeed(org_id=1, key_id=1, status="failed", note="boom"))
        db.commit()
    feeds = {f["status"]: f for f in owner.get("/api/streambox").json()["feeds"]}
    assert feeds["done"]["waiting"] is True
    owner.post(f"/api/content/{c['id']}/archive")
    assert [f["waiting"] for f in owner.get("/api/streambox").json()["feeds"] if f["status"] == "done"] == [False]
    owner.delete(f"/api/content/{c['id']}")  # deleting frees the recording and takes the feed off the list of waiting
    f = next(f for f in owner.get("/api/streambox").json()["feeds"] if f["status"] == "done")
    assert f["waiting"] is False and f["media_id"] is None
    failed = next(f for f in owner.get("/api/streambox").json()["feeds"] if f["status"] == "failed")
    assert owner.delete(f"/api/streambox/feeds/{failed['id']}").json()["ok"]
    assert owner.delete(f"/api/streambox/feeds/{f['id']}").status_code == 409  # a filed one stays


def test_delete_all_archived_erases_what_can_go_and_keeps_what_went_out(app, owner):
    ch = owner.post("/api/channels", json={"provider": "test", "name": "T", "token": "x"}).json()["id"]
    a, b, sent, live = post(owner, "A"), post(owner, "B"), post(owner, "Sent"), post(owner, "Live")
    owner.post(f"/api/content/{sent['id']}/revisions/1/approve")
    e = owner.post("/api/calendar", json={"content_id": sent["id"], "rev": 1, "scheduled_at": WHEN, "destinations": [ch]}).json()
    with app.state.session_factory() as db:
        from urpostcore.models import CalendarEntry
        db.add(Delivery(org_id=1, entry_id=e["id"], channel_id=ch, revision_id=db.scalars(select(Revision).where(Revision.content_id == sent["id"])).first().id, status="sent"))
        db.get(CalendarEntry, e["id"]).status = "published"
        db.commit()
    for c in (a, b, sent):
        owner.post(f"/api/content/{c['id']}/archive")
    # Not archived: untouched.
    r = owner.post("/api/content/delete-archived")
    assert r.json()["deleted"] == 2 and r.json()["kept"] == 1
    assert owner.get(f"/api/content/{a['id']}").status_code == 404
    assert owner.get(f"/api/content/{sent['id']}").status_code == 200
    assert owner.get(f"/api/content/{live['id']}").status_code == 200
    add_person(owner, "p@example.org", "producer")
    assert signed_in(app, "p@example.org").post("/api/content/delete-archived").status_code == 403
