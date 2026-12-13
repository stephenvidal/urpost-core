"""Synthetic markers, the real app and a capturing mock provider. No calls to an AI service."""
import json

import pytest

from conftest import add_recording, approve_latest, needs_ffmpeg, schedule_live
from test_batch2 import DESCRIBED, SEGMENTS, service_with_transcript
from test_blackouts import bright_video, wait_prepared
from test_cinematic import transcript
from test_postai import fake_ai, with_key
from test_replace_recording import longer_video
from test_series import channel
from urpostcore import service_source

LINE = "Listen first and let your neighbour finish."
OFF_LIMITS = ["BEFORE_START", "HIDDEN_MARBLE", "COVERED_AMBER", "TRIMMED_VIOLET", "CROSSES_EDGE", "NO_END", "SECRET_WORD"]
WORDS = [
    {"start": 0, "end": 0.8, "text": "BEFORE_START"},
    {"start": 1.0, "end": 1.7, "text": LINE, "words": [{"text": "SECRET_WORD"}]},
    {"start": 1.8, "end": 2.3, "text": "CROSSES_EDGE"},
    {"start": 2.6, "end": 3.0, "text": "HIDDEN_MARBLE"},
    {"start": 4.4, "text": "NO_END"},
    {"start": 5.2, "end": 5.8, "text": "COVERED_AMBER"},
    {"start": 7.2, "end": 7.8, "text": "TRIMMED_VIOLET"},
]


def marked(marker):
    return [*WORDS, {"start": 6, "end": 7, "text": f"{marker} " + LINE * 5}]


def restrict(c, cid):
    path = f"/api/services/{cid}/airs"
    assert c.put(path, json={"expected_rev": 1, "start_s": 1, "end_s": 7, "blackouts": [{"start_s": 2, "end_s": 4}]}).status_code == 200
    assert approve_latest(c, cid) == 2
    assert c.post(f"/api/services/{cid}/hides", json={"start_s": 5, "end_s": 6, "note": "Never prompt with this note"}).status_code == 201
    wait_prepared()


@needs_ffmpeg
def test_the_exact_recording_and_only_permitted_speech_reach_service_ai(live, bright_video, longer_video):
    calls = []
    fake_ai(live.app, lambda s, u: {**DESCRIBED, "evidence": ["A fabricated quotation", LINE, "HIDDEN_MARBLE"]}, calls)
    with_key(live)
    cid = schedule_live(live, bright_video, [channel(live)], hours=120)["content_id"]
    path = f"/api/services/{cid}/airs"
    original = live.get(path).json()["video_id"]
    replacement = add_recording(live, longer_video, "Second recording")
    docs = {mid: transcript(live, mid, marked(tag)) for mid, tag in [(original, "SOURCE_BLUE"), (replacement, "SOURCE_YELLOW")]}
    restrict(live, cid)
    body = {"task": "describe", "content_id": cid}
    assert live.post("/api/postai", json={**body, "expected_rev": 1}).status_code == 409 and calls == []
    for rev, mid, right, wrong in ((2, original, "SOURCE_BLUE", "SOURCE_YELLOW"), (3, replacement, "SOURCE_YELLOW", "SOURCE_BLUE")):
        if rev == 3:
            assert live.put(f"/api/content/{cid}/recording", json={"media_id": replacement}).status_code == 200
            assert live.post("/api/postai", json=body).status_code == 409 and len(calls) == 1
            view = live.get(path).json()
            ok = {"review_key": view["review_key"], "timings_checked": True}
            assert live.post(f"/api/content/{cid}/revisions/3/approve", json=ok).status_code == 200
        result = live.post("/api/postai", json={**body, "expected_rev": rev})
        assert result.status_code == 200, result.text
        info = result.json()["source"]
        assert info["recording_id"] == mid and info["transcript_id"] == docs[mid] and info["rev"] == rev
        assert info["included"] == 2 and info["omitted"] == 6
        assert info["evidence"] == [{"start": 1.0, "end": 1.7, "text": LINE}]
        prompt = json.dumps(calls[-1])
        assert right in prompt and all(marker not in prompt for marker in [wrong, *OFF_LIMITS, "Never prompt with this note"])
    # The suggestions are still just suggestions.
    assert live.get(f"/api/content/{cid}").json()["latest_rev"] == 3


@needs_ffmpeg
def test_an_unapproved_change_cannot_remove_a_restriction_from_ai(live, bright_video):
    calls = []
    fake_ai(live.app, lambda s, u: DESCRIBED, calls)
    with_key(live)
    item = schedule_live(live, bright_video, [channel(live)], hours=120)
    cid = item["content_id"]
    mid = live.get(f"/api/content/{cid}").json()["media_id"]
    transcript(live, mid, marked("YES"))
    restrict(live, cid)
    path = f"/api/services/{cid}/airs"
    # Removing the approved start, end and blackout from the draft doesn't reveal anything yet.
    assert live.put(path, json={"start_s": None, "end_s": None, "blackouts": []}).status_code == 200
    body = {"task": "describe", "content_id": cid}
    assert live.post("/api/postai", json=body).status_code == 200
    assert all(marker not in json.dumps(calls[0]) for marker in OFF_LIMITS)
    assert live.put(path, json={"blackouts": [{"start_s": 0, "end_s": 12}]}).status_code == 200
    assert live.post("/api/postai", json=body).status_code == 409 and len(calls) == 1


def test_bad_or_untimed_lines_cannot_appear_in_an_ai_prompt(tmp_path):
    rules = service_source.Restrictions(start=1, end=7, hidden={(2, 4), (5, 6)})
    file = tmp_path / "transcript.json"
    file.write_text(json.dumps({"text": "SECRET", "segments": [None, False, *WORDS,
        {"start": 6, "end": float("nan"), "text": "SECRET"}, {"start": True, "end": 2, "text": "SECRET"},
        {"start": 4, "end": 5, "text": "Ending just at a boundary."}]}))
    segments, _ = service_source.read_segments(file, rules)
    assert [s["text"] for s in segments] == [LINE, "Ending just at a boundary."]
    assert "SECRET" not in json.dumps(segments)
    assert not rules.allows(1, 5) and rules.allows(1, 2) and rules.allows(6, 7)
    file.write_text('{"segments": "bad"}')
    with pytest.raises(service_source.Unavailable):
        service_source.read_segments(file, rules)


def test_stale_ai_output_discarded_if_an_edit_arrives_while_waiting(app, owner):
    c = service_with_transcript(app, owner, SEGMENTS)
    with_key(owner)

    def during_call(system, user):
        assert owner.post(f"/api/content/{c['id']}/revisions", json={"body": "Another editor"}).status_code == 201
        return DESCRIBED

    fake_ai(app, during_call)
    r = owner.post("/api/postai", json={"task": "describe", "content_id": c["id"]})
    assert r.status_code == 409 and DESCRIBED["titles"][0] not in r.text
    assert owner.get("/api/postai/status").json()["spent"] > 0


@needs_ffmpeg
def test_drafts_worker_gets_only_cleared_text_and_cannot_bridge_hidden_material(live, bright_video):
    from test_addons import addon_client, make_token
    from test_clips import clip_post
    from test_drafts_addon import FakeAI, da

    entry = schedule_live(live, bright_video, [channel(live)], hours=96)
    cid = entry["content_id"]
    mid = live.get(f"/api/content/{cid}").json()["media_id"]
    doc = transcript(live, mid, [{"start": 0, "end": 4, "text": LINE},
                                 {"start": 4.5, "end": 5.5, "text": "CROSSES_EDGE"},
                                 {"start": 5.5, "end": 6, "text": "SECRET_WORD"},
                                 {"start": 6, "end": 12, "text": "We can all listen first."}])
    token = make_token(live, scopes=["media.read", "drafts.create"], kinds=["draft"], name="Drafts")["token"]
    worker = addon_client(live.app, token)
    job = {"id": 929, "subject": {"media_id": mid}, "payload": {"parts": ["video", "clips"], "transcript_media_id": doc}}
    # A restriction added after the transcript and job were created is still applied when a worker reads it.
    assert live.post(f"/api/services/{cid}/hides", json={"start_s": 5, "end_s": 6}).status_code == 201
    wait_prepared()
    result = worker.get(f"/api/addon/media/{doc}/file")
    assert result.status_code == 200 and result.json()["omitted"] == 2
    assert worker.get(f"/api/addon/media/{mid}/file").status_code == 409
    ai = FakeAI({"titles": ["Listen first"], "description": LINE,
                 "clips": [{"start": 1, "end": 11.5, "caption": LINE, "quote": LINE}]})
    made = da.handle(worker, job, ai, "Grace")
    assert not made["clips"] and len(made["content_ids"]) == 1
    assert all(x not in json.dumps(ai.calls) for x in ("SECRET_WORD", "CROSSES_EDGE"))
    item = live.get(f"/api/content/{made['content_ids'][0]}").json()
    assert item["latest_approved_rev"] is None and item["media_id"] is None
    make_token(live, kinds=["clip"], name="Clips")
    post = clip_post(live, mid)
    route = f"/api/content/{post}/clip"
    assert live.post(route, json={"start": 0, "end": 11}).status_code == 409
    assert live.post(route, json={"start": 6, "end": 11}).status_code == 201
