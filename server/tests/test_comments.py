"""Live comments in the control room: off until a person turns them on, quota-aware, prayer requests, sent once."""
import json
import time

import httpx
import pytest

from conftest import add_person, needs_ffmpeg, schedule_live, PASSWORD
from urpostcore import comments
from urpostcore.models import Broadcast, BroadcastDestination, Channel, now as utcnow
from urpostcore.platforms import http
from test_alerts import TOKEN

pytestmark = needs_ffmpeg


class Fake:
    def __init__(self):
        self.chat_calls, self.sent, self.pages = 0, [], 0
        self.posted, self.post_status = [], 200
        self.items = [
            {"id": "m1", "snippet": {"type": "textMessageEvent", "publishedAt": "2026-11-29T15:01:00Z", "textMessageDetails": {"messageText": "Good morning church"}}, "authorDetails": {"displayName": "Grace Moore"}},
            {"id": "m2", "snippet": {"type": "textMessageEvent", "publishedAt": "2026-11-29T15:02:00Z", "textMessageDetails": {"messageText": "Please pray for my mother, she has surgery Tuesday"}}, "authorDetails": {"displayName": "Tanya Rivers"}},
            {"id": "m3", "snippet": {"type": "superChatEvent"}, "authorDetails": {"displayName": "X"}},
        ]

    def handle(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "at"})
        if host == "api.telegram.org":
            self.sent.append(json.loads(req.content))
            return httpx.Response(200, json={"ok": True})
        if path.endswith("/liveBroadcasts"):
            return httpx.Response(200, json={"items": [{"snippet": {"liveChatId": "chat-1"}}]})
        if path.endswith("/liveChat/messages") and req.method == "POST":
            self.posted.append(json.loads(req.content))
            if self.post_status != 200:
                return httpx.Response(self.post_status, json={"error": {"message": "Request had insufficient authentication scopes."
                                                                       if self.post_status == 403 else "backend error"}})
            return httpx.Response(200, json={"id": f"reply-{len(self.posted)}"})
        if path.endswith("/liveChat/messages"):
            self.chat_calls += 1
            return httpx.Response(200, json={"items": self.items, "nextPageToken": "p2", "pollingIntervalMillis": 6000})
        raise AssertionError(f"unexpected call {host}{path}")


@pytest.fixture
def fake():
    f = Fake()
    http.set_transport(httpx.MockTransport(f.handle))
    yield f
    http.set_transport(None)


def go_live(c, video):
    """A broadcast the database says is live on a YouTube channel (nothing is really pushed)."""
    ch = c.post("/api/channels", json={"provider": "test", "name": "Church YouTube"}).json()
    e = schedule_live(c, video, [ch["id"]], title="Sunday")
    app = c.app
    with app.state.session_factory() as db:
        chan = db.get(Channel, ch["id"])
        chan.provider = "youtube"
        chan.sealed = app.state.box.seal({"client_id": "a", "client_secret": "b", "refresh_token": "c"})
        bc = db.get(Broadcast, e["bid"])
        bc.status, bc.started_at = "live", utcnow()
        db.add(BroadcastDestination(org_id=bc.org_id, broadcast_id=bc.id, channel_id=ch["id"], status="live", external_id="bcast-1"))
        db.commit()
    return e


def test_off_by_default_then_reads_chat_and_marks_prayer(live, short_video, fake):
    e = go_live(live, short_video)
    rd = live.app.state.comments
    rd.tick()
    assert fake.chat_calls == 0 and live.get("/api/live/comments").json()["comments"] == []  # a person turns it on first
    assert live.put("/api/live/comments/settings", json={"on": True}).json()["on"]
    rd.tick()
    got = live.get("/api/live/comments").json()
    assert fake.chat_calls == 1 and [c["text"][:6] for c in got["comments"]] == ["Please", "Good m"]  # only text messages
    assert [c["prayer"] for c in got["comments"]] == [True, False]
    assert got["units_used"] == 6  # 1 for the chat id, 5 for the read
    rd.tick()
    assert fake.chat_calls == 1  # not again before the wait (at least 20 s)
    rd._next.clear()
    rd.tick()
    assert fake.chat_calls == 2 and len(live.get("/api/live/comments").json()["comments"]) == 2  # same ids are not stored twice


def test_the_daily_ceiling_stops_reading(live, short_video, fake):
    go_live(live, short_video)
    live.put("/api/live/comments/settings", json={"on": True})
    rd = live.app.state.comments
    rd.daily_units = 10
    for _ in range(4):
        rd.tick()
        rd._next.clear()
    assert fake.chat_calls == 1  # 6 used; another 5 would pass 10


def test_a_person_can_mark_and_a_prayer_request_goes_out_once_with_a_first_name(live, short_video, fake):
    go_live(live, short_video)
    live.put("/api/live/comments/settings", json={"on": True})
    live.app.state.comments.tick()
    cs = live.get("/api/live/comments").json()["comments"]
    prayer, plain = cs[0], cs[1]
    assert live.post(f"/api/live/comments/{prayer['id']}/send-prayer").status_code == 409  # no prayer chat yet
    live.put("/api/alerts/settings", json={"kinds": {}, "telegram": {"enabled": True, "chat_id": "-1", "token": TOKEN}})
    assert live.put("/api/live/comments/settings", json={"prayer_chat_id": "-777"}).json()["prayer_chat_set"]
    assert live.put(f"/api/live/comments/{plain['id']}/prayer", json={"on": True}).json()["prayer"]
    assert live.post(f"/api/live/comments/{prayer['id']}/send-prayer").status_code == 200
    assert live.post(f"/api/live/comments/{prayer['id']}/send-prayer").status_code == 409  # never twice
    msg = fake.sent[-1]
    assert msg["chat_id"] == "-777" and msg["text"].startswith("Prayer request from Tanya:") and "Rivers" not in msg["text"]
    assert live.get("/api/live/comments").json()["comments"][0]["prayer_sent"]


def test_roles_and_the_key_never_shows(live, short_video, fake):
    go_live(live, short_video)
    add_person(live, "viewer@example.org", "viewer")
    live.post("/api/auth/logout")
    live.post("/api/auth/login", json={"email": "viewer@example.org", "password": PASSWORD})
    assert live.put("/api/live/comments/settings", json={"on": True}).status_code == 403
    assert live.get("/api/live/comments").status_code == 200  # everyone signed in may read
    assert "Authorization" not in live.get("/api/live/comments").text


def test_facebook_live_comments_are_read_oldest_first_and_empty_ones_skipped():
    from urpostcore.broadcast import facebook

    def handle(req):
        assert req.url.path.endswith("/555/comments") and req.url.params["filter"] == "stream"
        return httpx.Response(200, json={"data": [
            {"id": "c1", "message": "Amen", "from": {"name": "Ken Lee"}, "created_time": "2026-11-29T15:00:00+0000"},
            {"id": "c2", "message": "", "from": {"name": "No Words"}}]})
    http.set_transport(httpx.MockTransport(handle))
    try:
        got = facebook.live_comments("555", "ptok")
    finally:
        http.set_transport(None)
    assert [(c["id"], c["author"]) for c in got] == [("c1", "Ken Lee")]


def _read(live, short_video):
    e = go_live(live, short_video)
    live.put("/api/live/comments/settings", json={"on": True})
    live.app.state.comments.tick()
    return e, live.get("/api/live/comments").json()


def test_a_reply_goes_to_the_youtube_chat_once_naming_the_person(live, short_video, fake):
    _, got = _read(live, short_video)
    assert got["can_reply"] and got["reply_units"] == 50
    first = got["comments"][1]  # "Good morning church", Grace Moore
    r = live.post(f"/api/live/comments/{first['id']}/reply", json={"text": "  Good morning,   welcome! "})
    assert r.status_code == 200 and r.json()["reply"]["state"] == "sent"
    sn = fake.posted[0]["snippet"]
    assert sn["liveChatId"] == "chat-1" and sn["textMessageDetails"]["messageText"] == "@Grace Moore Good morning, welcome!"
    assert live.post(f"/api/live/comments/{first['id']}/reply", json={"text": "again"}).status_code == 409  # never twice
    assert len(fake.posted) == 1
    assert live.get("/api/live/comments").json()["units_used"] == 6 + 50  # the chat id was already known


def test_a_reply_respects_the_daily_allowance_and_the_youtube_length(live, short_video, fake):
    _, got = _read(live, short_video)
    c = got["comments"][0]
    assert live.post(f"/api/live/comments/{c['id']}/reply", json={"text": "x" * 200}).status_code == 422  # the @name counts
    live.app.state.comments.daily_units = 50
    r = live.post(f"/api/live/comments/{c['id']}/reply", json={"text": "Praying with you"})
    assert r.status_code == 409 and "allowance" in r.json()["detail"] and fake.posted == []


def test_an_unclear_answer_waits_for_a_person_to_check_the_chat(live, short_video, fake):
    _, got = _read(live, short_video)
    c = got["comments"][0]
    fake.post_status = 503
    r = live.post(f"/api/live/comments/{c['id']}/reply", json={"text": "Praying with you"})
    assert r.status_code == 502 and "Check the chat" in r.json()["detail"]
    row = live.get("/api/live/comments").json()["comments"][0]
    assert row["reply"]["state"] == "unknown"
    fake.post_status = 200
    assert live.post(f"/api/live/comments/{c['id']}/reply", json={"text": "Praying with you"}).status_code == 409  # not blind
    assert live.post(f"/api/live/comments/{c['id']}/reply", json={"text": "Praying with you", "checked": True}).status_code == 200
    assert len(fake.posted) == 2


def test_a_refused_reply_can_be_tried_again_and_viewers_cannot_reply(live, short_video, fake):
    _, got = _read(live, short_video)
    c = got["comments"][0]
    fake.post_status = 403
    r = live.post(f"/api/live/comments/{c['id']}/reply", json={"text": "Amen"})
    assert r.status_code == 502 and "Sign in to YouTube again" in r.json()["detail"]
    fake.post_status = 200
    assert live.post(f"/api/live/comments/{c['id']}/reply", json={"text": "Amen"}).status_code == 200
    add_person(live, "viewer@example.org", "viewer")
    live.post("/api/auth/logout")
    live.post("/api/auth/login", json={"email": "viewer@example.org", "password": PASSWORD})
    assert live.post(f"/api/live/comments/{c['id']}/reply", json={"text": "Hi"}).status_code == 403


def test_no_reply_after_the_service_ends(live, short_video, fake):
    e, got = _read(live, short_video)
    with live.app.state.session_factory() as db:
        db.get(Broadcast, e["bid"]).status = "completed"
        db.commit()
    c = got["comments"][0]
    assert live.post(f"/api/live/comments/{c['id']}/reply", json={"text": "Amen"}).status_code == 409


def test_facebook_reply_goes_under_the_comment_and_says_how_to_fix_a_missing_permission():
    from urpostcore.broadcast import facebook
    from urpostcore.platforms import ProviderError

    seen = []

    def handle(req):
        seen.append((req.method, req.url.path, req.content))
        return httpx.Response(200, json={"id": "555_c1_r1"})
    http.set_transport(httpx.MockTransport(handle))
    try:
        assert facebook.reply_comment("555_c1", "ptok", "Amen!") == "555_c1_r1"
        assert seen[0][0] == "POST" and seen[0][1].endswith("/555_c1/comments") and b"message=Amen%21" in seen[0][2]
        http.set_transport(httpx.MockTransport(lambda req: httpx.Response(403, json={"error": {"message": "(#200) Permissions error"}})))
        with pytest.raises(ProviderError) as e:
            facebook.reply_comment("555_c1", "ptok", "Amen!")
        assert "Sign in to Facebook again" in comments._words(e.value, "facebook")
    finally:
        http.set_transport(None)
    assert "pages_manage_engagement" in facebook.SCOPES


def test_a_chat_id_missing_at_first_is_asked_for_again_and_the_room_says_why(live, short_video, fake):
    """Dec 7 2026 staging: YouTube had no chat id yet at the first read; the reader cached that and read nothing all service."""
    go_live(live, short_video)
    live.put("/api/live/comments/settings", json={"on": True})
    rd = live.app.state.comments
    answers = iter([{"items": [{"snippet": {}}]}, {"items": [{"snippet": {"liveChatId": "chat-1"}}]}])
    real = fake.handle

    def handle(req):
        if req.url.path.endswith("/liveBroadcasts"):
            return httpx.Response(200, json=next(answers))
        return real(req)
    http.set_transport(httpx.MockTransport(handle))
    rd.tick()
    got = live.get("/api/live/comments").json()
    assert fake.chat_calls == 0 and got["comments"] == []
    assert got["readers"][0]["ok"] is False and "Waiting for YouTube" in got["readers"][0]["detail"]
    rd._next.clear()
    rd.tick()
    got = live.get("/api/live/comments").json()
    assert fake.chat_calls == 1 and len(got["comments"]) == 2
    assert got["readers"][0]["ok"] is True and got["readers"][0]["channel"] == "Church YouTube"


def test_a_failed_store_reads_the_same_page_again_and_the_error_shows(live, short_video, fake, monkeypatch):
    go_live(live, short_video)
    live.put("/api/live/comments/settings", json={"on": True})
    rd = live.app.state.comments
    real_is_prayer = comments.is_prayer
    monkeypatch.setattr(comments, "is_prayer", lambda t: (_ for _ in ()).throw(RuntimeError("disk full")))
    rd.tick()
    got = live.get("/api/live/comments").json()
    assert got["comments"] == [] and got["readers"][0]["ok"] is False and "disk full" in got["readers"][0]["detail"]
    assert rd._page == {}  # nothing was stored, so the next read starts from the same place
    monkeypatch.setattr(comments, "is_prayer", real_is_prayer)
    rd._next.clear()
    rd.tick()
    assert len(live.get("/api/live/comments").json()["comments"]) == 2
