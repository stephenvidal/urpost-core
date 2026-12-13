from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import add_person, signed_in
from urpostcore.platforms import OutItem, PostProvider, ProviderError, http
from urpostcore.platforms.facebook import FacebookPosts
from urpostcore.platforms.testing import TestProvider

AT = datetime(2026, 10, 25, 23, 30, tzinfo=timezone.utc)
WHEN = AT.isoformat()


class Scripted(PostProvider):
    """Behaves per channel name: 'ok', 'down' (retryable failure), 'refused' (final failure)."""

    key, label = "scripted", "Scripted"
    carries = frozenset({"text", "image", "video"})
    needs_login = False

    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    def send(self, ch, secrets, item: OutItem):
        self.calls.append((ch.name, item.text))
        if ch.name.startswith("down"):
            raise ProviderError("Platform is down", retryable=True)
        if ch.name.startswith("refused"):
            raise ProviderError("Not allowed", retryable=False)
        return {"external_id": f"id-{ch.name}", "url": f"https://x.invalid/{ch.name}"}

    def sent_to(self):
        return [name for name, _ in self.calls]


@pytest.fixture
def prov(app):
    pub = app.state.publisher
    pub.providers = {"scripted": Scripted(), "test": TestProvider(), "facebook": FacebookPosts()}
    pub.retry_delays_s = (0, 0)
    pub.clock = lambda: AT + timedelta(minutes=1)
    TestProvider.sent.clear()
    return pub.providers["scripted"]


def channel(c, name, provider="scripted"):
    r = c.post("/api/channels", json={"provider": provider, "name": name, "external_id": name, "token": "secret-token"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def scheduled(c, body="Join us Sunday", dest=(), when=WHEN):
    item = c.post("/api/content", json={"title": "Sunday", "body": body}).json()
    c.post(f"/api/content/{item['id']}/revisions/1/approve")
    e = c.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": when, "destinations": list(dest)})
    assert e.status_code == 201, e.text
    return item["id"], e.json()["id"]


def entry(c, eid):
    return next(e for e in c.get("/api/calendar").json() if e["id"] == eid)


def run(app, eid):
    pub = app.state.publisher
    assert pub.tick()["started"] == 1
    pub.wait(eid)


def test_due_entry_is_sent_once_with_a_receipt(owner, app, prov):
    a = channel(owner, "a")
    _, eid = scheduled(owner, dest=[a])
    run(app, eid)
    e = entry(owner, eid)
    assert e["status"] == "published"
    d = e["deliveries"][0]
    assert d["status"] == "sent" and d["url"] == "https://x.invalid/a" and d["attempts"] == 1
    assert app.state.publisher.tick() == {"held": 0, "started": 0}  # nothing is sent a second time
    assert prov.sent_to() == ["a"]


def test_a_claim_only_succeeds_once(owner, app, prov):
    a = channel(owner, "a")
    _, eid = scheduled(owner, dest=[a])
    pub = app.state.publisher
    assert pub.start(eid) is True
    assert pub.start(eid) is False
    pub.wait(eid)
    assert prov.sent_to() == ["a"]


def test_not_due_yet_is_not_sent(owner, app, prov):
    a = channel(owner, "a")
    scheduled(owner, dest=[a], when=(AT + timedelta(hours=1)).isoformat())
    assert app.state.publisher.tick() == {"held": 0, "started": 0}
    assert prov.calls == []


def test_missed_by_more_than_two_hours_is_held_not_sent(owner, app, prov):
    a = channel(owner, "a")
    _, eid = scheduled(owner, dest=[a])
    app.state.publisher.clock = lambda: AT + timedelta(hours=2, minutes=1)
    assert app.state.publisher.tick() == {"held": 1, "started": 0}
    e = entry(owner, eid)
    assert e["status"] == "held" and "2 hours" in e["note"]
    assert prov.calls == []
    # a person picks a new time and sends it again
    moved = owner.patch(f"/api/calendar/{eid}", json={"scheduled_at": (AT + timedelta(hours=3)).isoformat(), "status": "scheduled"})
    assert moved.json()["status"] == "scheduled"
    app.state.publisher.clock = lambda: AT + timedelta(hours=3, minutes=1)
    run(app, eid)
    assert entry(owner, eid)["status"] == "published"


def test_sends_the_approved_text_even_after_an_edit(owner, app, prov):
    a = channel(owner, "a")
    cid, eid = scheduled(owner, body="approved words", dest=[a])
    owner.post(f"/api/content/{cid}/revisions", json={"body": "unapproved rewrite"})
    run(app, eid)
    assert prov.calls == [("a", "approved words")]


def test_one_channel_failing_never_stops_the_others_and_retry_only_redoes_the_failed(owner, app, prov):
    good, bad, refused = channel(owner, "good"), channel(owner, "down-1"), channel(owner, "refused-1")
    _, eid = scheduled(owner, dest=[bad, good, refused])
    run(app, eid)
    e = entry(owner, eid)
    assert e["status"] == "partial" and "2 channels" in e["note"]
    by = {d["channel_id"]: d for d in e["deliveries"]}
    assert by[good]["status"] == "sent" and by[bad]["status"] == "failed" and by[refused]["status"] == "failed"
    # a final refusal is tried once; a retryable failure is tried three times
    assert prov.sent_to().count("refused-1") == 1 and prov.sent_to().count("down-1") == 3
    prov.calls.clear()
    assert owner.post(f"/api/calendar/{eid}/retry").status_code == 200
    app.state.publisher.wait(eid)
    assert "good" not in prov.sent_to()


def test_restart_mid_send_waits_for_a_person_and_never_resends_on_its_own(owner, app, prov):
    a = channel(owner, "a")
    _, eid = scheduled(owner, dest=[a])
    from urpostcore.models import CalendarEntry, Delivery

    with app.state.session_factory() as db:  # the server stopped right after writing "sending"
        entry_row = db.get(CalendarEntry, eid)
        entry_row.status = "publishing"
        db.add(Delivery(org_id=entry_row.org_id, entry_id=eid, channel_id=a, revision_id=entry_row.revision_id, status="sending", attempts=1))
        db.commit()
    assert app.state.publisher.recover_after_restart() == 1
    e = entry(owner, eid)
    assert e["deliveries"][0]["status"] == "unknown" and e["status"] == "failed"
    assert owner.post(f"/api/calendar/{eid}/retry").status_code == 200  # retry leaves "unknown" alone
    app.state.publisher.wait(eid)
    assert prov.calls == []
    r = owner.post(f"/api/calendar/{eid}/deliveries/{a}/resolve", json={"decision": "sent"})
    assert r.status_code == 200 and r.json()["status"] == "published"
    assert prov.calls == []


def test_resend_after_unknown_posts_again_only_when_a_person_says_so(owner, app, prov):
    a = channel(owner, "a")
    _, eid = scheduled(owner, dest=[a])
    from urpostcore.models import CalendarEntry, Delivery

    with app.state.session_factory() as db:
        row = db.get(CalendarEntry, eid)
        row.status = "publishing"
        db.add(Delivery(org_id=row.org_id, entry_id=eid, channel_id=a, revision_id=row.revision_id, status="sending"))
        db.commit()
    app.state.publisher.recover_after_restart()
    assert owner.post(f"/api/calendar/{eid}/deliveries/{a}/resolve", json={"decision": "resend"}).status_code == 200
    app.state.publisher.wait(eid)
    assert prov.sent_to() == ["a"] and entry(owner, eid)["status"] == "published"


def test_only_people_who_can_schedule_may_resolve_or_retry(owner, app, prov):
    a = channel(owner, "refused-a")
    _, eid = scheduled(owner, dest=[a])
    run(app, eid)
    add_person(owner, "v@example.org", "viewer")
    viewer = signed_in(app, "v@example.org")
    assert viewer.post(f"/api/calendar/{eid}/retry").status_code == 403
    assert viewer.post(f"/api/calendar/{eid}/deliveries/{a}/resolve", json={"decision": "sent"}).status_code == 403


def test_channels_never_expose_their_login(owner):
    cid = channel(owner, "a", provider="test")
    listed = owner.get("/api/channels").text
    assert "secret-token" not in listed and "sealed" not in listed
    assert owner.get("/api/channels").json()[0]["has_login"] is True
    assert cid


def test_channels_are_private_to_their_organization_and_role(owner, app):
    add_person(owner, "c@example.org", "contributor")
    contributor = signed_in(app, "c@example.org")
    assert contributor.post("/api/channels", json={"provider": "test", "name": "x"}).status_code == 403
    assert owner.post("/api/channels", json={"provider": "nope", "name": "x"}).status_code == 422


def test_media_the_channel_cannot_carry_is_skipped_not_failed(owner, app, prov):
    pub = app.state.publisher
    pub.providers["facebook"] = FacebookPosts()
    fb = channel(owner, "page", provider="facebook")
    ok = channel(owner, "ok")
    m = owner.post("/api/library", files={"file": ("a.mp4", b"x", "video/mp4")}, data={"kind": "recording"}).json()
    item = owner.post("/api/content", json={"title": "t", "body": "b", "media_id": m["id"]}).json()
    owner.post(f"/api/content/{item['id']}/revisions/1/approve")
    eid = owner.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": WHEN, "destinations": [fb, ok]}).json()["id"]
    run(app, eid)
    e = entry(owner, eid)
    by = {d["channel_id"]: d for d in e["deliveries"]}
    assert by[fb]["status"] == "skipped" and "video" in by[fb]["error"]
    assert by[ok]["status"] == "sent" and e["status"] == "published"


# ---- Facebook, against a fake Graph API ---------------------------------------------------------
@pytest.fixture
def graph():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if request.method == "GET" and path.endswith("/PAGE1"):
            tok = request.url.params.get("access_token")
            return httpx.Response(200, json={"id": "PAGE1" if tok == "good" else "OTHER", "name": "RORE Test"})
        if path.endswith("/feed"):
            return httpx.Response(200, json={"id": "PAGE1_99"})
        return httpx.Response(400, json={"error": {"message": "nope"}})

    http.set_transport(httpx.MockTransport(handler))
    yield seen
    http.set_transport(None)


def test_facebook_post_goes_to_the_page_feed_with_the_approved_text(owner, app, graph):
    app.state.publisher.retry_delays_s = ()
    app.state.publisher.clock = lambda: AT + timedelta(minutes=1)
    r = owner.post("/api/channels", json={"provider": "facebook", "name": "RORE", "external_id": "PAGE1", "token": "good"})
    cid = r.json()["id"]
    checked = owner.post(f"/api/channels/{cid}/check").json()
    assert checked["status"] == "connected" and checked["external_name"] == "RORE Test"
    _, eid = scheduled(owner, body="See you Sunday", dest=[cid])
    run(app, eid)
    d = entry(owner, eid)["deliveries"][0]
    assert d["status"] == "sent" and d["url"] == "https://www.facebook.com/PAGE1_99"
    post = next(q for q in graph if q.method == "POST")
    assert b"message=See+you+Sunday" in post.content
    assert "good" not in str(entry(owner, eid))  # the token never reaches a receipt


def test_a_login_for_a_different_account_is_refused(owner, graph):
    r = owner.post("/api/channels", json={"provider": "facebook", "name": "RORE", "external_id": "PAGE1", "token": "someone-elses"})
    checked = owner.post(f"/api/channels/{r.json()['id']}/check").json()
    assert checked["status"] == "error" and "points at" in checked["last_error"]


def test_an_unchecked_channel_is_not_sent_to_and_no_request_leaves(owner, app, graph):
    app.state.publisher.retry_delays_s = ()
    app.state.publisher.clock = lambda: AT + timedelta(minutes=1)
    cid = owner.post("/api/channels", json={"provider": "facebook", "name": "RORE", "external_id": "PAGE1", "token": "good"}).json()["id"]
    _, eid = scheduled(owner, dest=[cid])
    run(app, eid)
    d = entry(owner, eid)["deliveries"][0]
    assert d["status"] == "failed" and "Check RORE's login" in d["error"]
    assert [q for q in graph if q.method == "POST"] == []
    owner.post(f"/api/channels/{cid}/check")
    assert owner.post(f"/api/calendar/{eid}/retry").status_code == 200
    app.state.publisher.wait(eid)
    assert entry(owner, eid)["status"] == "published"


def test_decision_on_one_channel_does_not_retry_other_failures(owner, app, prov):
    from urpostcore.models import CalendarEntry, Delivery

    a, b, c = [channel(owner, name) for name in ("done", "check", "another")]
    _, eid = scheduled(owner, dest=[a, b, c])
    with app.state.session_factory() as db:
        booked = db.get(CalendarEntry, eid)
        booked.status = "publishing"
        for ch, status in [(a, "sent"), (b, "sending"), (c, "failed")]:
            db.add(Delivery(org_id=booked.org_id, entry_id=eid, channel_id=ch, revision_id=booked.revision_id,
                            status=status, attempts=1))
        db.commit()
    assert app.state.publisher.recover_after_restart() == 1
    current = entry(owner, eid)
    assert current["status"] == "partial" and "unconfirmed" in current["note"]
    path = f"/api/calendar/{eid}/deliveries"
    assert owner.post(f"{path}/{b}/resolve", json={"decision": "resend"}).status_code == 200
    app.state.publisher.wait(eid)
    assert prov.sent_to() == ["check"]
    current = entry(owner, eid)
    assert current["status"] == "partial"
    assert [(d["status"], d["attempts"]) for d in current["deliveries"]] == [("sent", 1), ("sent", 2), ("failed", 1)]
    assert owner.post(f"{path}/{b}/resolve", json={"decision": "resend"}).status_code == 409
    assert owner.post(f"{path}/{a}/resolve", json={"decision": "resend"}).status_code == 409
    assert owner.post(f"/api/calendar/{eid}/retry").status_code == 200
    app.state.publisher.wait(eid)
    assert prov.sent_to() == ["check", "another"]
    assert entry(owner, eid)["status"] == "published"
