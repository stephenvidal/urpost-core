from conftest import add_person, signed_in


def test_upload_download_and_hash(owner):
    r = owner.post("/api/library", files={"file": ("../evil name.txt", b"hello")}, data={"title": "Hi", "kind": "document"})
    assert r.status_code == 201
    m = r.json()
    assert m["size"] == 5 and len(m["sha256"]) == 64
    got = owner.get(f"/api/library/{m['id']}/file")
    assert got.content == b"hello"


def _file(owner, name="a.txt"):
    return owner.post("/api/library", files={"file": (name, b"x")}).json()


def test_a_draft_does_not_lock_a_file(owner):
    m = _file(owner)
    owner.post("/api/content", json={"title": "Draft", "body": "b", "media_id": m["id"]})
    assert owner.delete(f"/api/library/{m['id']}").status_code == 200
    assert all(x["id"] != m["id"] for x in owner.get("/api/library").json())  # the name-only row is hidden


def test_scheduled_content_locks_a_file_and_names_it(owner):
    m = _file(owner)
    c = owner.post("/api/content", json={"title": "Sunday post", "body": "b", "media_id": m["id"]}).json()
    owner.post(f"/api/content/{c['id']}/revisions/1/approve")
    e = owner.post("/api/calendar", json={"content_id": c["id"], "rev": 1, "scheduled_at": "2026-12-25T19:30:00-05:00"}).json()
    r = owner.delete(f"/api/library/{m['id']}")
    assert r.status_code == 409
    d = r.json()["detail"]
    assert "Sunday post" in d["message"] and d["blockers"][0]["go"] == {"tab": "content", "open": {"content": c["id"]}}
    assert owner.get(f"/api/library/{m['id']}/locks").json() == d["blockers"]
    # once it is taken off the calendar the file is free again
    assert owner.patch(f"/api/calendar/{e['id']}", json={"status": "cancelled"}).status_code == 200
    assert owner.delete(f"/api/library/{m['id']}").status_code == 200


def test_archived_content_does_not_lock_a_file(owner):
    m = _file(owner)
    c = owner.post("/api/content", json={"title": "Old", "body": "b", "media_id": m["id"]}).json()
    assert owner.post(f"/api/content/{c['id']}/archive").status_code == 200
    assert owner.delete(f"/api/library/{m['id']}").status_code == 200


def test_an_aired_recording_can_be_deleted_and_history_stays(owner):
    from datetime import timedelta

    from urpostcore.models import Broadcast, CalendarEntry, MediaItem, Revision
    from urpostcore.scope import Scope
    from urpostcore.models import now

    m = _file(owner, "service.m4a")
    item = owner.post("/api/content", json={"kind": "broadcast", "title": "Live", "body": "Join us.", "media_id": m["id"]}).json()
    owner.post(f"/api/content/{item['id']}/revisions/1/approve")
    with owner.app.state.session_factory() as db:
        rev = Scope(db, 1).one(Revision, Revision.content_id == item["id"])
        at = now() - timedelta(days=40)
        e = CalendarEntry(org_id=1, content_id=item["id"], revision_id=rev.id, scheduled_at=at, status="published")
        db.add(e)
        db.flush()
        db.add(Broadcast(org_id=1, entry_id=e.id, revision_id=rev.id, media_id=m["id"], publish_at=at, status="completed",
                         started_at=at, ended_at=at + timedelta(hours=1)))
        db.commit()
    assert owner.delete(f"/api/library/{m['id']}").status_code == 200
    with owner.app.state.session_factory() as db:
        row = db.get(MediaItem, m["id"])
        assert row is not None and row.removed_at is not None  # the receipt still points at a named row
        assert db.query(Broadcast).count() == 1
    assert owner.get(f"/api/library/{m['id']}/file").status_code == 404


def test_cannot_schedule_with_a_deleted_file(owner):
    m = _file(owner)
    c = owner.post("/api/content", json={"title": "t", "body": "b", "media_id": m["id"]}).json()
    owner.post(f"/api/content/{c['id']}/revisions/1/approve")
    owner.delete(f"/api/library/{m['id']}")
    r = owner.post("/api/calendar", json={"content_id": c["id"], "rev": 1, "scheduled_at": "2026-12-25T19:30:00-05:00"})
    assert r.status_code == 409 and "deleted" in r.json()["detail"]


def test_the_brand_kit_logo_locks_its_file(owner):
    m = owner.post("/api/library", files={"file": ("logo.png", b"x", "image/png")}, data={"kind": "image"}).json()
    assert owner.put("/api/studio/brand", json={"logo_media_id": m["id"]}).status_code == 200
    r = owner.delete(f"/api/library/{m['id']}")
    assert r.status_code == 409 and "logo" in r.json()["detail"]["message"]


def test_content_cannot_point_at_another_organizations_file(owner, app):
    m = owner.post("/api/library", files={"file": ("a.txt", b"x")}).json()
    from fastapi.testclient import TestClient

    from conftest import PASSWORD

    other = TestClient(app)
    # a second organization on the same install, made directly
    from urpostcore.models import Membership, Organization, User
    from urpostcore.security import hash_password

    with app.state.session_factory() as db:
        org = Organization(slug="other", name="Other")
        user = User(email="x@other.org", password_hash=hash_password(PASSWORD))
        db.add_all([org, user])
        db.flush()
        db.add(Membership(org_id=org.id, user_id=user.id, role="owner"))
        db.commit()
    other = signed_in(app, "x@other.org")
    assert other.get(f"/api/library/{m['id']}").status_code == 404
    assert other.get(f"/api/library/{m['id']}/file").status_code == 404
    assert other.post("/api/content", json={"body": "b", "media_id": m["id"]}).status_code == 422


# ---- uploads in pieces and the upload limit ------------------------------------------------------------------
import hashlib

from urpostcore import uploads


def _send(c, data: bytes, piece: int = 5, **extra):
    u = c.post("/api/library/uploads", json={"filename": "service.mp4", "size": len(data), "kind": "recording",
                                             "content_type": "video/mp4", **extra})
    assert u.status_code == 201, u.text
    uid = u.json()["id"]
    for off in range(0, len(data), piece):
        r = c.put(f"/api/library/uploads/{uid}?offset={off}", content=data[off:off + piece])
        assert r.status_code == 200, r.text
    return uid


def test_a_file_sent_in_pieces_lands_whole(owner):
    data = b"0123456789abcdefghij-pieces"
    uid = _send(owner, data)
    assert owner.get(f"/api/library/uploads/{uid}").json()["received"] == len(data)
    m = owner.post(f"/api/library/uploads/{uid}/finish").json()
    assert m["size"] == len(data) and m["sha256"] == hashlib.sha256(data).hexdigest() and m["kind"] == "recording"
    assert owner.get(f"/api/library/{m['id']}/file").content == data
    assert owner.get(f"/api/library/uploads/{uid}").status_code == 404  # the upload is gone once it is a file


def test_a_piece_for_the_wrong_place_is_refused_with_where_the_server_stopped(owner):
    uid = owner.post("/api/library/uploads", json={"filename": "a.bin", "size": 10}).json()["id"]
    assert owner.put(f"/api/library/uploads/{uid}?offset=0", content=b"01234").status_code == 200
    gap = owner.put(f"/api/library/uploads/{uid}?offset=7", content=b"789")
    assert gap.status_code == 409 and gap.json()["detail"]["received"] == 5
    again = owner.put(f"/api/library/uploads/{uid}?offset=0", content=b"01234")  # an answer that got lost
    assert again.status_code == 409 and again.json()["detail"]["received"] == 5
    assert owner.put(f"/api/library/uploads/{uid}?offset=5", content=b"567890").status_code == 422  # past the end
    assert owner.post(f"/api/library/uploads/{uid}/finish").status_code == 409  # not all here yet
    assert owner.put(f"/api/library/uploads/{uid}?offset=5", content=b"56789").status_code == 200
    assert owner.post(f"/api/library/uploads/{uid}/finish").status_code == 201


def test_a_piece_bigger_than_8_mb_is_refused(owner, monkeypatch):
    monkeypatch.setattr(uploads, "CHUNK", 4)
    uid = owner.post("/api/library/uploads", json={"filename": "a.bin", "size": 10}).json()["id"]
    assert owner.put(f"/api/library/uploads/{uid}?offset=0", content=b"01234").status_code == 413


def test_cancel_removes_the_part_file(owner, app):
    uid = owner.post("/api/library/uploads", json={"filename": "a.bin", "size": 10}).json()["id"]
    owner.put(f"/api/library/uploads/{uid}?offset=0", content=b"01234")
    parts = app.state.settings.media_dir / ".uploads"
    assert any(parts.rglob("*.part"))
    assert owner.delete(f"/api/library/uploads/{uid}").json() == {"ok": True}
    assert not any(parts.rglob("*.part"))


def test_only_the_person_who_started_an_upload_can_add_to_it(owner, app):
    add_person(owner, "c@example.org", "contributor")
    other = signed_in(app, "c@example.org")
    uid = owner.post("/api/library/uploads", json={"filename": "a.bin", "size": 10}).json()["id"]
    assert other.put(f"/api/library/uploads/{uid}?offset=0", content=b"01234").status_code == 404
    assert other.post(f"/api/library/uploads/{uid}/finish").status_code == 404


def test_the_upload_limit_is_set_in_the_app_and_enforced(owner, app):
    limits = owner.get("/api/library/limits").json()
    assert limits["upload_limit_mb"] == 4096 and limits["custom"] is False and limits["chunk_bytes"] == 8 * 2**20
    r = owner.post("/api/library/uploads", json={"filename": "big.mp4", "size": 5000 * 2**20})
    assert r.status_code == 413 and "4 GB" in r.json()["detail"]
    assert owner.put("/api/library/limits", json={"upload_limit_mb": 6144}).json()["upload_limit_mb"] == 6144
    app.state.settings.disk_reserve_mb = 0  # the test machine's free disk shouldn't decide this test
    assert owner.post("/api/library/uploads", json={"filename": "big.mp4", "size": 1}).status_code == 201
    owner.put("/api/library/limits", json={"upload_limit_mb": 1})
    one = owner.post("/api/library", files={"file": ("a.bin", b"x" * (2**20 + 1))})
    assert one.status_code == 413  # the one-request route keeps to the same limit
    back = owner.put("/api/library/limits", json={"upload_limit_mb": None}).json()
    assert back["upload_limit_mb"] == 4096 and back["custom"] is False
    assert owner.put("/api/library/limits", json={"upload_limit_mb": 0}).status_code == 422


def test_only_owners_and_admins_change_the_limit(owner, app):
    add_person(owner, "p@example.org", "producer")
    producer = signed_in(app, "p@example.org")
    assert producer.get("/api/library/limits").status_code == 200
    assert producer.put("/api/library/limits", json={"upload_limit_mb": 10}).status_code == 403


def test_a_file_the_disk_cant_hold_is_refused_before_it_is_sent(owner, app):
    app.state.settings.disk_reserve_mb = 10**9
    r = owner.post("/api/library/uploads", json={"filename": "a.bin", "size": 10})
    assert r.status_code == 507 and "kept free for broadcasts" in r.json()["detail"]


def test_uploads_left_for_a_day_are_given_up(owner, app):
    from datetime import timedelta

    from urpostcore.models import Upload, now

    uid = owner.post("/api/library/uploads", json={"filename": "a.bin", "size": 10}).json()["id"]
    with app.state.session_factory() as db:
        db.get(Upload, uid).updated_at = now() - timedelta(hours=25)
        db.commit()
    owner.post("/api/library/uploads", json={"filename": "b.bin", "size": 10})
    assert owner.get(f"/api/library/uploads/{uid}").status_code == 404


def test_preview_serves_inline_and_supports_seeking(owner):
    m = owner.post("/api/library", files={"file": ("a.mp3", b"0123456789", "audio/mpeg")}).json()
    assert "attachment" in owner.get(f"/api/library/{m['id']}/file").headers["content-disposition"]
    r = owner.get(f"/api/library/{m['id']}/file?inline=true", headers={"Range": "bytes=2-5"})
    assert r.status_code == 206 and r.content == b"2345"
    assert r.headers["content-disposition"].startswith("inline")
