"""Heavy work waits only while a service is on air or about to start, and a queued job always says why it waits.

Found Dec 11, 2026: a transcript sat at "queued" with no reason, because the next day's service was already "primed"
(its platform events are set up 24 hours ahead) and "primed" counted as on air, so heavy work was held all day.
"""

from datetime import timedelta

from test_addons import addon_client, make_token, upload
from test_deploy import NOW, seed
from urpostcore import healthcheck
from urpostcore.models import Broadcast, CalendarEntry, ContentItem, Organization, Revision, now


def _broadcast(app, media_id: int, at, status: str) -> None:
    with app.state.session_factory() as db:
        org = db.query(Organization).first()
        c = ContentItem(org_id=org.id, kind="broadcast", title="Saturday Service")
        db.add(c)
        db.flush()
        rev = Revision(org_id=org.id, content_id=c.id, rev=1, body="x")
        db.add(rev)
        db.flush()
        e = CalendarEntry(org_id=org.id, content_id=c.id, revision_id=rev.id, scheduled_at=at, status="scheduled")
        db.add(e)
        db.flush()
        db.add(Broadcast(org_id=org.id, entry_id=e.id, revision_id=rev.id, media_id=media_id, publish_at=at, status=status))
        db.commit()


def _transcripts(owner, app):
    k = addon_client(app, make_token(owner, scopes=["jobs.work", "media.read", "media.attach"], kinds=("transcribe",),
                                     name="Transcripts")["token"])
    assert k.post("/api/addon/jobs/lease", json={"kinds": ["transcribe"]}).json()["job"] is None  # it checks in
    return k


def test_a_service_primed_a_day_ahead_does_not_hold_a_transcript(owner, app):
    rec = upload(owner)
    k = _transcripts(owner, app)
    _broadcast(app, rec["id"], now() + timedelta(hours=23), "primed")
    job = owner.post("/api/jobs", json={"kind": "transcribe", "subject": {"media_id": rec["id"]}}).json()
    assert job["waiting"] == "Starting in a moment"
    got = k.post("/api/addon/jobs/lease", json={"kinds": ["transcribe"]}).json()["job"]
    assert got and got["id"] == job["id"]


def test_heavy_work_waits_for_a_service_inside_twenty_minutes_and_says_so(owner, app):
    rec = upload(owner)
    k = _transcripts(owner, app)
    _broadcast(app, rec["id"], now() + timedelta(minutes=10), "primed")
    job = owner.post("/api/jobs", json={"kind": "transcribe", "subject": {"media_id": rec["id"]}}).json()
    assert k.post("/api/addon/jobs/lease", json={"kinds": ["transcribe"]}).json()["job"] is None
    row = next(j for j in owner.get("/api/jobs").json() if j["id"] == job["id"])
    assert row["waiting"].startswith("Waiting for the service at ") and "to finish" in row["waiting"]


def test_waiting_says_when_no_addon_has_asked_for_work(owner, app):
    rec = upload(owner)
    make_token(owner, scopes=["jobs.work"], kinds=("transcribe",), name="Transcripts")  # turned on, never ran
    job = owner.post("/api/jobs", json={"kind": "transcribe", "subject": {"media_id": rec["id"]}}).json()
    assert "hasn't started yet" in job["waiting"]


def test_deploy_still_waits_for_a_primed_service_inside_its_window(app):
    with app.state.session_factory() as db:
        org, media, content, rev = seed(db)
        e = CalendarEntry(org_id=org.id, content_id=content.id, revision_id=rev.id, scheduled_at=NOW + timedelta(hours=20),
                          status="publishing")  # not "scheduled", so only the broadcast row can hold the deploy
        db.add(e)
        db.flush()
        db.add(Broadcast(org_id=org.id, entry_id=e.id, revision_id=rev.id, media_id=media.id, publish_at=NOW + timedelta(hours=20),
                         status="primed"))
        db.flush()
        assert healthcheck.quiet_reason(db, NOW, 120) is None  # a day out: deploys may go ahead
        assert "primed" in healthcheck.quiet_reason(db, NOW, 24 * 60)


def test_an_admin_can_start_held_work_now_and_a_producer_cannot(owner, app):
    """Stephen, Dec 11 2026: anything held by the app's own rules can be forced to go on, by an admin only."""
    from conftest import add_person, signed_in

    rec = upload(owner)
    k = _transcripts(owner, app)
    _broadcast(app, rec["id"], now() + timedelta(minutes=10), "primed")
    job = owner.post("/api/jobs", json={"kind": "transcribe", "subject": {"media_id": rec["id"]}}).json()
    assert job["held"] is True and job["forced"] is False
    add_person(owner, "producer@example.org", "producer")
    producer = signed_in(app, "producer@example.org")
    assert producer.post(f"/api/jobs/{job['id']}/force").status_code == 403
    r = owner.post(f"/api/jobs/{job['id']}/force")
    assert r.status_code == 200 and r.json()["forced"] is True and r.json()["held"] is False
    assert "Started now by an admin" in r.json()["waiting"]
    got = k.post("/api/addon/jobs/lease", json={"kinds": ["transcribe"]}).json()["job"]
    assert got and got["id"] == job["id"]  # past the service hold
    assert owner.post(f"/api/jobs/{job['id']}/force").status_code == 409  # no longer waiting


def test_starting_now_skips_the_wait_before_a_retry_but_not_a_missing_addon(owner, app):
    from urpostcore.models import Job

    rec = upload(owner)
    make_token(owner, scopes=["jobs.work"], kinds=("transcribe",), name="Transcripts")  # never ran
    job = owner.post("/api/jobs", json={"kind": "transcribe", "subject": {"media_id": rec["id"]}}).json()
    assert job["held"] is False
    assert owner.post(f"/api/jobs/{job['id']}/force").status_code == 409  # forcing can't start an add-on
    with app.state.session_factory() as db:
        j = db.get(Job, job["id"])
        j.not_before = now() + timedelta(minutes=5)
        db.commit()
    row = next(x for x in owner.get("/api/jobs").json() if x["id"] == job["id"])
    assert row["held"] is True and row["waiting"].startswith("Waiting until ")
    r = owner.post(f"/api/jobs/{job['id']}/force")
    assert r.status_code == 200 and r.json()["not_before"] is None
