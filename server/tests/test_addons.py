"""The add-on contract: tokens are scoped, jobs are leased once, add-ons draft but can never approve."""

import sys
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import add_person, setup_org, signed_in
from urpostcore import addons, security
from urpostcore.models import Job, now

sys.path.insert(0, str(Path(__file__).parents[2] / "addons"))
import reference_worker  # noqa: E402


def make_token(owner, scopes=None, kinds=("demo.describe",), name="Demo"):
    scopes = scopes or list(security.ADDON_SCOPES)
    r = owner.post("/api/addons", json={"name": name, "scopes": scopes, "kinds": list(kinds)})
    assert r.status_code == 201, r.text
    return r.json()


def addon_client(app, token: str) -> TestClient:
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


def upload(owner) -> dict:
    r = owner.post("/api/library", files={"file": ("sermon.mp4", b"x" * 10, "video/mp4")}, data={"kind": "recording", "title": "Sermon"})
    assert r.status_code == 201
    return r.json()


def test_no_scope_can_approve():
    assert not [s for s in security.ADDON_SCOPES if "approve" in s]


def test_token_shown_once_and_only_hash_stored(app, owner):
    t = make_token(owner)
    assert t["token"].startswith("upa_")
    assert "token" not in owner.get("/api/addons").json()[0]
    with app.state.session_factory() as db:
        from urpostcore.models import AddonToken
        assert t["token"] not in db.query(AddonToken).one().token_hash


def test_unknown_scope_refused_and_only_admins_manage(app, owner):
    assert owner.post("/api/addons", json={"name": "x", "scopes": ["content.approve"]}).status_code == 422
    add_person(owner, "p@example.org", "producer")
    assert signed_in(app, "p@example.org").post("/api/addons", json={"name": "x", "scopes": []}).status_code == 403


def test_bad_or_revoked_token_is_401_and_missing_scope_403(app, owner):
    assert addon_client(app, "upa_nope").post("/api/addon/jobs/lease", json={}).status_code == 401
    assert TestClient(app).post("/api/addon/jobs/lease", json={}).status_code == 401
    t = make_token(owner, scopes=["media.read"])
    c = addon_client(app, t["token"])
    assert c.post("/api/addon/jobs/lease", json={}).status_code == 403
    owner.delete(f"/api/addons/{t['id']}")
    assert c.get("/api/addon/events").status_code == 401


def test_an_addon_token_cannot_approve_or_use_people_routes(app, owner):
    t = make_token(owner)
    c = addon_client(app, t["token"])
    d = c.post("/api/addon/drafts", json={"title": "T", "body": "hello"}).json()
    assert c.post(f"/api/content/{d['content_id']}/revisions/1/approve").status_code == 401
    assert c.post("/api/content", json={"body": "x"}).status_code == 401
    assert c.get("/api/addons").status_code == 401


def test_addon_drafts_are_marked_and_never_approved(app, owner):
    m = upload(owner)
    c = addon_client(app, make_token(owner)["token"])
    d = c.post("/api/addon/drafts", json={"title": "Recap", "body": "AI words", "media_id": m["id"]}).json()
    assert d["approved"] is False
    rev = owner.get(f"/api/content/{d['content_id']}").json()
    assert rev["latest_approved_rev"] is None and rev["revisions"][0]["author_kind"] == "addon"
    # A second draft is a new revision; the person's approval still binds to the exact one they saw.
    owner.post(f"/api/content/{d['content_id']}/revisions/1/approve")
    d2 = c.post("/api/addon/drafts", json={"body": "better", "content_id": d["content_id"]}).json()
    assert d2["rev"] == 2
    detail = owner.get(f"/api/content/{d['content_id']}").json()
    assert detail["latest_approved_rev"] == 1 and detail["latest_rev"] == 2


def test_job_only_queued_when_an_addon_takes_it(app, owner):
    m = upload(owner)
    body = {"kind": "demo.describe", "subject": {"media_id": m["id"]}}
    assert owner.post("/api/jobs", json=body).status_code == 409
    t = make_token(owner)
    assert owner.post("/api/jobs", json=body).status_code == 201
    owner.delete(f"/api/addons/{t['id']}")
    assert owner.post("/api/jobs", json=body).status_code == 409
    assert owner.post("/api/jobs", json={"kind": "demo.describe", "subject": {"media_id": 999}}).status_code in (409, 422)


def test_lease_is_taken_once_and_only_by_its_owner(app, owner):
    m = upload(owner)
    t1, t2 = make_token(owner, name="A"), make_token(owner, name="B")
    owner.post("/api/jobs", json={"kind": "demo.describe", "subject": {"media_id": m["id"]}})
    a, b = addon_client(app, t1["token"]), addon_client(app, t2["token"])
    job = a.post("/api/addon/jobs/lease", json={}).json()["job"]
    assert job["status"] == "leased" and job["attempts"] == 1
    assert b.post("/api/addon/jobs/lease", json={}).json()["job"] is None
    assert b.post(f"/api/addon/jobs/{job['id']}/complete", json={"result": {}}).status_code == 409
    assert a.post(f"/api/addon/jobs/{job['id']}/heartbeat", json={"progress": 0.4}).status_code == 200
    assert a.post(f"/api/addon/jobs/{job['id']}/complete", json={"result": {"ok": 1}}).status_code == 200
    assert owner.get("/api/jobs").json()[0]["status"] == "succeeded"
    assert a.post(f"/api/addon/jobs/{job['id']}/complete", json={"result": {}}).status_code == 409


def test_token_only_leases_its_own_kinds(app, owner):
    m = upload(owner)
    make_token(owner, kinds=("demo.describe", "other"), name="Both")
    t = make_token(owner, kinds=("other",), name="Other")
    owner.post("/api/jobs", json={"kind": "demo.describe", "subject": {"media_id": m["id"]}})
    assert addon_client(app, t["token"]).post("/api/addon/jobs/lease", json={}).json()["job"] is None


def test_expired_lease_returns_to_queue_then_fails_after_max_attempts(app, owner):
    m = upload(owner)
    c = addon_client(app, make_token(owner)["token"])
    owner.post("/api/jobs", json={"kind": "demo.describe", "subject": {"media_id": m["id"]}})
    def skip_backoff():
        with app.state.session_factory() as db:
            for j in db.query(Job):
                j.not_before = None
            db.commit()

    def expire():
        with app.state.session_factory() as db:
            db.query(Job).one().lease_until = now() - timedelta(seconds=1)
            db.commit()

    for attempt in (1, 2, 3):
        job = c.post("/api/addon/jobs/lease", json={}).json()["job"]
        assert job and job["attempts"] == attempt
        expire()
        assert c.post("/api/addon/jobs/lease", json={}).json()["job"] is None  # this call returns it to the queue
        skip_backoff()
    assert c.post("/api/addon/jobs/lease", json={}).json()["job"] is None
    assert owner.get("/api/jobs").json()[0]["status"] == "failed"
    kinds = [e["kind"] for e in c.get("/api/addon/events").json()["events"]]
    assert "job.failed" in kinds


def test_failed_job_retries_with_backoff(app, owner):
    m = upload(owner)
    c = addon_client(app, make_token(owner)["token"])
    owner.post("/api/jobs", json={"kind": "demo.describe", "subject": {"media_id": m["id"]}})
    job = c.post("/api/addon/jobs/lease", json={}).json()["job"]
    c.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": "boom"})
    assert owner.get("/api/jobs").json()[0]["status"] == "queued"
    assert c.post("/api/addon/jobs/lease", json={}).json()["job"] is None  # waiting out the backoff
    assert addons._backoff(1) == 30 and addons._backoff(10) == 600


def test_media_read_and_derived_files(app, owner):
    m = upload(owner)
    c = addon_client(app, make_token(owner)["token"])
    assert c.get(f"/api/addon/media/{m['id']}").json()["sha256"] == m["sha256"]
    assert c.get(f"/api/addon/media/{m['id']}/file").content == b"x" * 10
    r = c.post(f"/api/addon/media/{m['id']}/derived", params={"filename": "t.txt", "kind": "document"},
               content=b"words", headers={"content-type": "text/plain"})
    assert r.status_code == 201 and r.json()["parent_id"] == m["id"]
    assert c.get(f"/api/addon/media/{r.json()['id']}/file").content == b"words"
    assert c.get("/api/addon/media/9999").status_code == 404


def test_a_big_derived_file_goes_up_in_pieces_and_resumes(app, owner):
    m = upload(owner)
    tok = make_token(owner)
    c = addon_client(app, tok["token"])
    body = bytes(range(256)) * 40  # 10,240 bytes, sent as three pieces
    up = c.post(f"/api/addon/media/{m['id']}/derived/uploads",
                json={"filename": "clip.mp4", "size": len(body), "kind": "clip", "content_type": "video/mp4"}).json()
    url = f"/api/addon/uploads/{up['id']}"
    assert c.put(url, params={"offset": 0}, content=body[:4000]).json()["received"] == 4000
    # A piece for the wrong place is refused with where core stands; the same piece twice changes nothing.
    r = c.put(url, params={"offset": 7000}, content=body[7000:])
    assert r.status_code == 409 and r.json()["detail"]["received"] == 4000
    assert c.get(url).json()["received"] == 4000
    assert c.post(f"{url}/finish").status_code == 409  # not all here yet
    assert c.put(url, params={"offset": 4000}, content=body[4000:8000]).json()["received"] == 8000
    assert c.put(url, params={"offset": 8000}, content=body[8000:]).json()["received"] == len(body)
    done = c.post(f"{url}/finish")
    assert done.status_code == 201 and done.json()["parent_id"] == m["id"]
    assert c.get(f"/api/addon/media/{done.json()['id']}/file").content == body
    assert c.get(f"/api/addon/media/{m['id']}/derived").json()[0]["filename"] == "clip.mp4"
    # Another add-on's key can't touch this upload, and a cancelled one is gone.
    other = addon_client(app, make_token(owner, name="Other")["token"])
    up2 = c.post(f"/api/addon/media/{m['id']}/derived/uploads", json={"filename": "b.bin", "size": 5}).json()
    assert other.get(f"/api/addon/uploads/{up2['id']}").status_code == 404
    assert c.delete(f"/api/addon/uploads/{up2['id']}").status_code == 200
    assert c.get(f"/api/addon/uploads/{up2['id']}").status_code == 404


def test_addons_only_see_their_own_organization(app, owner):
    m = upload(owner)
    from urpostcore import models
    with app.state.session_factory() as db:
        org = models.Organization(slug="two", name="Two")
        db.add(org)
        db.commit()
    c = addon_client(app, make_token(owner)["token"])
    assert c.get(f"/api/addon/media/{m['id']}").status_code == 200
    with app.state.session_factory() as db:
        from urpostcore.models import AddonToken
        db.add(AddonToken(org_id=org.id, name="theirs", token_hash=addons.token_hash("upa_theirs"), scopes=["media.read", "events.read"], kinds=[]))
        db.commit()
    theirs = addon_client(app, "upa_theirs")
    assert theirs.get(f"/api/addon/media/{m['id']}").status_code == 404
    assert theirs.get("/api/addon/events").json()["events"] == []


def test_events_cursor_covers_people_actions(app, owner):
    c = addon_client(app, make_token(owner)["token"])
    m = upload(owner)
    cid = owner.post("/api/content", json={"body": "a"}).json()["id"]
    owner.post(f"/api/content/{cid}/revisions", json={"body": "b"})
    owner.post(f"/api/content/{cid}/revisions/2/approve")
    first = c.get("/api/addon/events").json()
    assert [e["kind"] for e in first["events"]] == ["media.added", "revision.approved", "revision.created"] or \
        {e["kind"] for e in first["events"]} == {"media.added", "revision.created", "revision.approved"}
    assert c.get("/api/addon/events", params={"after": first["next"]}).json()["events"] == []
    owner.post(f"/api/content/{cid}/revisions", json={"body": "c"})
    nxt = c.get("/api/addon/events", params={"after": first["next"]}).json()
    assert [e["kind"] for e in nxt["events"]] == ["revision.created"] and nxt["events"][0]["subject"]["rev"] == 3


def test_reference_worker_end_to_end(app, owner):
    """The shipped example worker, talking only HTTP, makes a draft from a recording and reports done."""
    m = upload(owner)
    t = make_token(owner)
    job = owner.post("/api/jobs", json={"kind": "demo.describe", "subject": {"media_id": m["id"]}}).json()
    client = addon_client(app, t["token"])
    client.base_url = "http://testserver"
    assert reference_worker.work_once(client) is True
    assert reference_worker.work_once(client) is False
    done = [j for j in owner.get("/api/jobs").json() if j["id"] == job["id"]][0]
    assert done["status"] == "succeeded"
    draft = owner.get(f"/api/content/{done['result']['content_id']}").json()
    assert draft["revisions"][0]["author_kind"] == "addon" and "Sermon" in draft["revisions"][0]["body"]
    assert draft["latest_approved_rev"] is None
