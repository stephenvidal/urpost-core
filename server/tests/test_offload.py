"""Offloading aired recordings to the NAS: core decides, checks the checksum itself, and brings files back on demand."""

import hashlib
from datetime import timedelta

from fastapi.testclient import TestClient

from urpostcore import offload
from urpostcore.models import Broadcast, CalendarEntry, MediaItem, now
from urpostcore.scope import Scope

DATA = b"a recording " * 5000
SHA = hashlib.sha256(DATA).hexdigest()


def addon_token(owner):
    r = owner.post("/api/addons", json={"name": "NAS", "kinds": ["offload", "restore"],
                                        "scopes": ["jobs.work", "media.read", "media.offload"]})
    assert r.status_code == 201, r.text
    return TestClient(owner.app, headers={"Authorization": f"Bearer {r.json()['token']}"})


def recording(owner, title="Sunday"):
    r = owner.post("/api/library", files={"file": ("sunday.mp4", DATA, "video/mp4")}, data={"kind": "recording", "title": title})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def aired(owner, media_id, days_ago=8, status="completed"):
    """The recording went out live `days_ago` days ago (a finished broadcast on the books)."""
    item = owner.post("/api/content", json={"kind": "broadcast", "title": "Live", "body": "Join us.", "media_id": media_id}).json()
    assert owner.post(f"/api/content/{item['id']}/revisions/1/approve").status_code == 200
    with owner.app.state.session_factory() as db:
        rev = Scope(db, 1).get(__import__("urpostcore.models", fromlist=["Revision"]).Revision, 1)
        at = now() - timedelta(days=days_ago)
        e = CalendarEntry(org_id=1, content_id=item["id"], revision_id=rev.id, scheduled_at=at, status="published")
        db.add(e)
        db.flush()
        db.add(Broadcast(org_id=1, entry_id=e.id, revision_id=rev.id, media_id=media_id, publish_at=at, status=status,
                         started_at=at, ended_at=at + timedelta(hours=1)))
        db.commit()


def tick(owner):
    with owner.app.state.session_factory() as db:
        n = offload.queue_due(Scope(db, 1), owner.app.state.settings)
        db.commit()
    return n


def lease(nas):
    j = nas.post("/api/addon/jobs/lease", json={}).json()["job"]
    assert j, "no job was handed out"
    return j


def local_file(owner, media_id):
    from urpostcore.storage import media_path
    with owner.app.state.session_factory() as db:
        return media_path(owner.app.state.settings.media_dir, db.get(MediaItem, media_id))


def test_nothing_is_queued_without_an_add_on_or_before_the_wait(owner):
    m = recording(owner)
    aired(owner, m)
    assert tick(owner) == 0  # no NAS add-on connected
    nas = addon_token(owner)
    assert tick(owner) == 1
    assert lease(nas)["subject"] == {"media_id": m}


def test_only_aired_recordings_after_the_wait_and_never_a_kept_or_upcoming_one(owner):
    addon_token(owner)
    never = recording(owner, "Never aired")
    recent = recording(owner, "Recent")
    aired(owner, recent, days_ago=2)
    keep = recording(owner, "Kept")
    aired(owner, keep)
    assert owner.put(f"/api/library/{keep}/keep", json={"keep": True}).status_code == 200
    live = recording(owner, "Still on air")
    aired(owner, live, status="live")
    assert tick(owner) == 0
    with owner.app.state.session_factory() as db:
        assert offload.blocker(Scope(db, 1), owner.app.state.settings, db.get(MediaItem, never)) == "It hasn't aired"


def test_an_upcoming_use_or_a_weekly_service_tag_keeps_it_here(owner):
    addon_token(owner)
    m = recording(owner)
    aired(owner, m)
    item = owner.post("/api/content", json={"kind": "post", "title": "Replay", "body": "Watch again", "media_id": m}).json()
    assert owner.post(f"/api/content/{item['id']}/revisions/1/approve").status_code == 200
    when = (now() + timedelta(days=1)).isoformat()
    ch = owner.post("/api/channels", json={"provider": "test", "name": "T"}).json()["id"]
    e = owner.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": when, "destinations": [ch]})
    assert e.status_code == 201, e.text
    assert tick(owner) == 0
    assert owner.patch(f"/api/calendar/{e.json()['id']}", json={"status": "cancelled"}).status_code == 200
    assert tick(owner) == 1


def test_the_file_leaves_only_after_core_checks_the_checksum_itself(owner):
    nas = addon_token(owner)
    m = recording(owner)
    aired(owner, m)
    tick(owner)
    job = lease(nas)
    bad = nas.post(f"/api/addon/jobs/{job['id']}/offloaded", json={"sha256": "0" * 64, "size": len(DATA), "where": "nas/1"})
    assert bad.status_code == 409
    assert local_file(owner, m).is_file()  # kept
    assert owner.get(f"/api/library/{m}").json()["offloaded"] is False

    assert tick(owner) == 0  # a failed attempt is not repeated at once
    # a person asks again, and this time the checksum is right
    owner.post("/api/jobs", json={"kind": "offload", "subject": {"media_id": m}})
    job = lease(nas)
    ok = nas.post(f"/api/addon/jobs/{job['id']}/offloaded", json={"sha256": SHA, "size": len(DATA), "where": "nas/1"})
    assert ok.status_code == 200, ok.text
    assert not local_file(owner, m).exists()
    row = owner.get(f"/api/library/{m}").json()
    assert row["offloaded"] is True and row["size"] == len(DATA)
    assert owner.get(f"/api/library/{m}/file").status_code == 409


def test_a_file_that_got_a_use_after_the_copy_is_not_deleted(owner):
    nas = addon_token(owner)
    m = recording(owner)
    aired(owner, m)
    tick(owner)
    job = lease(nas)
    owner.put(f"/api/library/{m}/keep", json={"keep": True})
    r = nas.post(f"/api/addon/jobs/{job['id']}/offloaded", json={"sha256": SHA, "size": len(DATA), "where": "nas/1"})
    assert r.status_code == 409 and "Keep" in r.text
    assert local_file(owner, m).is_file()


def offloaded_recording(owner, nas):
    m = recording(owner)
    aired(owner, m)
    tick(owner)
    job = lease(nas)
    assert nas.post(f"/api/addon/jobs/{job['id']}/offloaded", json={"sha256": SHA, "size": len(DATA), "where": "nas/1"}).status_code == 200
    return m


def test_bring_it_back_checks_the_checksum_and_puts_it_in_place(owner):
    nas = addon_token(owner)
    m = offloaded_recording(owner, nas)
    assert owner.post(f"/api/library/{m}/restore").status_code == 202
    assert owner.get(f"/api/library/{m}").json()["restoring"] is True
    job = lease(nas)
    assert job["kind"] == "restore" and job["payload"]["where"] == "nas/1"

    half = len(DATA) // 2
    assert nas.put(f"/api/addon/jobs/{job['id']}/restore", params={"offset": 0}, content=DATA[:half]).json()["received"] == half
    gap = nas.put(f"/api/addon/jobs/{job['id']}/restore", params={"offset": half + 5}, content=b"x")
    assert gap.status_code == 409 and gap.json()["detail"]["received"] == half
    assert nas.put(f"/api/addon/jobs/{job['id']}/restore", params={"offset": half}, content=DATA[half:]).json()["received"] == len(DATA)
    assert nas.post(f"/api/addon/jobs/{job['id']}/restore/finish").status_code == 200
    assert local_file(owner, m).read_bytes() == DATA
    row = owner.get(f"/api/library/{m}").json()
    assert row["offloaded"] is False and row["restoring"] is False
    assert owner.get(f"/api/library/{m}/file").status_code == 200


def test_a_corrupt_return_is_thrown_away(owner):
    nas = addon_token(owner)
    m = offloaded_recording(owner, nas)
    owner.post(f"/api/library/{m}/restore")
    job = lease(nas)
    nas.put(f"/api/addon/jobs/{job['id']}/restore", params={"offset": 0}, content=b"z" * len(DATA))
    r = nas.post(f"/api/addon/jobs/{job['id']}/restore/finish")
    assert r.status_code == 409 and not local_file(owner, m).exists()
    assert owner.get(f"/api/library/{m}").json()["offloaded"] is True


def test_scheduling_a_file_on_the_nas_brings_it_back_first(owner):
    nas = addon_token(owner)
    m = offloaded_recording(owner, nas)
    item = owner.post("/api/content", json={"kind": "post", "title": "Replay", "body": "Again", "media_id": m}).json()
    owner.post(f"/api/content/{item['id']}/revisions/1/approve")
    ch = owner.post("/api/channels", json={"provider": "test", "name": "T"}).json()["id"]
    when = (now() + timedelta(days=2)).isoformat()
    r = owner.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": when, "destinations": [ch]})
    assert r.status_code == 409 and "NAS" in r.text
    assert owner.get(f"/api/library/{m}").json()["restoring"] is True  # the request survived the refusal
    assert lease(nas)["kind"] == "restore"


def test_restore_without_an_add_on_says_so(owner):
    nas = addon_token(owner)
    m = offloaded_recording(owner, nas)
    for t in owner.get("/api/addons").json():
        owner.delete(f"/api/addons/{t['id']}")
    r = owner.post(f"/api/library/{m}/restore")
    assert r.status_code == 409 and "No NAS add-on" in r.text


def test_the_token_needs_the_offload_scope(owner):
    r = owner.post("/api/addons", json={"name": "x", "kinds": ["offload"], "scopes": ["jobs.work", "media.read"]}).json()
    c = TestClient(owner.app, headers={"Authorization": f"Bearer {r['token']}"})
    assert c.post("/api/addon/jobs/1/offloaded", json={"sha256": SHA, "size": 1, "where": "x"}).status_code == 403


# ---- the add-on program, against a real core -------------------------------------------------------------------
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "addons" / "nas"))
import nas_addon  # noqa: E402


def test_the_add_on_moves_a_recording_to_the_nas_and_back(owner, tmp_path, monkeypatch):
    monkeypatch.setattr(nas_addon, "MARGIN", 0)
    monkeypatch.setattr(nas_addon, "PIECE", 20_000)  # several pieces, so the resume path runs
    nas_dir = tmp_path / "nas"
    nas = addon_token(owner)
    m = recording(owner)
    aired(owner, m)
    tick(owner)
    assert nas_addon.work_once(nas, nas_dir) is True
    on_nas = nas_dir / f"{m}-sunday.mp4"
    assert on_nas.read_bytes() == DATA and not list((nas_dir / ".incoming").iterdir())
    assert not local_file(owner, m).exists() and owner.get(f"/api/library/{m}").json()["offloaded"] is True

    assert owner.post(f"/api/library/{m}/restore").status_code == 202
    assert nas_addon.work_once(nas, nas_dir) is True
    assert local_file(owner, m).read_bytes() == DATA and on_nas.exists()  # the NAS copy stays
    assert owner.get(f"/api/library/{m}").json()["offloaded"] is False
    assert nas_addon.work_once(nas, nas_dir) is False  # nothing more


def test_the_add_on_reports_a_damaged_nas_file_instead_of_sending_it(owner, tmp_path, monkeypatch):
    monkeypatch.setattr(nas_addon, "MARGIN", 0)
    nas_dir = tmp_path / "nas"
    nas = addon_token(owner)
    m = recording(owner)
    aired(owner, m)
    tick(owner)
    nas_addon.work_once(nas, nas_dir)
    (nas_dir / f"{m}-sunday.mp4").write_bytes(DATA[:-1] + b"X")  # same size, one byte wrong
    owner.post(f"/api/library/{m}/restore")
    nas_addon.work_once(nas, nas_dir)
    assert not local_file(owner, m).exists()
    jobs = owner.get("/api/jobs").json()
    restore_job = [j for j in jobs if j["kind"] == "restore"][0]
    assert restore_job["status"] == "failed" and "checksum" in restore_job["error"]


def test_a_person_can_move_a_recording_now_even_before_the_wait_or_before_it_aired(owner):
    assert owner.post("/api/library/1/offload").status_code == 404
    m = recording(owner)
    assert owner.post(f"/api/library/{m}/offload").status_code == 409  # no add-on yet
    nas = addon_token(owner)
    aired(owner, m, days_ago=1)  # well inside the 7 days
    assert tick(owner) == 0
    r = owner.post(f"/api/library/{m}/offload")
    assert r.status_code == 202 and r.json()["moving"] is True
    assert owner.post(f"/api/library/{m}/offload").status_code == 202  # asking twice doesn't queue twice
    job = lease(nas)
    assert job["payload"]["manual"] is True
    ok = nas.post(f"/api/addon/jobs/{job['id']}/offloaded", json={"sha256": SHA, "size": len(DATA), "where": "nas/1"})
    assert ok.status_code == 200 and owner.get(f"/api/library/{m}").json()["offloaded"] is True

    never = recording(owner, "Never aired")  # moving a recording that never aired is allowed too
    assert owner.post(f"/api/library/{never}/offload").status_code == 202


def test_moving_now_still_respects_keep_and_upcoming_use(owner):
    addon_token(owner)
    kept = recording(owner, "Kept")
    owner.put(f"/api/library/{kept}/keep", json={"keep": True})
    r = owner.post(f"/api/library/{kept}/offload")
    assert r.status_code == 409 and "Keep" in r.text
    item = owner.post("/api/content", json={"kind": "broadcast", "title": "Next", "body": "x", "media_id": recording(owner, "Next")}).json()
    owner.put(f"/api/content/{item['id']}/series", json={"series_id": None})
    s = owner.post("/api/channels", json={"provider": "test", "name": "T"}).json()["id"]
    sid = owner.post("/api/series", json={"name": "Sat", "weekday": 5, "time": "11:00", "destinations": [s]}).json()["id"]
    assert owner.put(f"/api/content/{item['id']}/series", json={"series_id": sid}).status_code == 200
    media = owner.get(f"/api/content/{item['id']}").json()["media_id"]
    r = owner.post(f"/api/library/{media}/offload")
    assert r.status_code == 409 and "weekly service" in r.text


# ---- found by the first real run (Hermes, Oct 21) -------------------------------------------------------------------
def test_a_job_for_a_file_on_the_nas_waits_while_the_file_is_brought_back(owner):
    nas = addon_token(owner)
    m = offloaded_recording(owner, nas)
    r = owner.post("/api/addons", json={"name": "T", "kinds": ["transcribe"], "scopes": ["jobs.work", "media.read"]}).json()
    t = TestClient(owner.app, headers={"Authorization": f"Bearer {r['token']}"})
    assert owner.post("/api/jobs", json={"kind": "transcribe", "subject": {"media_id": m}}).status_code == 201
    assert t.post("/api/addon/jobs/lease", json={}).json()["job"] is None  # not handed out while the file is away
    assert owner.get(f"/api/library/{m}").json()["restoring"] is True  # and its return was requested
    job = lease(nas)
    assert job["kind"] == "restore"
    nas.put(f"/api/addon/jobs/{job['id']}/restore", params={"offset": 0}, content=DATA)
    assert nas.post(f"/api/addon/jobs/{job['id']}/restore/finish").status_code == 200
    assert t.post("/api/addon/jobs/lease", json={}).json()["job"]["kind"] == "transcribe"  # now it is handed out


def test_an_add_on_reading_a_file_on_the_nas_asks_for_it_back(owner):
    nas = addon_token(owner)
    m = offloaded_recording(owner, nas)
    r = nas.get(f"/api/addon/media/{m}/file")
    assert r.status_code == 409 and "brought back" in r.text
    assert owner.get(f"/api/library/{m}").json()["restoring"] is True


def test_last_heard_from_is_written_rarely_and_never_holds_the_write_lock(owner):
    """A write left open by the add-on check made a streaming download block that add-on's own heartbeat."""
    from types import SimpleNamespace
    from urpostcore.api import addons as api
    tok = owner.post("/api/addons", json={"name": "X", "kinds": ["offload"], "scopes": ["jobs.work"]}).json()["token"]
    req = SimpleNamespace(headers={"authorization": f"Bearer {tok}"})
    with owner.app.state.session_factory() as db:
        a = api.addon("jobs.work")(req, db)
        assert a.token.last_used_at is not None and not db.in_transaction()
        first = a.token.last_used_at
        again = api.addon("jobs.work")(req, db)
        assert again.token.last_used_at == first  # within 10 s: no new write


# ---- Dec 7, 2026: the NAS back-and-forth -----------------------------------------------------------------------------
def test_an_aired_weekly_service_on_the_nas_is_not_brought_back_by_the_series_clock(owner):
    """Two aired Saturday services went to the NAS and came straight back every ~10 minutes from Dec 5: the series
    clock asked for any tagged recording on the NAS before it checked whether that service had already aired."""
    from urpostcore import series as svc
    nas = addon_token(owner)
    m = offloaded_recording(owner, nas)
    s = owner.post("/api/channels", json={"provider": "test", "name": "T"}).json()["id"]
    sid = owner.post("/api/series", json={"name": "Sat", "weekday": 5, "time": "11:00", "destinations": [s]}).json()["id"]
    with owner.app.state.session_factory() as db:
        from urpostcore.models import ContentItem
        c = db.query(ContentItem).filter(ContentItem.media_id == m).one()
        c.series_id = sid  # tagged, and it already aired (its entry is published)
        db.commit()
    with owner.app.state.session_factory() as db:
        svc.tick_org(Scope(db, 1), owner.app.state.broadcaster)
        db.commit()
    assert owner.get(f"/api/library/{m}").json()["restoring"] is False
    assert nas.post("/api/addon/jobs/lease", json={}).json()["job"] is None
