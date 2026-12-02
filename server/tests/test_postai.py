"""AI help when writing a post, and content plans. Fake AI only: no real AI service is called."""

from __future__ import annotations

import json
from datetime import timedelta

import httpx

from conftest import PASSWORD, add_person, signed_in
from test_brand import RORE, approve, start
from test_publishing import AT, Scripted
from urpostcore import models

KEY = "sk-ai-POSTS1234"


def fake_ai(app, answer, calls=None, usage=(800, 300)):
    """``answer(system, user)`` returns the dict the AI 'says'."""
    def handler(req: httpx.Request):
        body = json.loads(req.content)
        if calls is not None:
            calls.append(body)
        text = json.dumps(answer(body["system"], body["messages"][-1]["content"]))
        return httpx.Response(200, json={"content": [{"type": "text", "text": text}], "usage": {"input_tokens": usage[0], "output_tokens": usage[1]}})
    app.state.ai_transport = httpx.MockTransport(handler)


def with_key(owner, **over):
    assert owner.put("/api/ask/ai", json={"api_key": KEY, **over}).status_code == 200


OPTIONS = {"options": [
    {"label": "Short", "hook": "This Sunday, come as you are.", "text": "This Sunday, come as you are. Worship starts at [service time].\n\n#Church #Sunday #Faith #Worship #Hope"},
    {"label": "Warm", "hook": "We saved you a seat.", "text": "We saved you a seat! It will be an amazing morning together."},
    {"label": "", "hook": "", "text": ""},  # empty: dropped
], "hashtags": ["#TribeOfFire", "Sunday Service", "#a"]}


def test_status_says_whether_ai_can_be_offered(app, owner):
    s = owner.get("/api/postai/status").json()
    assert s["configured"] is False and s["brand_rev"] is None and any(g["id"] == "invite" for g in s["goals"])
    with_key(owner)
    assert owner.get("/api/postai/status").json()["configured"] is True
    assert KEY not in owner.get("/api/postai/status").text


def test_write_gives_checked_options_in_the_brand_voice_and_changes_nothing(app, owner):
    approve(owner, start(owner, **RORE))
    with_key(owner)
    calls = []
    fake_ai(app, lambda s, u: OPTIONS, calls)
    before = owner.get("/api/content").json()
    r = owner.post("/api/postai", json={"task": "write", "idea": "Invite people to Sunday worship", "platforms": ["instagram"],
                                        "plan": {"goal": "invite", "brief": "New families", "starts_on": "2026-12-03", "ends_on": "2026-12-06"}})
    assert r.status_code == 200, r.text
    out = r.json()
    assert len(out["options"]) == 2 and out["brand_rev"] == 1
    first, second = out["options"]
    # hashtags the AI put in the words come off; the brand says "few", so at most three go back
    assert "#Church" not in first["text"] and first["tags"] == ["#Church", "#Sunday", "#Faith"]
    assert first["gaps"] == ["[service time]"]  # a fact the AI wasn't given is a gap to fill, never invented
    assert second["avoid"] == ["amazing"] and "amazing" in second["text"]  # noted, never rewritten
    assert second["label"] == "Warm"
    assert out["hashtags"] == ["#TribeOfFire", "#SundayService"]  # cleaned; too-short tags dropped
    system = calls[0]["system"]
    assert "Realms of Revelation Ecclesia" in system and "Never use these words or phrases: amazing" in system
    assert "invite people to come" in system and "New families" in system and "December 3" in system
    assert "Instagram: the first line must stop the scroll" in system and "Never invent" in system
    assert owner.get("/api/content").json() == before  # only shown: nothing saved
    v = owner.get("/api/ask/ai").json()
    assert v["calls"] == 1 and v["spent"] > 0
    with app.state.session_factory() as db:
        line = db.query(models.AuditEvent).filter(models.AuditEvent.action == "postai.write").one()
        assert "Sunday" not in json.dumps(line.detail)  # the audit says what kind of help, never the words


def test_rewrite_hooks_hashtags_and_versions(app, owner):
    with_key(owner)

    def answer(system, user):
        if "Rewrite this post" in user:
            assert "Make it shorter" in user and "Mention parking" in user
            return {"text": "Join us Sunday.\n#Church", "note": "Shorter"}
        if "first lines" in user:
            return {"hooks": ["One", "Two", "", "Three"]}
        if "hashtags for this post" in user:
            return {"hashtags": ["#One", "#Two", "#Three", "#Four", "#Five", "#Six", "#Seven", "#Eight", "#Nine"]}
        assert "Instagram" in user and "YouTube" in user
        return {"versions": {"instagram": "x " * 1500, "youtube": "Sunday worship", "facebook": "not asked for"}, "hashtags": ["#Church"]}
    fake_ai(app, answer)
    text = "Join us this Sunday for worship and a warm welcome."
    r = owner.post("/api/postai", json={"task": "rewrite", "text": text, "how": "shorter", "hint": "Mention parking"}).json()
    assert r["text"] == "Join us Sunday." and r["tags"] == ["#Church"] and r["note"] == "Shorter"
    assert owner.post("/api/postai", json={"task": "hooks", "text": text}).json()["hooks"] == ["One", "Two", "Three"]
    assert len(owner.post("/api/postai", json={"task": "hashtags", "text": text}).json()["hashtags"]) == 8
    v = owner.post("/api/postai", json={"task": "versions", "text": text, "platforms": ["instagram", "youtube"]}).json()["versions"]
    assert set(v) == {"instagram", "youtube"}
    assert len(v["instagram"]["text"]) <= 2200 and v["instagram"]["text"].endswith("…")  # fits Instagram's limit


def test_who_may_ask_and_the_limits(app, owner):
    fake_ai(app, lambda s, u: OPTIONS)
    body = {"task": "write", "idea": "Sunday worship"}
    assert owner.post("/api/postai", json=body).status_code == 409  # no key yet
    with_key(owner, monthly_cap=0.0)
    r = owner.post("/api/postai", json=body)
    assert r.status_code == 409 and "limit" in r.json()["detail"]
    with_key(owner, monthly_cap=2.0)
    add_person(owner, "c@example.org", "contributor")
    add_person(owner, "v@example.org", "viewer")
    assert signed_in(app, "c@example.org").post("/api/postai", json=body).status_code == 200
    assert signed_in(app, "v@example.org").post("/api/postai", json=body).status_code == 403
    assert owner.post("/api/postai", json={"task": "rewrite", "text": "Some words here"}).status_code == 422  # how?
    assert owner.post("/api/postai", json={"task": "versions", "text": "Some words here"}).status_code == 422  # where?
    assert owner.post("/api/postai", json={"task": "approve", "text": "x"}).status_code == 422  # no such help
    fake_ai(app, lambda s, u: {"nothing": True})
    assert owner.post("/api/postai", json=body).status_code == 422


def test_a_post_belongs_to_a_plan_and_the_plan_guides_the_ai(app, owner):
    with_key(owner)
    r = owner.post("/api/content", json={"title": "Advent invite", "body": "Come", "plan": {"goal": "invite", "brief": "Neighbours", "starts_on": "2026-12-03", "ends_on": "2026-12-20", "channels": ["facebook"]}})
    assert r.status_code == 201, r.text
    c = r.json()
    p = c["content_plan"]
    assert p["kind"] == "single" and p["goal"] == "invite" and p["name"] == "Advent invite" and p["items"] == 1
    assert (p["starts_on"], p["ends_on"], p["channels"]) == ("2026-12-03", "2026-12-20", ["facebook"])
    # a post with nothing said about a plan still gets its own
    plain = owner.post("/api/content", json={"title": "Plain", "body": "x"}).json()
    assert plain["content_plan"]["goal"] == "other"
    # a second post can join the same plan (how a campaign will hold many)
    two = owner.post("/api/content", json={"title": "Second", "body": "y", "plan_id": p["id"]}).json()
    assert two["content_plan"]["id"] == p["id"] and two["content_plan"]["items"] == 2
    assert owner.patch(f"/api/plans/{p['id']}", json={"goal": "nope"}).status_code == 422
    assert owner.patch(f"/api/plans/{p['id']}", json={"starts_on": "2026-12-30"}).status_code == 422  # after it ends
    assert owner.patch(f"/api/plans/{p['id']}", json={"brief": "Families nearby"}).json()["brief"] == "Families nearby"
    calls = []
    fake_ai(app, lambda s, u: {"text": "Come along", "note": ""}, calls)
    assert owner.post("/api/postai", json={"task": "rewrite", "text": "Come", "how": "warmer", "content_id": c["id"]}).status_code == 200
    assert "Families nearby" in calls[0]["system"] and "invite people to come" in calls[0]["system"]
    assert "Title: Advent invite" in calls[0]["messages"][0]["content"]
    # another organization never sees the plan
    from urpostcore.security import hash_password
    with app.state.session_factory() as db:
        org, user = models.Organization(slug="other", name="Other"), models.User(email="x@other.org", password_hash=hash_password(PASSWORD))
        db.add_all([org, user])
        db.flush()
        db.add(models.Membership(org_id=org.id, user_id=user.id, role="owner"))
        db.commit()
    other = signed_in(app, "x@other.org")
    assert other.get(f"/api/plans/{p['id']}").status_code == 404 and other.get("/api/plans").json() == []
    assert other.patch(f"/api/plans/{p['id']}", json={"brief": "x"}).status_code == 404


def test_platform_versions_are_approved_with_the_post_and_each_channel_gets_its_own(app, owner):
    bad = owner.post("/api/content", json={"title": "t", "body": "b", "data": {"versions": {"myspace": "x"}}})
    assert bad.status_code == 422
    long = owner.post("/api/content", json={"title": "t", "body": "b", "data": {"versions": {"instagram": "x" * 2201}}})
    assert long.status_code == 422 and "2,200" in long.json()["detail"]

    pub = app.state.publisher
    fb, ig = Scripted(), Scripted()
    pub.providers = {"facebook": fb, "instagram": ig}
    pub.retry_delays_s = (0, 0)
    pub.clock = lambda: AT + timedelta(minutes=1)
    ids = []
    for prov in ("facebook", "instagram"):
        with app.state.session_factory() as db:
            org = db.query(models.Organization).one()
            ch = models.Channel(org_id=org.id, provider=prov, name=prov, status="connected")
            db.add(ch)
            db.commit()
            ids.append(ch.id)
    c = owner.post("/api/content", json={"title": "Sunday", "body": "Main words", "data": {"versions": {"instagram": "Instagram words"}}}).json()
    # an edit that leaves data out keeps the versions; it needs approval again like any edit
    c = owner.post(f"/api/content/{c['id']}/revisions", json={"body": "Main words, edited"}).json()
    assert c["revisions"][-1]["data"]["versions"] == {"instagram": "Instagram words"}
    owner.post(f"/api/content/{c['id']}/revisions/2/approve")
    e = owner.post("/api/calendar", json={"content_id": c["id"], "rev": 2, "scheduled_at": AT.isoformat(), "destinations": ids})
    assert e.status_code == 201, e.text
    assert pub.tick()["started"] == 1
    pub.wait(e.json()["id"])
    assert fb.calls == [("facebook", "Main words, edited")] and ig.calls == [("instagram", "Instagram words")]
