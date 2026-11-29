"""Cinematic Bible study: which services get one, the switches, the transcript → cinematic chain, and the hand-back
as a draft revision that only airs once an Admin approves it."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from conftest import add_recording, needs_ffmpeg, setup_org
from test_addons import addon_client, make_token
from test_series import make_series
from urpostcore import cinematic
from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_engine, make_memory_engine
from urpostcore.models import Broadcast, CalendarEntry, Job, now
from urpostcore.scope import Scope

WORDS = [{"start": 0.5, "end": 4.0, "text": "Turn with me to John 3:16.",
          "words": [{"start": 0.5, "end": 0.7, "word": "Turn"}, {"start": 0.7, "end": 0.9, "word": "with"}, {"start": 0.9, "end": 1.0, "word": "me"},
                    {"start": 1.0, "end": 1.2, "word": "to"}, {"start": 1.3, "end": 1.8, "word": "John"}, {"start": 2.0, "end": 4.0, "word": "3:16."}]}]
NO_WORDS = [{"start": 0.5, "end": 4.0, "text": "Turn with me to John 3:16."}]


def _settings(tmp_path):
    keys = tmp_path / "keys"
    for slug in ("transcripts", "ai-drafts", "clips", "cinematic"):
        (keys / slug).mkdir(parents=True, exist_ok=True)
    return Settings(_env_file=None, data_dir=tmp_path / "data", publisher=False, addon_keys_dir=keys)


@pytest.fixture
def app(tmp_path):
    return create_app(_settings(tmp_path), engine=make_memory_engine())


@pytest.fixture
def owner(app):
    return setup_org(TestClient(app))


@pytest.fixture
def live(tmp_path):
    s = _settings(tmp_path)
    return setup_org(TestClient(create_app(s, engine=make_engine(s))))


def turn_on(c, slug) -> TestClient:
    assert c.post(f"/api/addons/bundled/{slug}").json()["on"]
    return addon_client(c.app, (c.app.state.settings.addon_keys_dir / slug / "token").read_text())


def service(c, kind="study", data=b"VIDEO", video=None) -> tuple[int, int]:
    """A broadcast draft for a schedule of this kind, as an upload for one of its dates makes it."""
    s = make_series(c, name=f"Tuesday {kind}", kind=kind)
    media = add_recording(c, video, "Tuesday study") if video else \
        c.post("/api/library", files={"file": ("study.mp4", data, "video/mp4")}, data={"kind": "recording", "title": "Tuesday study"}).json()["id"]
    r = c.post("/api/content/from-media", json={"media_id": media, "series_id": s["id"]})
    assert r.status_code == 201, r.text
    return r.json()["id"], media


def transcript(c, media, segments=WORDS) -> int:
    k = addon_client(c.app, make_token(c, scopes=["media.attach"], kinds=(), name="Transcripts by hand")["token"])
    r = k.post(f"/api/addon/media/{media}/derived", params={"filename": "transcript.json", "kind": "document"},
               content=json.dumps({"language": "en", "segments": segments}).encode(), headers={"content-type": "application/json"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def no_check(c) -> None:
    """These tests follow the chain without the transcript check (test_proofread.py covers it)."""
    assert c.put("/api/cinematic/settings", json={"check_transcript": False}).json()["check_transcript"] is False


def jobs(c, kind):
    return [j for j in c.get("/api/jobs").json() if j["kind"] == kind]


def tick(c):
    with c.app.state.session_factory() as db:
        n = cinematic.auto(Scope(db, 1), c.app.state.settings)
        db.commit()
    return n


def finish_transcript(c, worker: TestClient, segments=WORDS) -> None:
    j = worker.post("/api/addon/jobs/lease", json={"kinds": ["transcribe"]}).json()["job"]
    tid = worker.post(f"/api/addon/media/{j['subject']['media_id']}/derived", params={"filename": "transcript.json", "kind": "document"},
                      content=json.dumps({"language": "en", "segments": segments}).encode(), headers={"content-type": "application/json"}).json()["id"]
    assert worker.post(f"/api/addon/jobs/{j['id']}/complete", json={"result": {"transcript_media_id": tid}}).status_code == 200


def hand_back(c, worker: TestClient, data=b"CINEMATIC") -> dict:
    j = worker.post("/api/addon/jobs/lease", json={"kinds": ["cinematic"]}).json()["job"]
    assert j, "no cinematic job was queued"
    rec = j["subject"]["media_id"]
    m = worker.post(f"/api/addon/media/{rec}/derived", params={"filename": "cinematic-study.mp4", "kind": "recording", "title": "Cinematic"},
                    content=data, headers={"content-type": "video/mp4"}).json()
    r = worker.post(f"/api/addon/jobs/{j['id']}/cinematic-video", json={"media_id": m["id"], "report": {"version": "1", "sync": {"ok": True}, "secret": "x"}})
    assert r.status_code == 201, r.text
    worker.post(f"/api/addon/jobs/{j['id']}/complete", json={"result": {"media_id": m["id"]}})
    return {"job": j, "media_id": m["id"], **r.json()}


# ---- Settings -----------------------------------------------------------------------------------------------
def test_settings_default_to_studies_with_both_switches_off(owner):
    s = owner.get("/api/cinematic/settings").json()
    assert s["kinds"] == ["study"] and not s["auto_transcribe"] and not s["auto_recreate"] and s["can_edit"]
    assert s["types"] == ["service", "study", "special"] and not s["addon"] and not s["ai"]


def test_auto_recreate_turns_transcription_on_and_only_owners_and_admins_change_it(owner, app):
    s = owner.put("/api/cinematic/settings", json={"kinds": ["study", "special"], "auto_recreate": True}).json()
    assert s["kinds"] == ["study", "special"] and s["auto_recreate"] and s["auto_transcribe"] and s["since"]
    assert owner.put("/api/cinematic/settings", json={"kinds": ["nonsense"]}).status_code == 422
    from conftest import add_person, signed_in
    add_person(owner, "pro@example.org", "producer")
    pro = signed_in(app, "pro@example.org")
    assert pro.put("/api/cinematic/settings", json={"auto_recreate": False}).status_code == 403
    assert pro.get("/api/cinematic/settings").json()["can_edit"] is False


def test_the_cinematic_addon_is_included_and_reads_the_ai_drafts_key(owner, app):
    row = next(b for b in owner.get("/api/addons/bundled").json() if b["slug"] == "cinematic")
    assert row["installed"] and row["kinds"] == ["cinematic", "proofread"] and "approve" not in " ".join(row["scopes"])
    owner.put("/api/addons/bundled/ai-drafts/settings", json={"provider": "anthropic", "model": "m", "api_key": "sk-test"})
    worker = turn_on(owner, "cinematic")
    got = worker.get("/api/addon/settings").json()["settings"]
    assert got["provider"] == "anthropic" and got["api_key"] == "sk-test"  # entered once, under AI drafts
    assert owner.get("/api/cinematic/settings").json()["ai"] is True


# ---- Asking by hand ---------------------------------------------------------------------------------------------
def test_asking_needs_the_addon_and_goes_through_a_transcript_with_word_times(owner):
    no_check(owner)
    cid, media = service(owner)
    assert owner.post(f"/api/content/{cid}/cinematic").status_code == 409  # add-on off
    cine = turn_on(owner, "cinematic")
    assert "Transcripts" in owner.post(f"/api/content/{cid}/cinematic").json()["detail"]  # no transcript and no way to make one
    tw = turn_on(owner, "transcripts")
    st = owner.post(f"/api/content/{cid}/cinematic").json()
    assert st["transcribe_job"]["status"] == "queued" and st["job"] is None
    assert len(jobs(owner, "transcribe")) == 1
    finish_transcript(owner, tw)
    st = owner.get(f"/api/content/{cid}/cinematic").json()
    assert st["job"]["status"] == "queued" and st["transcript"]["words"]  # followed on by itself
    j = jobs(owner, "cinematic")[0]
    assert j["subject"] == {"content_id": cid, "media_id": media}
    look = j["payload"]["look"]
    assert look["title"] and look["kind"] == "study" and set(look["theme"]) == {"hero", "brand", "bg", "ink"}
    assert owner.post(f"/api/content/{cid}/cinematic").status_code == 409  # already being made
    assert cine  # (the add-on would now lease it)


def test_an_old_transcript_without_word_times_is_heard_again(owner):
    cid, media = service(owner)
    transcript(owner, media, NO_WORDS)
    turn_on(owner, "cinematic")
    turn_on(owner, "transcripts")
    st = owner.post(f"/api/content/{cid}/cinematic").json()
    assert st["transcript"] == {"id": st["transcript"]["id"], "words": False} and st["transcribe_job"]["status"] == "queued"


def test_a_transcript_with_words_goes_straight_to_the_cinematic_job(owner):
    no_check(owner)
    cid, media = service(owner)
    transcript(owner, media)
    turn_on(owner, "cinematic")
    st = owner.post(f"/api/content/{cid}/cinematic").json()
    assert st["job"]["status"] == "queued" and not jobs(owner, "transcribe")


# ---- The hand-back ------------------------------------------------------------------------------------------------
def test_the_video_comes_back_as_an_unapproved_draft_and_a_person_can_go_back_to_the_recording(owner):
    no_check(owner)
    cid, media = service(owner)
    transcript(owner, media)
    worker = turn_on(owner, "cinematic")
    owner.post(f"/api/content/{cid}/revisions/1/approve")
    owner.post(f"/api/content/{cid}/cinematic")
    got = hand_back(owner, worker)
    assert got["approved"] is False and got["rev"] == 2
    d = owner.get(f"/api/content/{cid}").json()
    r2 = d["revisions"][-1]
    assert r2["media_id"] == got["media_id"] and r2["author_kind"] == "addon" and not r2.get("approved")
    assert r2["data"]["cinematic"]["sync"] == {"ok": True} and "secret" not in r2["data"]["cinematic"]
    st = owner.get(f"/api/content/{cid}/cinematic").json()
    assert st["using"] == got["media_id"] and [v["id"] for v in st["versions"]] == [got["media_id"]]
    # the file is in use, so it can't be deleted while a revision needs it
    assert owner.delete(f"/api/library/{got['media_id']}").status_code == 409
    back = owner.put(f"/api/content/{cid}/cinematic/use", json={"media_id": None}).json()
    assert back["revisions"][-1]["media_id"] is None and back["revisions"][-1]["rev"] == 3
    again = owner.put(f"/api/content/{cid}/cinematic/use", json={"media_id": got["media_id"]}).json()
    assert again["revisions"][-1]["media_id"] == got["media_id"]
    assert owner.put(f"/api/content/{cid}/cinematic/use", json={"media_id": media}).status_code == 422  # only a cinematic version


def test_only_the_leased_job_can_hand_back_and_only_its_own_file(owner):
    no_check(owner)
    cid, media = service(owner)
    transcript(owner, media)
    worker = turn_on(owner, "cinematic")
    owner.post(f"/api/content/{cid}/cinematic")
    j = jobs(owner, "cinematic")[0]
    m = worker.post(f"/api/addon/media/{media}/derived", params={"filename": "cinematic.mp4", "kind": "recording"}, content=b"x").json()
    assert worker.post(f"/api/addon/jobs/{j['id']}/cinematic-video", json={"media_id": m["id"]}).status_code == 409  # not leased yet
    worker.post("/api/addon/jobs/lease", json={"kinds": ["cinematic"]})
    other = worker.post(f"/api/addon/media/{media}/derived", params={"filename": "notes.mp4", "kind": "recording"}, content=b"x").json()
    assert worker.post(f"/api/addon/jobs/{j['id']}/cinematic-video", json={"media_id": other["id"]}).status_code == 422


# ---- By itself -------------------------------------------------------------------------------------------------
def test_auto_picks_up_new_recordings_of_the_chosen_types_once(owner):
    no_check(owner)
    turn_on(owner, "cinematic")
    tw = turn_on(owner, "transcripts")
    old, _ = service(owner, "study")  # arrived before the switch: left alone
    owner.put("/api/cinematic/settings", json={"kinds": ["study"], "auto_recreate": True})
    with owner.app.state.session_factory() as db:  # the switch was turned on a moment after the old one arrived
        from urpostcore.models import ServerState
        row = db.get(ServerState, "cinematic:1")
        row.value = {**row.value, "since": (now() - timedelta(seconds=0)).isoformat()}
        db.commit()
    sid, smedia = service(owner, "service")  # a type nobody chose
    cid, media = service(owner, "study")
    assert tick(owner) == 1
    tj = jobs(owner, "transcribe")
    assert [j["subject"]["media_id"] for j in tj] == [media] and tj[0]["payload"]["cinematic_content_id"] == cid
    assert tick(owner) == 0  # once
    finish_transcript(owner, tw)
    cj = jobs(owner, "cinematic")
    assert [j["subject"]["content_id"] for j in cj] == [cid] and cj[0]["payload"]["by"] == "auto"
    assert tick(owner) == 0
    assert old and sid and smedia


def test_auto_transcribe_alone_writes_transcripts_but_no_cinematic_version(owner):
    turn_on(owner, "cinematic")
    turn_on(owner, "transcripts")
    owner.put("/api/cinematic/settings", json={"kinds": ["study"], "auto_transcribe": True})
    cid, media = service(owner, "study")
    assert tick(owner) == 1
    j = jobs(owner, "transcribe")[0]
    assert j["subject"] == {"media_id": media} and not j["payload"].get("cinematic_content_id")
    assert tick(owner) == 0 and not jobs(owner, "cinematic") and cid


def test_nothing_is_queued_with_the_switches_off(owner):
    turn_on(owner, "cinematic")
    turn_on(owner, "transcripts")
    service(owner, "study")
    assert tick(owner) == 0 and not jobs(owner, "transcribe")


def test_cinematic_work_waits_while_a_broadcast_is_near(owner, monkeypatch):
    from urpostcore import addons
    cid, media = service(owner)
    transcript(owner, media)
    worker = turn_on(owner, "cinematic")
    owner.post(f"/api/content/{cid}/cinematic")
    monkeypatch.setattr(addons, "broadcast_near", lambda db: "a service starts in 10 minutes")
    assert worker.post("/api/addon/jobs/lease", json={"kinds": ["cinematic"]}).json()["job"] is None


# ---- What airs -------------------------------------------------------------------------------------------------
@needs_ffmpeg
def test_approving_the_cinematic_revision_moves_the_broadcast_to_that_file(live, short_video):
    no_check(live)
    s = make_series(live, name="Tuesday study", kind="study")
    media = add_recording(live, short_video, "Tuesday study")
    cid = live.post("/api/content/from-media", json={"media_id": media, "series_id": s["id"]}).json()["id"]
    transcript(live, media)
    worker = turn_on(live, "cinematic")
    live.post(f"/api/content/{cid}/revisions/1/approve")  # it takes the schedule's next date at once
    with live.app.state.session_factory() as db:
        entry = db.query(CalendarEntry).filter(CalendarEntry.content_id == cid, CalendarEntry.status != "cancelled").one()
        assert db.query(Broadcast).filter(Broadcast.entry_id == entry.id).one().media_id == media
    live.post(f"/api/content/{cid}/cinematic")
    got = hand_back(live, worker, short_video.read_bytes())
    with live.app.state.session_factory() as db:  # not approved yet: the recording still airs
        assert db.query(Broadcast).filter(Broadcast.entry_id == entry.id).one().media_id == media
    assert live.post(f"/api/content/{cid}/revisions/{got['rev']}/approve").status_code == 200
    with live.app.state.session_factory() as db:
        b = db.query(Broadcast).filter(Broadcast.entry_id == entry.id).one()
        assert b.media_id == got["media_id"] and b.duration_s
        assert db.query(Job).filter(Job.kind == "cinematic").count() == 1
