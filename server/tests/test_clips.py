"""Clips: a clip draft's moment becomes a video on the clips add-on, and the video is part of what's approved."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import FFMPEG, needs_ffmpeg, setup_org
from test_addons import addon_client, make_token
from test_publishing import AT, WHEN
from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_memory_engine
from urpostcore.platforms import OutItem, PostProvider

sys.path.insert(0, str(Path(__file__).parents[2] / "addons" / "clips"))
import clips_addon as ca  # noqa: E402

SEGMENTS = [{"start": 0.0, "end": 4.0, "text": "Welcome, church."},
            {"start": 4.0, "end": 11.0, "text": "God is not finished with you. The same power that raised Christ lives in you."}]


@pytest.fixture
def keys(tmp_path):
    d = tmp_path / "keys"
    for slug in ("transcripts", "ai-drafts", "clips"):
        (d / slug).mkdir(parents=True)
    return d


@pytest.fixture
def app(tmp_path, keys):
    return create_app(Settings(_env_file=None, data_dir=tmp_path / "data", publisher=False, addon_keys_dir=keys), engine=make_memory_engine())


@pytest.fixture
def owner(app):
    return setup_org(TestClient(app))


def recording(owner, app, video: Path | None = None, transcript=True) -> int:
    data = video.read_bytes() if video else b"VIDEO"
    m = owner.post("/api/library", files={"file": ("sunday.mp4", data, "video/mp4")}, data={"kind": "recording", "title": "Sunday"}).json()
    if transcript:
        k = addon_client(app, make_token(owner, scopes=["media.attach"], kinds=(), name="Transcripts")["token"])
        r = k.post(f"/api/addon/media/{m['id']}/derived", params={"filename": "transcript.json", "kind": "document"},
                   content=json.dumps({"language": "en", "segments": SEGMENTS}).encode(), headers={"content-type": "application/json"})
        assert r.status_code == 201, r.text
    return m["id"]


def clip_post(owner, rec: int, start=4, end=11) -> int:
    r = owner.post("/api/content", json={"title": "Clip at 0:04", "body": "He isn't done yet.",
                                         "data": {"ai": {"part": "clip", "recording_id": rec, "start": start, "end": end}}})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def clips_on(owner, app) -> TestClient:
    assert owner.post("/api/addons/bundled/clips").json()["on"]
    return addon_client(app, (app.state.settings.addon_keys_dir / "clips" / "token").read_text())


def test_clips_are_an_included_addon_with_no_approval(owner):
    row = next(b for b in owner.get("/api/addons/bundled").json() if b["slug"] == "clips")
    assert row["installed"] and row["kinds"] == ["clip"] and "approve" not in " ".join(row["scopes"])


def test_making_the_video_needs_the_addon_and_a_sensible_cut(owner, app):
    rec = recording(owner, app)
    cid = clip_post(owner, rec)
    assert owner.post(f"/api/content/{cid}/clip", json={"start": 4, "end": 11}).status_code == 409  # not turned on
    clips_on(owner, app)
    assert owner.post(f"/api/content/{cid}/clip", json={"start": 4, "end": 6}).status_code == 422  # under 5 s
    assert owner.post(f"/api/content/{cid}/clip", json={"start": 0, "end": 400}).status_code == 422
    assert owner.post(f"/api/content/{cid}/clip", json={"start": 4, "end": 11, "format": "wide"}).status_code == 422
    plain = owner.post("/api/content", json={"body": "Just words"}).json()["id"]
    assert owner.post(f"/api/content/{plain}/clip", json={"start": 4, "end": 11}).status_code == 422
    r = owner.post(f"/api/content/{cid}/clip", json={"start": 4, "end": 11, "format": "square"})
    assert r.status_code == 201 and r.json()["status"] == "queued"


def test_a_newer_cut_replaces_one_that_is_waiting_or_rendering(owner, app):
    rec = recording(owner, app)
    cid = clip_post(owner, rec)
    k = clips_on(owner, app)
    first = owner.post(f"/api/content/{cid}/clip", json={"start": 4, "end": 11}).json()["job_id"]
    assert k.post("/api/addon/jobs/lease", json={"kinds": ["clip"]}).json()["job"]["id"] == first
    second = owner.post(f"/api/content/{cid}/clip", json={"start": 3, "end": 11}).json()["job_id"]
    jobs = {j["id"]: j for j in owner.get("/api/jobs").json()}
    assert jobs[first]["status"] == "canceled" and jobs[second]["status"] == "queued"
    assert k.post(f"/api/addon/jobs/{first}/heartbeat", json={}).status_code == 409  # the render stops
    assert k.post(f"/api/addon/jobs/{first}/clip-video", json={"media_id": rec}).status_code == 409


def test_heavy_clip_work_waits_while_a_broadcast_is_near(owner, app, monkeypatch):
    from urpostcore import addons

    rec = recording(owner, app)
    k = clips_on(owner, app)
    owner.post(f"/api/content/{clip_post(owner, rec)}/clip", json={"start": 4, "end": 11})
    monkeypatch.setattr(addons, "broadcast_near", lambda db: True)
    assert k.post("/api/addon/jobs/lease", json={"kinds": ["clip"]}).json()["job"] is None


def test_only_this_jobs_clip_can_come_back(owner, app):
    rec = recording(owner, app)
    cid = clip_post(owner, rec)
    k = clips_on(owner, app)
    jid = owner.post(f"/api/content/{cid}/clip", json={"start": 4, "end": 11}).json()["job_id"]
    k.post("/api/addon/jobs/lease", json={"kinds": ["clip"]})
    assert k.post(f"/api/addon/jobs/{jid}/clip-video", json={"media_id": rec}).status_code == 422  # the recording itself
    other = addon_client(app, make_token(owner, scopes=["jobs.work"], kinds=("clip",))["token"])
    assert other.post(f"/api/addon/jobs/{jid}/clip-video", json={"media_id": rec}).status_code == 403  # no drafts.create


class Capture(PostProvider):
    key, label = "capture", "Capture"
    carries = frozenset({"text", "image", "video"})
    needs_login = False
    sent: list[OutItem] = []

    def send(self, ch, secrets, item: OutItem):
        Capture.sent.append(item)
        return {"external_id": "x", "url": None}


@needs_ffmpeg
def test_the_video_is_rendered_drafted_and_posted_only_once_approved(owner, app, long_video):
    rec = recording(owner, app, long_video)
    cid = clip_post(owner, rec, 4, 11)
    k = clips_on(owner, app)
    owner.post(f"/api/content/{cid}/clip", json={"start": 4, "end": 11, "format": "vertical", "captions": True})
    assert ca.work_once(k, FFMPEG, str(Path(FFMPEG).with_name("ffprobe")))
    job = next(j for j in owner.get("/api/jobs").json() if j["kind"] == "clip")
    assert job["status"] == "succeeded", job["error"]
    assert job["result"]["captions"] is True and job["result"]["format"] == "vertical"

    item = owner.get(f"/api/content/{cid}").json()
    v1, v2 = item["revisions"]
    assert v2["author_kind"] == "addon" and v2["author_name"] == "Clips" and not v2["approved"]
    assert v2["body"] == v1["body"] and v2["data"]["ai"] == v1["data"]["ai"]
    poster = v2["data"]["clip"].pop("poster_id")
    assert v2["data"]["clip"] == {"start": 4.0, "end": 11.0, "format": "vertical", "captions": True, "style": "speaker", "pan": 0.5, "job_id": job["id"]}
    assert owner.get(f"/api/library/{poster}").json()["content_type"] == "image/jpeg"
    assert v2["thumbnail_id"] == poster  # the rendered frame is the clip's thumbnail until a person picks another
    video = owner.get(f"/api/library/{v2['media_id']}").json()
    assert video["kind"] == "clip" and video["parent_id"] == rec and video["content_type"] == "video/mp4"
    probe = subprocess.run([str(Path(FFMPEG).with_name("ffprobe")), "-v", "error", "-show_entries", "stream=width,height:format=duration",
                            "-of", "json", "-"], input=owner.get(f"/api/library/{v2['media_id']}/file").content, capture_output=True, check=True)
    info = json.loads(probe.stdout)
    assert {"width": 1080, "height": 1920} in [{k: s.get(k) for k in ("width", "height")} for s in info["streams"]]
    assert 6.5 < float(info["format"]["duration"]) < 7.5

    # A person changes the caption: the video stays with it, and the new words need approval again.
    owner.post(f"/api/content/{cid}/revisions", json={"body": "Not done with you yet."})
    v3 = owner.get(f"/api/content/{cid}").json()["revisions"][-1]
    assert v3["media_id"] == v2["media_id"] and v3["data"]["clip"] == {**v2["data"]["clip"], "poster_id": poster} and not v3["approved"]
    assert owner.delete(f"/api/library/{v2['media_id']}").status_code == 409  # a post still uses it

    owner.post(f"/api/content/{cid}/revisions/3/approve")
    pub = app.state.publisher
    pub.providers = {"capture": Capture()}
    pub.clock = lambda: AT + timedelta(minutes=1)
    ch = owner.post("/api/channels", json={"provider": "capture", "name": "c", "external_id": "c", "token": "t"}).json()["id"]
    eid = owner.post("/api/calendar", json={"content_id": cid, "rev": 3, "scheduled_at": WHEN, "destinations": [ch]}).json()["id"]
    Capture.sent.clear()
    assert pub.tick()["started"] == 1
    pub.wait(eid)
    sent = Capture.sent[0]
    assert sent.text == "Not done with you yet." and sent.media_kind == "video" and sent.media_filename.startswith("clip-0.04")


@needs_ffmpeg
def test_a_big_clip_goes_up_in_pieces_and_a_dropped_piece_resumes(owner, app, tmp_path, monkeypatch):
    from test_addons import upload
    m = upload(owner)
    c = addon_client(app, make_token(owner, kinds=("clip",))["token"])
    monkeypatch.setattr(ca, "PIECE", 1000)
    monkeypatch.setattr(ca, "ONE_REQUEST_MAX", 1500)
    monkeypatch.setattr(ca.time, "sleep", lambda s: None)
    big = tmp_path / "clip.mp4"
    big.write_bytes(bytes(range(256)) * 20)  # 5,120 bytes: six pieces
    real_put, calls = c.put, {"n": 0}

    def flaky(url, **kw):  # the connection dies on the third piece, after core already took it
        calls["n"] += 1
        r = real_put(url, **kw)
        if calls["n"] == 3:
            raise ca.httpx.ReadTimeout("lost the answer")
        return r

    monkeypatch.setattr(c, "put", flaky)
    got = ca._attach(c, m["id"], big, "clip.mp4", "clip", "A clip", "video/mp4")
    assert got["size"] == 5120 and got["parent_id"] == m["id"]
    assert c.get(f"/api/addon/media/{got['id']}/file").content == big.read_bytes()
    small = tmp_path / "poster.jpg"
    small.write_bytes(b"jpeg")  # small files still go as one request
    assert ca._attach(c, m["id"], small, "poster.jpg", "image", "Poster", "image/jpeg")["size"] == 4


def test_a_bad_recording_fails_with_plain_words_and_no_revision(owner, app):
    rec = recording(owner, app, transcript=False)  # five bytes, not a video
    cid = clip_post(owner, rec)
    k = clips_on(owner, app)
    owner.post(f"/api/content/{cid}/clip", json={"start": 4, "end": 11})
    assert ca.work_once(k, FFMPEG, str(Path(FFMPEG).with_name("ffprobe")))
    job = next(j for j in owner.get("/api/jobs").json() if j["kind"] == "clip")
    assert job["status"] == "failed" and "couldn't" in job["error"]
    assert len(owner.get(f"/api/content/{cid}").json()["revisions"]) == 1


def test_an_edit_keeps_the_moment_unless_new_data_is_given(owner, app):
    rec = recording(owner, app)
    cid = clip_post(owner, rec)
    owner.post(f"/api/content/{cid}/revisions", json={"body": "Edited"})
    assert owner.get(f"/api/content/{cid}").json()["revisions"][-1]["data"]["ai"]["start"] == 4
    owner.post(f"/api/content/{cid}/revisions", json={"body": "Plain", "data": {}})
    assert owner.get(f"/api/content/{cid}").json()["revisions"][-1]["data"] == {}


def test_caption_lines_are_short_and_in_clip_time():
    cues = ca.cues_between(SEGMENTS, 4, 11)
    assert cues[0][0] == 0.0 and cues[-1][1] == pytest.approx(7.0)
    assert all(len(t) <= 42 for _, _, t in cues) and "Welcome" not in " ".join(t for _, _, t in cues)
    assert ca.srt(cues).startswith("1\n00:00:00,000 --> ")
    assert ca.cues_between(SEGMENTS, 20, 30) == []


def test_portrait_pan(owner, app):
    cid = clip_post(owner, recording(owner, app))
    k = clips_on(owner, app)
    path = f"/api/content/{cid}/clip"
    assert owner.get(path + "-profile").json()["style"] == "speaker"
    for pan in (-0.01, 1.01):
        assert owner.post(path, json={"start": 4, "end": 11, "pan": pan}).status_code == 422
    assert owner.post(path, json={"start": 4, "end": 11, "pan": 0.17}).status_code == 201
    payload = k.post("/api/addon/jobs/lease", json={"kinds": ["clip"]}).json()["job"]["payload"]
    assert payload["pan"] == 0.17 and payload["style"] == "speaker"


@needs_ffmpeg
def test_study_portrait(owner, app, long_video):
    from test_series import make_series
    rec = recording(owner, app, long_video)
    series = make_series(owner, kind="study")
    service = owner.post("/api/content", json={"kind": "broadcast", "title": "Study", "body": "Lesson",
                                               "media_id": rec, "series_id": series["id"]})
    assert service.status_code == 201, service.text
    cid = clip_post(owner, rec)
    k = clips_on(owner, app)
    path = f"/api/content/{cid}/clip"
    assert owner.get(path + "-profile").json()["style"] == "study"
    assert owner.post(path, json={"start": 4, "end": 11, "pan": 0.13}).status_code == 201
    assert ca.work_once(k, FFMPEG, str(Path(FFMPEG).with_name("ffprobe")))
    job = next(j for j in owner.get("/api/jobs").json() if j["kind"] == "clip")
    assert job["status"] == "succeeded", job["error"]
    rev = owner.get(f"/api/content/{cid}").json()["revisions"][-1]
    assert not rev["approved"] and rev["data"]["clip"]["style"] == "study"
    assert rev["data"]["clip"]["pan"] == 0.5


@needs_ffmpeg
def test_dragging_across_the_frame_changes_the_render(tmp_path):
    src = tmp_path / "thirds.mkv"
    subprocess.run([FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i",
                    "color=green:s=960x540:d=1,drawbox=x=0:w=320:h=540:c=red:t=fill,drawbox=x=640:w=320:h=540:c=blue:t=fill",
                    "-c:v", "ffv1", str(src)], check=True)
    for pan, expected in [(0, 0), (0.5, 1), (1, 2)]:
        out = tmp_path / f"{pan}.mp4"
        args = ca.ffmpeg_args(src, out, 0, 0.2, "vertical", False, True, pan=pan)
        ca.render(FFMPEG, args, 0.2, tmp_path, lambda _: None)
        rgb = subprocess.check_output([FFMPEG, "-loglevel", "error", "-i", str(out), "-vf", "scale=1:1",
                                       "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
        assert rgb[expected] == max(rgb) and rgb[expected] > 100
