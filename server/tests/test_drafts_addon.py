"""Included add-ons (keys handed over by file, AI settings sealed in core) and the AI drafts add-on end to end
through the real API, with a fake AI. Nothing here reaches a real AI provider."""

import json
import sys
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import add_person, setup_org, signed_in
from test_addons import addon_client
from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_memory_engine
from urpostcore.models import CalendarEntry, ContentItem, Job, Revision, now

sys.path.insert(0, str(Path(__file__).parents[2] / "addons" / "drafts"))
sys.path.insert(0, str(Path(__file__).parents[2] / "addons" / "transcripts"))
import drafts_addon as da  # noqa: E402
import transcripts_addon as ta  # noqa: E402

SEGMENTS = [
    {"start": 0.0, "end": 30.0, "text": "Welcome, church. Open your Bibles to Acts chapter two."},
    {"start": 30.0, "end": 75.0, "text": "God is not finished with you. The same power that raised Christ lives in you."},
    {"start": 75.0, "end": 140.0, "text": "So this week, when fear knocks, let faith answer the door."},
]
ANSWER = {
    "titles": ["God Is Not Finished With You", "god is not finished with you", "Faith Answers the Door", "x" * 120],
    "description": "A message from Acts 2 about the power that lives in you.\n\nWatch and share.",
    "clips": [
        {"start": 30, "end": 75, "quote": "God is not finished with you.", "caption": "He isn't done yet. 🔥"},
        {"start": 75, "end": 130, "quote": "when fear knocks, let faith answer the door", "caption": "Let faith answer."},
        {"start": 0, "end": 40, "quote": "Turn to John 3:16", "caption": "Made up"},  # never said: left out
        {"start": 100, "end": 400, "quote": "", "caption": "Too long"},  # outside the recording: left out
    ],
}


class FakeAI:
    name = "fake:test"

    def __init__(self, answer=ANSWER, fail=None):
        self.answer, self.fail, self.calls = answer, fail, []

    def write(self, system, prompt, schema=None):
        self.calls.append((system, prompt))
        if self.fail:
            raise self.fail
        return json.dumps(self.answer)


@pytest.fixture
def keys(tmp_path):
    d = tmp_path / "keys"
    for slug in ("transcripts", "ai-drafts"):
        (d / slug).mkdir(parents=True)
    return d


@pytest.fixture
def app(tmp_path, keys):
    return create_app(Settings(_env_file=None, data_dir=tmp_path, publisher=False, addon_keys_dir=keys), engine=make_memory_engine())


def turn_on(owner, slug):
    r = owner.post(f"/api/addons/bundled/{slug}")
    assert r.status_code == 200, r.text
    return r.json()


def set_ai(owner, **kw):
    body = {"provider": "anthropic", "model": "", "api_key": "sk-ant-secret"} | kw
    r = owner.put("/api/addons/bundled/ai-drafts/settings", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def recording_with_transcript(app, owner, segments=None):
    t = turn_on(owner, "transcripts")
    assert t["on"]
    m = owner.post("/api/library", files={"file": ("sunday.mp4", b"VIDEO", "video/mp4")}, data={"kind": "recording", "title": "Sunday"}).json()
    assert owner.post("/api/jobs", json={"kind": "transcribe", "subject": {"media_id": m["id"]}}).status_code == 201  # nothing runs until asked
    key = (app.state.settings.addon_keys_dir / "transcripts" / "token").read_text()

    class Rec:
        def transcribe(self, path, on_segment):
            return "en", segments or SEGMENTS

    assert ta.work_once(addon_client(app, key), Rec())
    return m


def drafts_client(app):
    return addon_client(app, (app.state.settings.addon_keys_dir / "ai-drafts" / "token").read_text())


# ---- Included add-ons ---------------------------------------------------------------------------------
def test_turning_on_writes_the_key_only_to_the_addons_file(app, owner, keys):
    rows = {r["slug"]: r for r in owner.get("/api/addons/bundled").json()}
    assert rows["transcripts"]["installed"] and not rows["transcripts"]["on"]
    row = turn_on(owner, "transcripts")
    assert row["on"] and "token" not in row and row["kinds"] == ["transcribe"]
    path = keys / "transcripts" / "token"
    key = path.read_text()
    assert key.startswith("upa_") and path.stat().st_mode & 0o077 == 0
    assert addon_client(app, key).post("/api/addon/jobs/lease", json={}).status_code == 200
    assert key not in json.dumps(owner.get("/api/addons").json())
    # Turning it on again gives a fresh key and the old one stops working.
    turn_on(owner, "transcripts")
    assert addon_client(app, key).post("/api/addon/jobs/lease", json={}).status_code == 401
    # Turning it off removes the file and the key.
    newer = path.read_text()
    assert not owner.delete("/api/addons/bundled/transcripts").json()["on"]
    assert not path.exists() and addon_client(app, newer).post("/api/addon/jobs/lease", json={}).status_code == 401


def test_turning_off_from_the_list_also_removes_the_file(app, owner, keys):
    turn_on(owner, "ai-drafts")
    tid = owner.get("/api/addons").json()[0]["id"]
    owner.delete(f"/api/addons/{tid}")
    assert not (keys / "ai-drafts" / "token").exists()


def test_not_installed_on_this_server(tmp_path, client):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, publisher=False), engine=make_memory_engine())
    owner = setup_org(TestClient(app))
    assert not any(r["installed"] for r in owner.get("/api/addons/bundled").json())
    assert owner.post("/api/addons/bundled/transcripts").status_code == 409
    assert owner.post("/api/addons/bundled/nope").status_code == 404


def test_only_owners_and_admins_manage_them(app, owner):
    add_person(owner, "p@example.org", "producer")
    p = signed_in(app, "p@example.org")
    assert p.post("/api/addons/bundled/transcripts").status_code == 403
    assert p.put("/api/addons/bundled/ai-drafts/settings", json={"provider": "anthropic"}).status_code == 403


def test_the_ai_key_is_sealed_never_shown_and_only_the_drafts_addon_reads_it(app, owner):
    row = set_ai(owner)
    assert row["settings"] == {"provider": "anthropic", "model": "claude-opus-5-5", "base_url": "", "has_key": True, "ready": True,
                               "uses_ask_key": False}
    assert "sk-ant-secret" not in json.dumps(owner.get("/api/addons/bundled").json())
    with app.state.session_factory() as db:
        from urpostcore.models import AddonSetting, AuditEvent
        assert "sk-ant-secret" not in db.query(AddonSetting).one().sealed
        assert "sk-ant-secret" not in json.dumps([a.detail for a in db.query(AuditEvent).all()])
    # Saving without a key keeps it; switching provider without one drops it; "" removes it.
    assert set_ai(owner, api_key=None, model="claude-sonnet-5-5")["settings"]["has_key"]
    assert not set_ai(owner, provider="openai", api_key=None)["settings"]["has_key"]
    assert set_ai(owner, provider="openai", api_key="sk-oa")["settings"]["model"] == "gpt-5-mini"
    assert not set_ai(owner, provider="openai", api_key="")["settings"]["ready"]
    assert owner.put("/api/addons/bundled/ai-drafts/settings", json={"provider": "compatible", "base_url": "ftp://x"}).status_code == 422
    assert owner.put("/api/addons/bundled/transcripts/settings", json={"provider": "anthropic"}).status_code == 404
    set_ai(owner, provider="openai", api_key="sk-oa")
    turn_on(owner, "ai-drafts")
    turn_on(owner, "transcripts")
    got = drafts_client(app).get("/api/addon/settings").json()
    assert got["settings"]["api_key"] == "sk-oa" and got["org"]["name"] == "RORE"
    other = addon_client(app, (app.state.settings.addon_keys_dir / "transcripts" / "token").read_text())
    assert other.get("/api/addon/settings").json()["settings"] == {}
    # An AI drafts add-on connected by hand (running on another computer) reads the same saved settings; a hand-made
    # key for another job (or for nothing in particular) still gets none.
    mine = owner.post("/api/addons", json={"name": "Church PC drafts", "scopes": ["jobs.work", "drafts.create"], "kinds": ["draft"]}).json()["token"]
    assert addon_client(app, mine).get("/api/addon/settings").json()["settings"]["api_key"] == "sk-oa"
    plain = owner.post("/api/addons", json={"name": "Reader", "scopes": ["jobs.work"], "kinds": ["demo.describe"]}).json()["token"]
    assert addon_client(app, plain).get("/api/addon/settings").json()["settings"] == {}


def test_heavy_work_waits_while_a_broadcast_is_near_but_drafts_do_not(app, owner):
    m = recording_with_transcript(app, owner)
    turn_on(owner, "ai-drafts")
    tkey = (app.state.settings.addon_keys_dir / "transcripts" / "token").read_text()
    owner.post("/api/jobs", json={"kind": "transcribe", "subject": {"media_id": m["id"]}})  # done already: queue again by hand
    with app.state.session_factory() as db:
        c = ContentItem(org_id=1, kind="broadcast", title="Service", media_id=m["id"])
        db.add(c)
        db.flush()
        r = Revision(org_id=1, content_id=c.id, rev=1, body="x")
        db.add(r)
        db.flush()
        db.add(CalendarEntry(org_id=1, content_id=c.id, revision_id=r.id, scheduled_at=now() + timedelta(minutes=10), status="scheduled"))
        db.commit()
    assert addon_client(app, tkey).post("/api/addon/jobs/lease", json={"kinds": ["transcribe"]}).json()["job"] is None
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["video", "clips", "post"]}})
    assert drafts_client(app).post("/api/addon/jobs/lease", json={"kinds": ["draft"]}).json()["job"]["kind"] == "draft"


# ---- AI drafts ----------------------------------------------------------------------------------------
def test_a_finished_transcript_queues_nothing_and_a_draft_request_must_say_what_to_write(app, owner):
    m = recording_with_transcript(app, owner)
    assert [j["kind"] for j in owner.get("/api/jobs").json()] == ["transcribe"]  # nothing followed the transcript
    turn_on(owner, "ai-drafts")
    subject = {"media_id": m["id"]}
    assert owner.post("/api/jobs", json={"kind": "draft", "subject": subject}).status_code == 422  # no parts named
    assert owner.post("/api/jobs", json={"kind": "draft", "subject": subject, "payload": {"parts": []}}).status_code == 422
    assert owner.post("/api/jobs", json={"kind": "draft", "subject": subject, "payload": {"parts": ["video", "tweets"]}}).status_code == 422
    r = owner.post("/api/jobs", json={"kind": "draft", "subject": subject, "payload": {"parts": ["post", "video"]}})
    assert r.status_code == 201 and owner.get("/api/jobs").json()[0]["kind"] == "draft"


def test_only_the_items_asked_for_are_written(app, owner):
    m = recording_with_transcript(app, owner)
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["clips"]}})
    ai = FakeAI()
    assert da.work_once(drafts_client(app), lambda s: ai)
    job = owner.get("/api/jobs").json()[0]
    assert job["status"] == "succeeded" and job["result"]["parts"] == ["clips"] and job["result"]["article"] == "not asked for"
    items = owner.get("/api/content").json()
    assert [c["revisions"][0]["data"]["ai"]["part"] for c in items] == ["clip", "clip"]  # no video draft, no post
    assert len(ai.calls) == 1


def test_only_a_post_asks_the_ai_once_for_the_post(app, owner):
    m = recording_with_transcript(app, owner, [{"start": float(i), "end": i + 1.0, "text": "word " * 60} for i in range(0, 40)])
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["post"]}})
    ai = FakeAI()
    assert da.work_once(drafts_client(app), lambda s: ai)
    job = owner.get("/api/jobs").json()[0]
    assert job["status"] == "succeeded" and job["result"]["parts"] == ["post"] and owner.get("/api/content").json() == []  # the fake answer isn't a post, so none is written
    assert job["result"]["article"].startswith(("not written", "held"))


def test_drafts_wait_for_an_ai_key(app, owner):
    m = recording_with_transcript(app, owner)
    turn_on(owner, "ai-drafts")
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["video", "clips", "post"]}})
    ai = FakeAI()
    assert da.work_once(drafts_client(app), lambda s: ai) is False and not ai.calls
    assert owner.get("/api/jobs").json()[0]["status"] == "queued"


def test_drafts_from_a_transcript_are_checked_and_never_approved(app, owner):
    m = recording_with_transcript(app, owner)
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    job = owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["video", "clips", "post"]}}).json()  # "Write drafts"
    ai, seen = FakeAI(), {}
    assert da.work_once(drafts_client(app), lambda s: seen.update(s) or ai) is True
    assert seen["api_key"] == "sk-ant-secret"
    system, prompt = ai.calls[0]
    assert "RORE" in system and "[0:30] God is not finished" in prompt and "Recording: Sunday" in prompt
    done = next(j for j in owner.get("/api/jobs").json() if j["id"] == job["id"])
    assert done["status"] == "succeeded" and done["result"]["clips"] == 2 and done["result"]["notes"] == 2

    items = sorted(owner.get("/api/content").json(), key=lambda c: c["id"])
    assert len(items) == 3 and all(c["latest_approved_rev"] is None for c in items)
    video, *clips = items
    rev = video["revisions"][0]
    assert video["title"] == "God Is Not Finished With You" and video["media_id"] == m["id"]
    assert rev["author_kind"] == "addon" and rev["author_name"] == "AI drafts"
    assert rev["data"]["ai"]["title_options"] == ["Faith Answers the Door"]  # the duplicate and the 120-char one dropped
    assert len(rev["data"]["ai"]["notes"]) == 2
    assert [c["revisions"][0]["data"]["ai"]["start"] for c in clips] == [30, 75]
    assert clips[0]["revisions"][0]["body"] == "He isn't done yet. 🔥" and clips[0]["media_id"] is None
    assert all(c["revisions"][0]["data"]["ai"]["recording_id"] == m["id"] for c in items)


def test_an_ai_failure_says_what_to_fix_and_a_bad_key_is_not_retried(app, owner):
    m = recording_with_transcript(app, owner)
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["video", "clips", "post"]}})
    da.work_once(drafts_client(app), lambda s: FakeAI(fail=da.AIError("Couldn't reach Anthropic")))
    j = owner.get("/api/jobs").json()[0]
    assert j["status"] == "queued" and "reach Anthropic" in j["error"]
    with app.state.session_factory() as db:
        db.query(Job).filter_by(kind="draft").update({"not_before": None})
        db.commit()
    da.work_once(drafts_client(app), lambda s: FakeAI(fail=da.AIError("Anthropic refused the request (401)", retry=False)))
    assert owner.get("/api/jobs").json()[0]["status"] == "failed"
    assert owner.get("/api/content").json() == []


def test_no_transcript_fails_with_plain_words(app, owner):
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    m = owner.post("/api/library", files={"file": ("a.mp4", b"V", "video/mp4")}, data={"kind": "recording", "title": "A"}).json()
    owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["video", "clips", "post"]}})
    da.work_once(drafts_client(app), lambda s: FakeAI())
    j = owner.get("/api/jobs").json()[0]
    assert j["status"] == "failed" and "no transcript yet" in j["error"]


def test_the_drafts_key_cannot_approve_or_add_files(app, owner):
    m = recording_with_transcript(app, owner)
    turn_on(owner, "ai-drafts")
    c = drafts_client(app)
    d = c.post("/api/addon/drafts", json={"title": "T", "body": "b"}).json()
    assert c.post(f"/api/content/{d['content_id']}/revisions/1/approve").status_code == 401
    assert c.post(f"/api/addon/media/{m['id']}/derived", params={"filename": "x.txt"}, content=b"x").status_code == 403


def test_check_keeps_only_what_holds_up():
    titles, desc, clips, notes = da.check(ANSWER, SEGMENTS)
    assert titles == ["God Is Not Finished With You", "Faith Answers the Door"] and desc.startswith("A message")
    assert [(c["start"], c["end"]) for c in clips] == [(30.0, 75.0), (75.0, 130.0)]
    with pytest.raises(da.AIError):
        da.check({"titles": [], "description": "", "clips": []}, SEGMENTS)


def test_openai_request_asks_for_the_schema(app):
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["body"], seen["auth"] = json.loads(req.content), req.headers["authorization"]
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(ANSWER)}}]})

    w = da.OpenAIWriter("sk-oa", "gpt-5-mini", transport=httpx.MockTransport(handler))
    assert json.loads(w.write("sys", "hi"))["titles"]
    assert seen["auth"] == "Bearer sk-oa" and seen["body"]["response_format"]["json_schema"]["strict"] is True
    assert seen["body"]["max_completion_tokens"] >= 16000
    bad = da.OpenAIWriter("k", "m", transport=httpx.MockTransport(lambda r: httpx.Response(401, json={})))
    with pytest.raises(da.AIError) as e:
        bad.write("s", "p")
    assert e.value.retry is False and "k" not in str(e.value).split("(")[0]


def test_anthropic_request_uses_structured_output_and_fallbacks():
    sent = {}

    class Msg:
        stop_reason = "end_turn"
        content = [type("B", (), {"type": "text", "text": json.dumps(ANSWER)})()]

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return Msg()

    class Client:
        class beta:
            class messages:
                @staticmethod
                def stream(**kw):
                    sent.update(kw)
                    return Stream()

    w = da.AnthropicWriter("sk", "claude-opus-5-5", client=Client())
    assert json.loads(w.write("sys", "p"))["clips"]
    assert sent["model"] == "claude-opus-5-5" and sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["fallbacks"] == "default" and sent["betas"] == ["server-side-fallback-2026-07-01"]
    Msg.stop_reason = "refusal"
    with pytest.raises(da.AIError) as e:
        w.write("sys", "p")
    assert e.value.retry is False


def test_the_token_file_is_read_when_no_key_is_in_the_environment(tmp_path, monkeypatch):
    monkeypatch.delenv("URPOST_ADDON_TOKEN", raising=False)
    monkeypatch.setenv("URPOST_ADDON_TOKEN_FILE", str(tmp_path / "token"))
    assert da.current_token() == "" and ta.current_token() == ""
    (tmp_path / "token").write_text("upa_abc\n")
    assert da.current_token() == "upa_abc" and ta.current_token() == "upa_abc"


# ---- Quote posts and the midweek reminder (batch 2) --------------------------------------------------------------------
EXTRAS = {
    "quotes": [
        {"quote": "God is not finished with you.", "start": 31, "caption": "Hold on to this one this week."},
        {"quote": "when fear knocks, let faith answer the door", "start": 200, "caption": "Fear knocks. Faith answers."},
        {"quote": "God is not finished with you.", "start": 31, "caption": "A duplicate"},  # the same line twice: once
        {"quote": "Turn to John 3:16 and believe today", "start": 5, "caption": "Never said"},  # not in the transcript
        {"quote": "Welcome", "start": 0, "caption": "Too short"},
        {"quote": "God is not fin", "start": 31, "caption": "Cut mid-word"},  # part of a word is not a quote
    ],
    "reminder": {"text": "Fear knocks, faith answers. Join us Sunday at 11:00 AM. Bring a friend.", "hook": "Faith answers"},
}


def test_quote_posts_keep_only_lines_really_said_and_the_reminder_gets_the_next_service(app, owner):
    m = recording_with_transcript(app, owner)
    turn_on(owner, "ai-drafts")
    set_ai(owner)
    s = owner.post("/api/series", json={"name": "Sunday service", "weekday": 6, "time": "11:00"}).json()
    job = owner.post("/api/jobs", json={"kind": "draft", "subject": {"media_id": m["id"]}, "payload": {"parts": ["quotes", "reminder"]}}).json()
    nxt = job["payload"]["next_service"]
    assert nxt["name"] == "Sunday service" and "Sunday" in nxt["words"] and "11:00 AM" in nxt["words"]
    ai = FakeAI(EXTRAS)
    schemas = []
    ai.write = lambda system, prompt, schema=None: (schemas.append(schema), ai.calls.append((system, prompt)), json.dumps(EXTRAS))[2]
    assert da.work_once(drafts_client(app), lambda _: ai)
    assert len(ai.calls) == 1 and set(schemas[0]["required"]) == {"quotes", "reminder"}
    system = ai.calls[0][0]
    assert nxt["words"] in system and "word for word" in system
    done = next(j for j in owner.get("/api/jobs").json() if j["id"] == job["id"])
    assert done["status"] == "succeeded" and done["result"]["quotes"] == 2 and done["result"]["reminder"] is True
    items = sorted(owner.get("/api/content").json(), key=lambda c: c["id"])
    parts = [c["revisions"][0]["data"]["ai"]["part"] for c in items]
    assert parts == ["quote", "quote", "reminder"]
    q1, q2, rem = items
    assert q1["revisions"][0]["data"]["ai"]["quote"] == "God is not finished with you." and q1["revisions"][0]["data"]["ai"]["start"] == 30.0
    assert q2["revisions"][0]["data"]["ai"]["start"] == 75.0  # the time it is really said, not the one the AI gave
    assert q1["title"].startswith("Quote: God is not finished") and q1["revisions"][0]["body"] == "Hold on to this one this week."
    assert rem["title"] == "Reminder: Sunday service" and "Sunday at 11:00 AM" in rem["revisions"][0]["body"]
    assert all(c["latest_approved_rev"] is None for c in items) and s["id"]


def test_a_reminder_with_no_service_coming_leaves_a_gap_instead_of_a_time():
    quotes, reminder, notes = da.check_extras({"reminder": {"text": "Join us this Sunday!", "hook": "x"}}, SEGMENTS, when="")
    assert quotes == [] and reminder["text"] == "Join us this Sunday!"
    assert any("names no service time" in n for n in notes)
    _, ok, notes2 = da.check_extras({"reminder": {"text": "Join us [day and time].", "hook": "x"}}, SEGMENTS, when="")
    assert ok and not any("service time" in n for n in notes2)


def test_quotes_in_the_opening_are_left_out():
    quotes, _, notes = da.check_extras({"quotes": [{"quote": "Open your Bibles to Acts chapter two.", "start": 2, "caption": "c"},
                                                   {"quote": "let faith answer the door", "start": 80, "caption": "c"}]}, SEGMENTS, opening_s=30)
    assert [q["quote"] for q in quotes] == ["let faith answer the door"] and len(notes) == 1
