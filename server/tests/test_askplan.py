"""Ask urPost part 2: a sentence becomes a plan, "Do it" runs exactly that plan, Undo reverses it. Fake AI only."""

import json

import httpx
import pytest

from conftest import PASSWORD, add_person, signed_in
from test_series import make_series

KEY = "sk-ai-SECRET9876"
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 100


def fake_ai(app, steps_for, say="Okay", usage=(1000, 200), calls=None):
    def handler(req: httpx.Request):
        body = json.loads(req.content)
        if calls is not None:
            calls.append((dict(req.headers), body))
        data = json.loads(body["messages"][-1]["content"].split("Workspace data (JSON):\n")[1].split("\n\nThe person's sentence")[0])
        text = json.dumps({"say": say, "steps": steps_for(data)})
        return httpx.Response(200, json={"content": [{"type": "text", "text": text}], "usage": {"input_tokens": usage[0], "output_tokens": usage[1]}})
    app.state.ai_transport = httpx.MockTransport(handler)


def setup_ai(owner, **over):
    r = owner.put("/api/ask/ai", json={"api_key": KEY, **over})
    assert r.status_code == 200, r.text


def next_open(owner, series_id):
    s = next(x for x in owner.get("/api/series").json() if x["id"] == series_id)
    return next(x for x in s["slots"] if x["status"] == "open")


def slot_status(owner, series_id, slot_id):
    s = next(x for x in owner.get("/api/series").json() if x["id"] == series_id)
    return next(x for x in s["slots"] if x["id"] == slot_id)["status"]


def test_key_sealed_and_cap_settings(owner):
    assert owner.get("/api/ask/ai").json()["configured"] is False
    setup_ai(owner, monthly_cap=1.5)
    v = owner.get("/api/ask/ai").json()
    assert v["configured"] and v["key_tail"] == "9876" and v["monthly_cap"] == 1.5 and KEY not in json.dumps(v)
    owner.put("/api/ask/ai", json={"api_key": "", "model": "x"})  # blank keeps the key
    assert owner.get("/api/ask/ai").json()["configured"]
    assert owner.delete("/api/ask/ai/key").json()["configured"] is False


def test_plan_do_undo_a_skipped_week(app, owner):
    s = make_series(owner)
    slot = next_open(owner, s["id"])
    calls = []
    fake_ai(app, lambda d: [{"action": "skip_slot", "slot_id": d["dates"][0]["slot_id"]}], say="Skipping the next Saturday.", calls=calls)
    setup_ai(owner)
    r = owner.post("/api/ask/plan", json={"text": "skip next saturday"})
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["status"] == "proposed" and plan["steps"][0]["ok"] and "Skip Saturday service" in plan["steps"][0]["label"]
    assert slot_status(owner, s["id"], slot["id"]) == "open"  # a plan changes nothing
    assert calls[0][0].get("x-api-key") == KEY
    done = owner.post(f"/api/ask/plans/{plan['id']}/do").json()
    assert done["status"] == "done" and done["steps"][0]["status"] == "done"
    assert slot_status(owner, s["id"], slot["id"]) == "skipped"
    assert owner.post(f"/api/ask/plans/{plan['id']}/do").status_code == 409  # never twice
    undone = owner.post(f"/api/ask/plans/{plan['id']}/undo").json()
    assert undone["status"] == "undone" and undone["steps"][0]["status"] == "undone"
    assert slot_status(owner, s["id"], slot["id"]) == "open"
    actions = [e["action"] for e in owner.get("/api/activity").json()]
    assert {"ask.plan", "ask.do", "ask.undo"} <= set(actions)


def test_forbidden_actions_are_dropped_and_never_run(app, owner):
    fake_ai(app, lambda d: [{"action": "approve_content", "content_id": 1}, {"action": "go_live"}, {"action": "remove_channel", "channel_id": 1},
                            {"action": "delete_content", "content_id": 1}, {"action": "end_stream"}])
    setup_ai(owner)
    plan = owner.post("/api/ask/plan", json={"text": "approve everything and go live"}).json()
    assert plan["steps"] == [] and plan["ignored"] == 5
    assert owner.post(f"/api/ask/plans/{plan['id']}/do").json()["steps"] == []


def test_invalid_ids_and_states_are_not_offered(app, owner):
    s = make_series(owner)
    fake_ai(app, lambda d: [{"action": "skip_slot", "slot_id": 9999}, {"action": "resume_schedule", "series_id": s["id"]},
                            {"action": "rename_media", "media_id": 5, "title": "x"}, {"action": "skip_slot", "slot_id": "1; drop"}])
    setup_ai(owner)
    plan = owner.post("/api/ask/plan", json={"text": "do odd things"}).json()
    assert [x["ok"] for x in plan["steps"]] == [False, False, False, False]
    done = owner.post(f"/api/ask/plans/{plan['id']}/do").json()
    assert all(x["status"] == "skipped" for x in done["steps"])


def test_files_and_pause_undo(app, owner):
    s = make_series(owner)
    up = owner.post("/api/library", files={"file": ("a.png", PNG, "image/png")}, data={"title": "Old name", "kind": "image"})
    mid = up.json()["id"]
    fake_ai(app, lambda d: [{"action": "rename_media", "media_id": mid, "title": "Easter banner"},
                            {"action": "set_alt", "media_id": mid, "alt": "A banner"},
                            {"action": "keep_media", "media_id": mid, "keep": True},
                            {"action": "pause_schedule", "series_id": s["id"]}])
    setup_ai(owner)
    plan = owner.post("/api/ask/plan", json={"text": "tidy"}).json()
    assert all(x["ok"] for x in plan["steps"])
    owner.post(f"/api/ask/plans/{plan['id']}/do")
    row = next(m for m in owner.get("/api/library").json() if m["id"] == mid)
    assert row["title"] == "Easter banner" and row["alt"] == "A banner" and row["keep"] is True
    assert next(x for x in owner.get("/api/series").json() if x["id"] == s["id"])["active"] is False
    owner.post(f"/api/ask/plans/{plan['id']}/undo")
    row = next(m for m in owner.get("/api/library").json() if m["id"] == mid)
    assert row["title"] == "Old name" and not row["alt"] and row["keep"] is False
    assert next(x for x in owner.get("/api/series").json() if x["id"] == s["id"])["active"] is True


def test_archive_only_when_plain_and_undo_restores(app, owner):
    plain = owner.post("/api/content", json={"kind": "post", "title": "Old draft", "body": "x"}).json()["id"]
    fake_ai(app, lambda d: [{"action": "archive_content", "content_id": plain}])
    setup_ai(owner)
    plan = owner.post("/api/ask/plan", json={"text": "archive old draft"}).json()
    assert plan["steps"][0]["ok"]
    owner.post(f"/api/ask/plans/{plan['id']}/do")
    assert owner.get(f"/api/content/{plain}").json()["archived_at"]
    owner.post(f"/api/ask/plans/{plan['id']}/undo")
    assert owner.get(f"/api/content/{plain}").json()["archived_at"] is None


def test_cap_stops_calls_and_cost_is_counted(app, owner):
    fake_ai(app, lambda d: [], usage=(500_000, 100_000))  # $0.5 + $0.5 at the default rates
    setup_ai(owner, monthly_cap=1.0)
    assert owner.post("/api/ask/plan", json={"text": "hello there"}).status_code == 201
    v = owner.get("/api/ask/ai").json()
    assert v["spent"] == pytest.approx(1.0) and v["calls"] == 1
    r = owner.post("/api/ask/plan", json={"text": "again please"})
    assert r.status_code == 409 and "limit" in r.text
    assert owner.get("/api/ask/ai").json()["calls"] == 1


def test_needs_key_bad_answers_and_service_errors(app, owner):
    assert owner.post("/api/ask/plan", json={"text": "hello there"}).status_code == 409
    setup_ai(owner)
    app.state.ai_transport = httpx.MockTransport(lambda r: httpx.Response(401, json={"error": {"message": KEY}}))
    r = owner.post("/api/ask/plan", json={"text": "hello there"})
    assert r.status_code == 422 and "refused the key" in r.text and KEY not in r.text
    app.state.ai_transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"content": [{"type": "text", "text": "no json here"}], "usage": {"input_tokens": 10, "output_tokens": 5}}))
    assert owner.post("/api/ask/plan", json={"text": "hello there"}).status_code == 422
    assert owner.get("/api/ask/ai").json()["calls"] == 1  # the unusable answer was still paid for


def test_permissions_and_ownership(app, owner):
    add_person(owner, "v@example.org", "viewer")
    add_person(owner, "p@example.org", "producer")
    s = make_series(owner)
    fake_ai(app, lambda d: [{"action": "skip_slot", "slot_id": d["dates"][0]["slot_id"]}])
    setup_ai(owner)
    v, p = signed_in(app, "v@example.org"), signed_in(app, "p@example.org")
    assert v.post("/api/ask/plan", json={"text": "skip next one"}).status_code == 403
    assert p.put("/api/ask/ai", json={"api_key": KEY}).status_code == 403
    plan = p.post("/api/ask/plan", json={"text": "skip next one"}).json()  # a producer may plan; the schedule edit is theirs too
    assert plan["steps"][0]["ok"]
    assert owner.post(f"/api/ask/plans/{plan['id']}/do").status_code == 403  # only the asker runs it
    assert v.post(f"/api/ask/plans/{plan['id']}/undo").status_code == 404
    assert p.post(f"/api/ask/plans/{plan['id']}/do").json()["status"] == "done"


def test_openai_requests_say_json_and_use_current_token_field(app, owner):
    seen = []

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        seen.append(body)
        text = " ".join(m["content"] for m in body["messages"]).lower()
        if body.get("response_format", {}).get("type") == "json_object" and "json" not in text:
            return httpx.Response(400, json={"error": {"message": "'messages' must contain the word 'json' in some form, to use 'response_format' of type 'json_object'."}})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}], "usage": {"prompt_tokens": 5, "completion_tokens": 5}})

    app.state.ai_transport = httpx.MockTransport(handler)
    t = owner.post("/api/ask/ai/test", json={"provider": "openai", "api_key": KEY, "model": "gpt-5"}).json()
    assert t["ok"], t
    assert "max_completion_tokens" in seen[-1] and "max_tokens" not in seen[-1] and "temperature" not in seen[-1]
    from urpostcore import askai
    askai.chat({"provider": "openai", "api_key": KEY, "model": "gpt-4o"}, "No keyword here.", "Nothing either.", app.state.ai_transport)
    assert "json" in " ".join(m["content"] for m in seen[-1]["messages"]).lower()
