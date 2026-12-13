"""Phase 2 (Dec 9, 2026): one Service, what airs is part of each revision, one approval rule, the emergency hide.

Covers: the services anchor and its backfill; what airs carried from revision to revision whoever writes it; old
revisions reading the old content columns (so a service approved before the upgrade airs exactly as before); trims;
what changed since the approved revision; the emergency hide (no approval, audited, alerted, refused on air)."""

import pytest
from fastapi.testclient import TestClient

from conftest import PASSWORD, add_person, add_recording, approve_latest, broadcast_done, needs_ffmpeg, schedule_live
from test_blackouts import bright_video, loudest, to_file, wait_prepared  # noqa: F401 (fixtures)
from test_program import length, rgb
from urpostcore import airs, alerts, services
from urpostcore.models import AuditEvent, ContentItem, Revision, Service

pytestmark = needs_ffmpeg


def _new_service(live, video, title="Sunday"):
    media = add_recording(live, video, title)
    return live.post("/api/content", json={"kind": "broadcast", "title": title, "body": "b", "media_id": media}).json()["id"]


def test_every_live_service_gets_one_services_row_and_backfill_is_idempotent(live, bright_video):
    cid = _new_service(live, bright_video)
    post = live.post("/api/content", json={"kind": "post", "title": "p", "body": "x"}).json()["id"]
    with live.app.state.session_factory() as db:
        assert services.backfill(db) >= 1
        assert services.backfill(db) == 0
        rows = {s.content_id for s in db.query(Service)}
        assert cid in rows and post not in rows
    v = live.get(f"/api/services/{cid}").json()
    assert v["content_id"] == cid and v["stage"] == "needs_approval" and v["approval"]["airing_rev"] is None
    assert live.get(f"/api/services/{post}").status_code == 404


def test_what_airs_is_carried_to_every_later_revision(live, bright_video):
    cid = _new_service(live, bright_video)
    r = live.put(f"/api/services/{cid}/airs", json={"blackouts": [{"start_s": 4, "end_s": 6, "note": "names"}], "end_s": 10})
    assert r.status_code == 200, r.text
    assert r.json()["rev"] == 2 and r.json()["saved"] == ["where it ends", "blackouts"]
    # New words (a person), new thumbnails (covers) and an add-on's draft all keep it.
    assert live.post(f"/api/content/{cid}/revisions", json={"body": "new words"}).status_code == 201
    with live.app.state.session_factory() as db:
        last = db.query(Revision).filter(Revision.content_id == cid).order_by(Revision.rev.desc()).first()
        db.add(Revision(org_id=last.org_id, content_id=cid, rev=last.rev + 1, body="from an add-on", author_kind="addon"))
        db.commit()
        revs = db.query(Revision).filter(Revision.content_id == cid).order_by(Revision.rev).all()
    assert [r.rev for r in revs] == [1, 2, 3, 4]
    assert revs[0].airs is None
    for r in revs[1:]:
        assert r.airs["end_s"] == 10 and [(b["start_s"], b["end_s"]) for b in r.airs["blackouts"]] == [(4, 6)]
    e = live.get(f"/api/services/{cid}/airs").json()
    assert e["rev"] == 4 and e["airs"]["blackouts"][0]["note"] == "names" and e["end"] == pytest.approx(10, abs=0.01)


def test_old_revisions_air_from_the_old_columns_exactly_as_before(live, to_file, bright_video):
    """A service approved before the upgrade has revisions without `airs`: its intro choice and blackouts still come
    from the content item, untouched, so Sunday airs as it was set up."""
    ch, folder = to_file
    entry = schedule_live(live, bright_video, [ch])
    cid = entry["content_id"]
    with live.app.state.session_factory() as db:
        c = db.get(ContentItem, cid)
        c.blackouts = [{"id": "old", "start_s": 4.0, "end_s": 7.0, "preset": None, "note": ""}]
        c.program = {"intro": "own", "start_s": 3}  # a start without the intro slot never applied before: still ignored
        # Simulate an approval stored before approved running orders were added.
        from sqlalchemy import null
        from urpostcore import approved_program
        from urpostcore.models import Approval
        db.query(Approval).one().air_snapshot = null()
        db.commit()
        assert approved_program.backfill(db, live.app.state.settings) == 1
    e = live.get(f"/api/services/{cid}/airs").json()
    assert e["legacy"] is True and e["start"] == 0 and [b["id"] for b in e["airs"]["blackouts"]] == ["old"]
    assert live.get(f"/api/services/{cid}").json()["stage"] == "scheduled"
    wait_prepared()
    bc = live.app.state.broadcaster
    bc.prepare(entry["bid"])
    assert bc.start(entry["bid"])
    done = broadcast_done(live, entry["id"])
    assert [p["role"] for p in done["receipt"]["program"]["parts"]] == ["main", "blackout", "main"]
    aired = next(folder.glob("*.flv"))
    assert length(aired) == pytest.approx(12, abs=0.4) and sum(rgb(aired, 5.0)) < 12
    # The first change made from it copies the old values into the new revision, then only that revision matters.
    r = live.put(f"/api/services/{cid}/airs", json={"closing": False})
    assert r.status_code == 200 and r.json()["legacy"] is False and r.json()["airs"]["blackouts"][0]["id"] == "old"


def test_trims_cut_the_start_and_the_end_and_need_approval(live, to_file, bright_video):
    ch, folder = to_file
    entry = schedule_live(live, bright_video, [ch])
    cid = entry["content_id"]
    bad = live.put(f"/api/services/{cid}/airs", json={"start_s": 6, "end_s": 5})
    assert bad.status_code == 422 and "after the start" in bad.text
    assert live.put(f"/api/services/{cid}/airs", json={"end_s": 40}).status_code == 422
    r = live.put(f"/api/services/{cid}/airs", json={"start_s": 2.3, "end_s": 9, "expected_rev": 1})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["start"] == pytest.approx(2.0, abs=0.01)  # back to the keyframe at or before it: no words cut
    assert v["end"] == pytest.approx(9) and v["total"] == pytest.approx(7, abs=0.05)
    assert v["approved"] is False and v["airing_rev"] == 1 and v["changes"] == ["where it starts", "where it ends"]
    # A stale screen can't overwrite a newer revision.
    assert live.put(f"/api/services/{cid}/airs", json={"end_s": 8, "expected_rev": 1}).status_code == 409
    approve_latest(live, cid)
    bc = live.app.state.broadcaster
    assert bc.start(entry["bid"])
    done = broadcast_done(live, entry["id"])
    order = done["receipt"]["program"]
    assert order["parts"][0]["inpoint"] == pytest.approx(2.0, abs=0.01) and order["parts"][-1]["outpoint"] == pytest.approx(9)
    assert length(next(folder.glob("*.flv"))) == pytest.approx(7, abs=0.5)


def test_only_people_who_schedule_change_what_airs(live, bright_video):
    cid = _new_service(live, bright_video)
    add_person(live, "contrib@example.org", "contributor")
    p = TestClient(live.app)
    assert p.post("/api/auth/login", json={"email": "contrib@example.org", "password": PASSWORD}).status_code == 200
    assert p.put(f"/api/services/{cid}/airs", json={"end_s": 9}).status_code == 403
    assert p.post(f"/api/services/{cid}/hides", json={"start_s": 1, "end_s": 2}).status_code == 403
    e = p.get(f"/api/services/{cid}/airs").json()
    assert e["can_edit"] is False and e["can_hide"] is False


def test_the_service_says_what_changed_since_the_approved_revision(live, to_file, bright_video):
    ch, _ = to_file
    entry = schedule_live(live, bright_video, [ch])
    cid = entry["content_id"]
    assert live.get(f"/api/services/{cid}").json()["approval"]["changes"] == []
    live.post(f"/api/content/{cid}/revisions", json={"body": "new words", "title": "New title"})
    live.put(f"/api/services/{cid}/airs", json={"blackouts": [{"start_s": 1, "end_s": 2}]})
    v = live.get(f"/api/services/{cid}").json()
    assert v["stage"] == "needs_approval" and v["approval"]["rev"] == 3 and v["approval"]["airing_rev"] == 1
    assert v["approval"]["changes"] == ["title", "description", "blackouts"]
    approve_latest(live, cid)
    v = live.get(f"/api/services/{cid}").json()
    assert v["stage"] == "scheduled" and v["approval"]["changes"] == [] and v["approval"]["airing_rev"] == 3


def test_an_emergency_hide_needs_no_approval_and_airs_black(live, to_file, bright_video):
    ch, folder = to_file
    entry = schedule_live(live, bright_video, [ch])
    cid = entry["content_id"]
    r = live.post(f"/api/services/{cid}/hides", json={"start_s": 4, "end_s": 7, "note": "a name"})
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["rev"] == 1 and v["approved"] is True and v["changes"] == []  # no new revision, still approved
    assert [(h["start_s"], h["end_s"], h["note"]) for h in v["hides"]] == [(4, 7, "a name")]
    assert live.post(f"/api/services/{cid}/hides", json={"start_s": 6, "end_s": 8}).status_code == 422  # overlaps
    with live.app.state.session_factory() as db:
        ev = db.query(AuditEvent).filter(AuditEvent.action == "service.hide").one()
        found, _ = alerts.derive(db, ev)
        assert found[0] == "update" and "without approval" in found[1] and "0:04–0:07" in found[2]
    wait_prepared()
    bc = live.app.state.broadcaster
    bc.prepare(entry["bid"])
    assert bc.start(entry["bid"])
    done = broadcast_done(live, entry["id"])
    assert [p["role"] for p in done["receipt"]["program"]["parts"]] == ["main", "blackout", "main"]
    aired = next(folder.glob("*.flv"))
    assert length(aired) == pytest.approx(12, abs=0.4)
    for t in (4.0, 5.5, 6.9):
        assert sum(rgb(aired, t)) < 12, t
    assert loudest(aired, 4.0, 3.0) < -60


def test_a_hide_can_be_removed_and_applies_to_the_next_approved_revision_too(live, to_file, bright_video):
    ch, _ = to_file
    entry = schedule_live(live, bright_video, [ch])
    cid = entry["content_id"]
    h = live.post(f"/api/services/{cid}/hides", json={"start_s": 2, "end_s": 3}).json()["hides"][0]
    live.put(f"/api/services/{cid}/airs", json={"blackouts": [{"start_s": 8, "end_s": 9}]})
    approve_latest(live, cid)
    e = live.get(f"/api/services/{cid}/airs").json()
    assert [(x["start_s"], x["hide"]) for x in e["hidden"]] == [(2, True), (8, False)]
    r = live.delete(f"/api/services/{cid}/hides/{h['hide_id']}")
    assert r.status_code == 200 and r.json()["hides"] == []
    assert [x["start_s"] for x in r.json()["hidden"]] == [8]
    assert live.delete(f"/api/services/{cid}/hides/{h['hide_id']}").status_code == 404
    with live.app.state.session_factory() as db:
        assert db.query(AuditEvent).filter(AuditEvent.action == "service.unhide").count() == 1


def test_airs_values_are_checked_and_overlaps_joined():
    with pytest.raises(airs.Invalid):
        airs.check({"blackouts": [{"start_s": 1, "end_s": 5}, {"start_s": 4, "end_s": 6}]}, 100, set())
    with pytest.raises(airs.Invalid):
        airs.check({"blackouts": [{"start_s": 1, "end_s": 5, "preset": "gone"}]}, 100, {"fade"})
    v = airs.check({"start_s": 0, "end_s": 99.99, "intro": "slot"}, 100, set())
    assert v["end_s"] is None and v["intro"] == "slot"  # the very end cuts nothing
    assert airs.changes({"blackouts": [{"start_s": 1, "end_s": 2, "note": "a"}]},
                        {"blackouts": [{"start_s": 1, "end_s": 2, "note": "b"}]}) == []  # a note doesn't air
    assert airs.legacy(ContentItem(program={"start_s": 5}), "slot")["start_s"] == 5
    assert airs.legacy(ContentItem(program={"start_s": 5}), "own")["start_s"] is None
