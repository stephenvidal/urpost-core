"""Only the chosen revision is visible. Changes to protected media apply to all future downloads."""
from concurrent.futures import ThreadPoolExecutor
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import null

from conftest import add_recording, approve_latest, needs_ffmpeg, schedule_live
from test_blackouts import bright_video, loudest, wait_prepared
from test_planb_heartbeat import one
from test_program import length, rgb, slots
from test_series import channel
from test_share import TRANSCRIPT, ai_post, child, token_of
from urpostcore import offline, share
from urpostcore.models import ShareLink

pytestmark = needs_ffmpeg


def test_preview_defaults_to_approved_and_additional_material_is_opt_in(live, bright_video):
    entry = schedule_live(live, bright_video, [channel(live)], title="First name", hours=96)
    cid = entry["content_id"]
    first = live.get(f"/api/content/{cid}").json()
    mid = first["media_id"]
    doc = child(live.app, mid, "transcript.json", "application/json", TRANSCRIPT)
    other = ai_post(live.app, cid, mid, "Something to read", "First week's draft.")
    assert live.post(f"/api/content/{cid}/revisions", json={"title": "A pending draft", "body": "Private edit A"}).status_code == 201
    target = {"kind": "service", "content_id": cid}
    link = live.post("/api/shares", json=target).json()
    assert link["rev"] == 1 and not link["draft"] and link["what"] == "First name" and not link["include_extras"]
    token = token_of(link["url"])
    anon = TestClient(live.app)
    page = anon.get(f"/s/{token}").text
    assert "First name" in page and "Private edit A" not in page and "First week's draft." not in page
    assert anon.get(f"/api/public/share/{token}/file/{doc}").status_code == 404
    full = live.post("/api/shares", json={**target, "rev": 2, "include_extras": True}).json()
    assert full["rev"] == 2 and full["draft"]
    draft = token_of(full["url"])
    assert live.post(f"/api/content/{cid}/revisions", json={"body": "Later private edit B"}).status_code == 201
    assert live.post(f"/api/content/{other}/revisions", json={"body": "Later private edit C"}).status_code == 201
    later = child(live.app, mid, "clip.mp4", "video/mp4", bright_video.read_bytes(), "clip", "Unreviewed extra")
    page = anon.get(f"/s/{draft}").text
    assert "Private edit A" in page and "First week" in page and "Later private edit" not in page and "Unreviewed extra" not in page
    assert anon.get(f"/api/public/share/{draft}/file/{later}").status_code == 404
    assert live.post("/api/shares", json={**target, "rev": 2}).status_code == 409
    # Older links predate the preview field. Bound the upgrade by the original issue time.
    with live.app.state.session_factory() as db:
        old = db.get(ShareLink, full["id"])
        old.preview = null()
        db.commit()
        share.backfill(db)
        share.backfill(db)
        assert old.preview["rev"] == 2
    assert "Later private edit" not in anon.get(f"/s/{draft}").text


def test_new_hide_suspends_existing_preview_captions_and_recording_urls(live, bright_video):
    entry = schedule_live(live, bright_video, [channel(live)], hours=120)
    cid = entry["content_id"]
    mid = live.get(f"/api/content/{cid}").json()["media_id"]
    doc = child(live.app, mid, "transcript.json", "application/json", TRANSCRIPT)
    cap = child(live.app, mid, "captions.vtt", "text/vtt", b"WEBVTT")
    anon = TestClient(live.app)
    targets = [{"kind": "service", "content_id": cid, "include_extras": True},
               {"kind": "media", "media_id": mid}, {"kind": "media", "media_id": doc}]
    tokens = [token_of(live.post("/api/shares", json=target).json()["url"]) for target in targets]
    assert anon.get(f"/api/public/share/{tokens[0]}/file/{cap}").status_code == 200
    kit = f"/api/planb/{entry['id']}"
    original = live.get(kit).json()["recording"]["download"]
    assert live.post(f"/api/services/{cid}/hides", json={"start_s": 3, "end_s": 6}).status_code == 201
    wait_prepared()
    assert live.get(original).status_code == 409
    for token, target in zip(tokens, targets):
        assert anon.get(f"/s/{token}").status_code == 410
        assert live.post("/api/shares", json=target).status_code == 409
        for media_id in (mid, doc, cap):
            assert anon.get(f"/api/public/share/{token}/file/{media_id}").status_code == 404
    assert all(not link["url"] and not link["available"] for link in live.get("/api/shares").json())


def test_protected_plan_b_download_is_checked_again_and_contains_no_original_audio_under_a_hide(live, bright_video, tmp_path, monkeypatch):
    entry = schedule_live(live, bright_video, [channel(live)], hours=12)
    cid = entry["content_id"]
    kit = f"/api/planb/{entry['id']}"
    change = live.put(f"/api/services/{cid}/airs", json={"end_s": 10, "blackouts": [{"start_s": 3, "end_s": 6}]})
    assert change.status_code == 200
    # A change that hides more in the latest draft temporarily blocks an export of the old approval.
    assert live.get(kit).json()["recording"] is None
    assert approve_latest(live, cid) == 2
    wait_prepared()
    live.app.state.broadcaster.prepare(entry["bid"])
    info = live.get(kit).json()
    assert info["recording"]["composite"] and info["rev"] == 2
    url = info["recording"]["download"]
    reply = live.get(url)
    assert reply.status_code == 200, reply.content[:150]
    assert "no-store" in reply.headers["cache-control"]
    output = tmp_path / "offline.mp4"
    output.write_bytes(reply.content)
    assert length(output) == pytest.approx(10, abs=0.3)
    assert max(rgb(output, 4.5)) < 15 and loudest(output, 4, 1.2) < -60
    assert loudest(output, 0.4, 0.8) > -30
    real = offline.assemble

    def add_restriction(settings, plan):
        answer = real(settings, plan)
        assert live.post(f"/api/services/{cid}/hides", json={"start_s": 7, "end_s": 9}).status_code == 201
        return answer

    monkeypatch.setattr(offline, "assemble", add_restriction)
    assert live.get(url).status_code == 409
    wait_prepared()
    assert not list((live.app.state.settings.data_dir / "tmp").glob("plan-b-*"))


def test_handoff_is_durable_before_provider_cleanup_cannot_race_an_automatic_start(live, short_video, monkeypatch):
    entry, ch = one(live, short_video)
    bc = live.app.state.broadcaster
    cleanup, proceed = threading.Event(), threading.Event()
    real = bc.cancel_destinations

    def slow(db, broadcast):
        cleanup.set()
        assert proceed.wait(10)
        real(db, broadcast)

    monkeypatch.setattr(bc, "cancel_destinations", slow)
    path = f"/api/planb/{entry['id']}/sent-by-hand"
    assert live.post(path, json={"channel_ids": [ch["id"]], "expected_rev": 2}).status_code == 409
    with ThreadPoolExecutor(1) as pool:
        hand = pool.submit(live.post, path, json={"channel_ids": [ch["id"]], "expected_rev": 1})
        try:
            assert cleanup.wait(5)
            assert not bc.start(entry["bid"])
            assert live.post(path, json={"channel_ids": [ch["id"]]}).status_code == 409
        finally:
            proceed.set()
        assert hand.result().status_code == 200


def test_offline_opening_and_closing_match_the_approved_order(live, bright_video, tmp_path, slots):
    entry = schedule_live(live, bright_video, [channel(live)], hours=72)
    cid = entry["content_id"]
    r = live.put(f"/api/services/{cid}/airs", json={"intro": "slot", "start_s": 0, "end_s": 6})
    assert r.status_code == 200, r.text
    assert approve_latest(live, cid) == 2
    wait_prepared()
    # Taking down both defaults should not change the approved opening or closing.
    live.put("/api/program/settings", json={"intro_media_id": None, "closing_media_id": None})
    live.app.state.broadcaster.prepare(entry["bid"])
    kit = live.get(f"/api/planb/{entry['id']}").json()
    assert kit["recording"] and kit["recording"]["composite"], kit
    r = live.get(kit["recording"]["download"])
    assert r.status_code == 200, r.content[:150]
    path = tmp_path / "intro-and-closing.mp4"
    path.write_bytes(r.content)
    assert length(path) == pytest.approx(11, abs=0.3)
    assert rgb(path, 1.0)[0] > 200 and rgb(path, 1.0)[2] < 20
    assert rgb(path, 10.0)[2] > 200 and rgb(path, 10.0)[0] < 20
    assert loudest(path, 5, 1.0) > -30


def test_protection_added_after_scheduling_pauses_a_post_and_a_provider_fetch(live, bright_video):
    from test_publishing import Scripted, channel as post_channel
    from urpostcore.models import MediaItem
    from urpostcore.storage import public_media_url

    entry = schedule_live(live, bright_video, [channel(live)], hours=72)
    cid = entry["content_id"]
    mid = live.get(f"/api/content/{cid}").json()["media_id"]
    pub = live.app.state.publisher
    provider = Scripted()
    pub.providers = {**pub.providers, "scripted": provider}
    destination = post_channel(live, "checks first")
    post = live.post("/api/content", json={"title": "Replay", "body": "Watch it here", "media_id": mid}).json()
    approve_latest(live, post["id"])
    planned = live.post("/api/calendar", json={"content_id": post["id"], "rev": 1, "destinations": [destination],
                                               "scheduled_at": entry["scheduled_at"]})
    assert planned.status_code == 201, planned.text
    eid = planned.json()["id"]
    with live.app.state.session_factory() as db:
        url = public_media_url("https://example.org", live.app.state.box, db.get(MediaItem, mid))
    anon = TestClient(live.app)
    assert anon.get(url, headers={"Range": "bytes=0-30"}).status_code == 206
    assert live.post(f"/api/services/{cid}/hides", json={"start_s": 3, "end_s": 6}).status_code == 201
    assert anon.get(url, headers={"Range": "bytes=0-30"}).status_code == 404
    assert pub.start(eid)
    pub.wait(eid)
    done = next(e for e in live.get("/api/calendar").json() if e["id"] == eid)
    assert done["status"] == "failed" and "protected" in done["deliveries"][0]["error"]
    assert provider.calls == []
    wait_prepared()


def test_share_follow_and_retarget(live, bright_video):
    cid = schedule_live(live, bright_video, [channel(live)], title="Original", hours=96)["content_id"]
    target = {"kind": "service", "content_id": cid}
    auto, locked, calendar = [live.post("/api/shares", json=target | opts).json()
                              for opts in ({}, {"rev": 1}, {"mode": "scheduled"})]
    assert auto["mode"] == "latest_approved" and calendar["rev"] == 1
    assert live.post(f"/api/content/{cid}/revisions", json={"title": "Remake", "body": "New words"}).status_code == 201
    anon = TestClient(live.app)
    assert "New words" not in anon.get(auto["url"]).text
    assert approve_latest(live, cid) == 2
    assert "New words" in anon.get(auto["url"]).text
    assert "New words" not in anon.get(locked["url"]).text
    assert "New words" in anon.get(calendar["url"]).text
    from urpostcore.models import CalendarEntry
    with live.app.state.session_factory() as db:
        entry = db.query(CalendarEntry).filter_by(content_id=cid).one()
        entry.status = "cancelled"
        db.commit()
    assert "New words" not in anon.get(calendar["url"]).text
    assert live.post("/api/shares", json=target | {"mode": "scheduled"}).status_code == 409
    path = f"/api/shares/{locked['id']}"
    updated = live.patch(path, json={"mode": "latest_approved"}).json()
    assert updated["url"] == locked["url"] and updated["expires_at"] == locked["expires_at"]
    assert "New words" in anon.get(locked["url"]).text
    assert live.delete(path).status_code == 200
    assert live.patch(path, json={"mode": "scheduled"}).status_code == 409


def test_one_time_preview_repair(live, bright_video):
    from datetime import datetime, timezone
    from urpostcore import preview_repair
    from urpostcore.models import ContentItem, Revision
    from urpostcore.scope import Scope

    cid = schedule_live(live, bright_video, [channel(live)], hours=96)["content_id"]
    target = {"kind": "service", "content_id": cid, "rev": 1}
    link, other = [live.post("/api/shares", json=target).json() for _ in range(2)]
    assert live.post(f"/api/content/{cid}/revisions", json={"body": "Updated service"}).status_code == 201
    approve_latest(live, cid)
    state = live.app.state
    with state.session_factory() as db:
        row = db.get(ShareLink, link["id"])
        row.preview = {k: v for k, v in row.preview.items() if k != "mode"}
        row.created_at = datetime(2026, 12, 15, tzinfo=timezone.utc)
        scope = Scope(db, row.org_id)
        rev = scope.one(Revision, Revision.content_id == cid, Revision.rev == 2)
        rev.media_id = scope.get(ContentItem, cid).media_id
        args = scope, state.settings, state.box, rev
        assert preview_repair.repair(*args) == "ambiguous"
        db.get(ShareLink, other["id"]).revoked_at = share.now()
        db.flush()
        assert preview_repair.repair(*args) == "updated"
        assert preview_repair.repair(*args) == "already_changed"
        db.commit()
    assert "Updated service" in TestClient(live.app).get(link["url"]).text
