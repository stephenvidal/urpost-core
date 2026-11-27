"""A new team member's first service, end to end, the way Hermes task 006 runs it on production but with fakes:
invite link → own password → a streambox recording → its R2 copy → a generated picture as the thumbnail → an Admin
approves → scheduled 5 minutes ahead → pre-flight → live on a test channel → receipt → transcript."""

import base64
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from conftest import broadcast_done, needs_ffmpeg, wait_until
from test_addons import addon_client
from test_streambox import T0, FakeR2, box, push, save_r2, standing_key  # noqa: F401  (box is a fixture)
from test_transcripts_addon import Fake as FakeSpeech, token as transcripts_token

sys.path.insert(0, str(Path(__file__).parents[2] / "addons" / "transcripts"))
import transcripts_addon as ta  # noqa: E402

pytestmark = needs_ffmpeg
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 300


def test_a_new_producer_takes_a_streambox_recording_live_five_minutes_after_scheduling(box, tmp_path, short_video):
    app, owner = box.app, box
    # The Admin's one-time setup: R2, AI pictures, transcripts, a test channel.
    r2 = FakeR2()
    save_r2(owner)
    app.state.streambox.r2_for = lambda db, org: __import__("urpostcore.r2", fromlist=["x"]).client(
        app.state.settings, db, app.state.box, org, transport=r2.transport)
    prompts = []
    app.state.image_transport = httpx.MockTransport(lambda req: (prompts.append(json.loads(req.content)["prompt"]), httpx.Response(
        200, json={"data": [{"b64_json": base64.b64encode(PNG).decode()}]}))[1])
    owner.put("/api/studio/images", json={"api_key": "sk-test-0006"})
    worker = transcripts_token(owner)
    ch = owner.post("/api/channels", json={"provider": "test", "name": "Rehearsal test"}).json()["id"]
    assert owner.post(f"/api/channels/{ch}/check").status_code == 200

    # 1. The invite link, opened in a browser that has never signed in.
    inv = owner.post("/api/people/invites", json={"email": "producer-006@example.org", "name": "Test Producer", "role": "producer"}).json()
    me = TestClient(app)
    token = inv["path"].split("invite=")[1]
    assert me.get(f"/api/invites/{token}").json()["role"] == "producer"
    assert me.post(f"/api/invites/{token}/accept", json={"name": "Test Producer", "password": "first-password-006"}).status_code == 200
    steps = {s["key"]: s for s in me.get("/api/getstarted").json()["steps"]}
    assert steps["schedule"]["can"] and steps["recording"]["can"] and not steps["channels"]["can"]
    assert steps["channels"]["done"] is False  # a Test channel never counts as a place to go live
    assert me.post("/api/auth/password", json={"current": "first-password-006", "new": "second-password-006"}).status_code == 200

    # 2. The streambox pushes; the recording is filed and copied to R2.
    k = standing_key(owner)
    push(owner, k["id"], T0, tmp_path, short_video)
    feed = owner.get("/api/streambox").json()["feeds"][0]
    assert feed["r2"] == "copied", feed
    media_id = feed["media_id"]
    copied = next(iter(r2.objects.values()))
    assert len(copied) == next(m for m in me.get("/api/library").json() if m["id"] == media_id)["size"]

    # 3. A picture from the AI pictures service, used as the service's thumbnail.
    pic = me.post("/api/studio/images/generate", json={"prompt": "Warm abstract light rays, no text", "shape": "landscape"}).json()["items"][0]
    assert pic["generated"] and "light rays" in prompts[0]
    item = me.post("/api/content", json={"kind": "broadcast", "title": "New member test", "body": "Test service.", "media_id": media_id}).json()
    rev = me.post(f"/api/content/{item['id']}/revisions", json={"body": "Test service.", "thumbnail_id": pic["id"]}).json()["latest_rev"]

    # 4. Only an Admin approves.
    assert me.post(f"/api/content/{item['id']}/revisions/{rev}/approve").status_code == 403
    assert owner.post(f"/api/content/{item['id']}/revisions/{rev}/approve").status_code == 200

    # 5. Scheduled to go live 5 minutes from now, checked, and started by the clock.
    at = datetime.now(timezone.utc) + timedelta(minutes=5)
    r = me.post("/api/calendar", json={"content_id": item["id"], "rev": rev, "scheduled_at": at.isoformat(), "destinations": [ch], "privacy": "unlisted"})
    assert r.status_code == 201, r.text
    entry = r.json()
    assert entry["live"] is True
    assert me.post(f"/api/broadcasts/{entry['id']}/checks").status_code == 202
    checks = wait_until(lambda: (b := me.get(f"/api/broadcasts/{entry['id']}").json())["checks"] and b["checks"], 60)
    assert all(c.get("ok") for c in checks.values()), checks
    bc = app.state.broadcaster
    bc.clock = lambda: at - timedelta(minutes=4)
    bc.tick()
    bc.clock = lambda: at
    assert bc.tick()["started"] == 1
    done = broadcast_done(me, entry["id"])
    assert done["status"] == "completed" and {d["status"] for d in done["destinations"]} == {"ended"}
    cal = next(e for e in me.get("/api/calendar").json() if e["id"] == entry["id"])
    assert cal["status"] == "published" and {d["status"] for d in cal["deliveries"]} == {"sent"}

    # 6. What aired becomes a transcript, asked for by the producer.
    assert me.post("/api/jobs", json={"kind": "transcribe", "subject": {"media_id": media_id}}).status_code == 201
    assert ta.work_once(addon_client(app, worker["token"]), FakeSpeech()) is True
    kids = sorted(m["filename"] for m in me.get("/api/library").json() if m["parent_id"] == media_id)
    assert kids == ["captions.srt", "captions.vtt", "transcript.json"]

    # 7. Every send named only the test channel.
    lines = owner.get("/api/activity?limit=500").json()
    assert "person.joined" in [e["action"] for e in lines]
    assert all(e.get("detail", {}).get("channel_id") in (None, ch) for e in lines)
