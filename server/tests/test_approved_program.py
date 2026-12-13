"""Reproduce real file output with synthetic signals. No network destinations or provider credentials."""
import pytest

from conftest import add_person, add_recording, approve_latest, broadcast_done, needs_ffmpeg, schedule_live, signed_in
from test_blackouts import bright_video, loudest, to_file, wait_prepared
from test_program import length, picture, rgb, upload
from test_series import make_series, slots
from urpostcore import approved_program, program
from urpostcore.models import Approval, Broadcast, MediaItem
from urpostcore.scope import Scope


def test_an_old_review_cannot_supersede_the_waiting_version(owner):
    c = owner.post("/api/content", json={"title": "Invitation", "body": "One"}).json()
    url = f"/api/content/{c['id']}/revisions"
    assert owner.post(url + "/1/approve").status_code == 200
    assert owner.post(url, json={"body": "Two", "expected_rev": 1}).status_code == 201
    assert owner.post(url, json={"body": "Three", "expected_rev": 2}).status_code == 201
    assert owner.post(url, json={"body": "Stale", "expected_rev": 2}).status_code == 409
    assert owner.post(url + "/2/approve").status_code == 409
    assert owner.post(url + "/1/approve").json()["latest_approved_rev"] == 1


def video_draft(c, media):
    return c.post("/api/content", json={"kind": "broadcast", "media_id": media, "title": "Test service", "body": "Join."}).json()["id"]


@needs_ffmpeg
def test_stale_plan_refused_and_only_admin_can_atomically_approve_a_date(live, bright_video):
    s = make_series(live)
    x = s["slots"][1]
    cid = video_draft(live, add_recording(live, bright_video))
    live.put(f"/api/content/{cid}/series", json={"series_id": s["id"]})
    url = f"/api/series/slots/{x['id']}/use"
    view = f"/api/services/{cid}/airs"
    review = live.get(view).json()
    body = {"content_id": cid, "expected_rev": 1, "expected_key": x["details_key"],
            "approve": True, "review_key": review["review_key"]}
    add_person(live, "producer@example.org", "producer")
    p = signed_in(live.app, "producer@example.org")
    assert p.post(url, json=body).status_code == 403
    live.post(f"/api/services/{cid}/hides", json={"start_s": 2, "end_s": 4})
    assert live.post(url, json=body).status_code == 409
    assert live.get(f"/api/content/{cid}").json()["latest_approved_rev"] is None
    assert live.get("/api/calendar").json() == []
    body["review_key"] = live.get(view).json()["review_key"]
    assert live.post(url, json=body).json()["status"] == "filled"
    assert live.post(url, json=body).status_code == 409
    entry, = live.get("/api/calendar").json()
    assert entry["scheduled_at"] == x["scheduled_at"] and slots(live)[0]["status"] == "open"


@needs_ffmpeg
def test_changed_settings_need_fresh_review_and_an_explicit_draft(live, bright_video, tmp_path):
    cid = video_draft(live, add_recording(live, bright_video))
    path = f"/api/services/{cid}/airs"
    review = live.get(path).json()["review_key"]
    card = upload(live, picture(tmp_path, "blue", "end.png"), "image", "image/png")
    assert live.put("/api/program/settings", json={"closing_media_id": card, "closing_seconds": 3}).status_code == 200
    url = f"/api/content/{cid}/revisions/1/approve"
    assert live.post(url, json={"review_key": review}).status_code == 409
    assert live.post(url, json={"review_key": live.get(path).json()["review_key"]}).status_code == 200
    live.put("/api/program/settings", json={"closing_media_id": None})
    assert live.delete(f"/api/library/{card}").status_code == 409
    assert live.get(path).json()["settings_changes"] == ["closing"]
    draft = live.put(path, json={"expected_rev": 1, "refresh_settings": True}).json()
    assert not draft["approved"] and draft["changes"] == ["closing"] and draft["airing_rev"] == 1
    assert [p["role"] for p in draft["parts"]] == ["main"]
    assert live.get(f"/api/services/{cid}").json()["approval"]["changes"] == ["closing"]
    assert approve_latest(live, cid) == 2
    assert live.delete(f"/api/library/{card}").status_code in (200, 204)


@needs_ffmpeg
def test_changing_shared_presets_keeps_approved_picture_audio_and_duration(live, to_file, tmp_path, bright_video):
    ch, folder = to_file
    blue = upload(live, picture(tmp_path, "blue", "approved.png"), "image", "image/png")
    yellow = upload(live, picture(tmp_path, "yellow", "later.png"), "image", "image/png")
    live.put("/api/program/settings", json={"closing_media_id": blue, "closing_seconds": 3})
    entry = schedule_live(live, bright_video, [ch])
    cid = entry["content_id"]
    path = f"/api/services/{cid}/airs"
    change = live.put(path, json={"expected_rev": 1, "end_s": 7, "blackouts": [{"start_s": 2, "end_s": 5}]})
    assert change.status_code == 200
    assert approve_latest(live, cid) == 2
    wait_prepared()
    live.put("/api/program/settings", json={"closing_media_id": yellow, "closing_seconds": 4})
    live.put("/api/blackouts/settings", json={"presets": [{"id": "fade", "name": "Sound on", "mute": False}]})
    wait_prepared()
    view = live.get(path).json()
    assert view["airing_rev"] == view["rev"] == 2 and view["changes"] == []
    assert view["settings_changes"] == ["closing", "blackouts"]
    assert view["slots"]["closing"]["media_id"] == blue and view["hidden"][0]["mute"]
    assert live.delete(f"/api/library/{blue}").status_code == 409
    bc = live.app.state.broadcaster
    bc.prepare(entry["bid"])
    assert bc.start(entry["bid"])
    done = broadcast_done(live, entry["id"])
    assert done["status"] == "completed"
    aired = next(folder.glob("*.flv"))
    assert length(aired) == pytest.approx(10, abs=0.25)
    assert max(rgb(aired, 3.3)) < 12 and loudest(aired, 3.0, 1.0) < -60
    assert rgb(aired, 8.2)[2] > 200 and rgb(aired, 8.2)[0] < 40
    assert loudest(aired, 0.1, 0.7) > -30


@needs_ffmpeg
def test_emergency_hide_over_a_sound_on_card_and_a_whole_recording_never_goes_raw(live, to_file, bright_video):
    ch, folder = to_file
    live.put("/api/blackouts/settings", json={"presets": [{"id": "voice", "name": "Sound on", "mute": False}]})
    entry = schedule_live(live, bright_video, [ch])
    cid = entry["content_id"]
    live.put(f"/api/services/{cid}/airs", json={"blackouts": [{"start_s": 0, "end_s": 5, "preset": "voice"}]})
    assert approve_latest(live, cid) == 2
    live.post(f"/api/services/{cid}/hides", json={"start_s": 3, "end_s": 12, "preset": "voice"})
    view = live.get(f"/api/services/{cid}/airs").json()
    hidden, = view["hidden"]
    assert hidden["hide"] and hidden["mute"] and hidden["start_s"] == 0 and hidden["end_s"] == 12
    wait_prepared()
    bc = live.app.state.broadcaster
    bc.prepare(entry["bid"])
    with live.app.state.session_factory() as db:
        b = db.get(Broadcast, entry["bid"])
        rec = db.get(MediaItem, b.media_id)
        order = bc._air_order(db, b, rec)
        assert [p["role"] for p in order["parts"]] == ["blackout"]
        with pytest.raises(program.Invalid):
            bc._input({"parts": []}, rec, folder)
    assert bc.start(entry["bid"])
    assert broadcast_done(live, entry["id"])["status"] == "completed"
    file = next(folder.glob("*.flv"))
    assert max(rgb(file, 4.5)) < 12 and loudest(file, 4.0, 3) < -60


@needs_ffmpeg
def test_legacy_backfill_once_and_no_forced_changes(live, bright_video):
    cid = video_draft(live, add_recording(live, bright_video))
    assert approve_latest(live, cid) == 1
    from sqlalchemy import null
    with live.app.state.session_factory() as db:
        approval = Scope(db, 1).one(Approval)
        approval.air_snapshot = null()  # pre-upgrade schema after the additive migration
        db.commit()
        assert approved_program.backfill(db, live.app.state.settings) == 1
        assert approved_program.backfill(db, live.app.state.settings) == 0
        assert approval.air_snapshot["version"] == 1


@needs_ffmpeg
def test_review_of_replacement_must_confirm_the_inherited_cues(live, short_video, bright_video):
    from test_series import channel
    entry = schedule_live(live, short_video, [channel(live)], hours=24)
    cid = entry["content_id"]
    path = f"/api/services/{cid}/airs"
    assert live.put(path, json={"end_s": 4, "blackouts": [{"start_s": 1, "end_s": 2}]}).status_code == 200
    assert approve_latest(live, cid) == 2
    sd = add_recording(live, bright_video, "From the camera")
    assert live.put(f"/api/content/{cid}/recording", json={"media_id": sd}).status_code == 200
    check = live.get(path).json()
    assert check["timing_review"] and check["video_id"] == sd and check["airing_rev"] == 2
    assert check["placement"]["rev"] == 2 and check["end"] == 4
    url = f"/api/content/{cid}/revisions/3/approve"
    body = {"review_key": check["review_key"]}
    for fields in ({}, body, {"timings_checked": True}):
        assert live.post(url, json=fields).status_code == 409
    assert live.get("/api/calendar").json()[0]["rev"] == 2
    assert live.post(url, json={**body, "timings_checked": True}).status_code == 200
    assert live.get("/api/calendar").json()[0]["rev"] == 3
    assert not live.get(path).json()["timing_review"]
