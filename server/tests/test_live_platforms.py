"""YouTube and Facebook live, against in-memory stand-ins for their APIs (nothing here touches the network).
The sequences asserted are the ones that were proven on real services in urpost-hub."""

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import broadcast_done, needs_ffmpeg, schedule_live, wait_until
from fake_platforms import FB_PAGE, YT_CHANNEL, FakePlatforms
from urpostcore.broadcast.facebook import FacebookProvider
from urpostcore.broadcast.providers import BroadcastCtx
from urpostcore.broadcast.youtube import YouTubeProvider
from urpostcore.models import Channel
from urpostcore.platforms import http as platform_http


@pytest.fixture
def fake(monkeypatch):
    f = FakePlatforms()
    original_facebook = f.facebook

    def facebook(req, path, q):
        # Graph's /me is a Page for Page tokens, and /me/accounts is invalid on Pages.
        if path == "me" and req.method == "GET":
            f.calls.append("fb.GET me")
            identity = FB_PAGE[0] if q["access_token"] == "page-token" else "user-123"
            return httpx.Response(200, json={"id": identity})
        if path == "me/accounts" and q.get("access_token") == "page-token":
            f.calls.append("fb.GET me/accounts")
            return httpx.Response(400, json={"error": {"message": "(#100) Tried accessing nonexisting field (accounts) on node type (Page)"}})
        return original_facebook(req, path, q)

    monkeypatch.setattr(f, "facebook", facebook)
    platform_http.set_transport(f.transport())
    monkeypatch.setattr(YouTubeProvider, "poll_s", 0.01)
    # No real RTMP server here: the push itself goes nowhere; everything around it is real.
    monkeypatch.setattr(YouTubeProvider, "output_args", lambda self, target: ["-f", "null", "-"])
    monkeypatch.setattr(FacebookProvider, "output_args", lambda self, target: ["-f", "null", "-"])
    yield f
    platform_http.set_transport(None)


def connect_both(c):
    yt = c.post("/api/channels", json={"provider": "youtube", "name": "Church YouTube", "external_id": YT_CHANNEL[0],
                                        "secrets": {"client_id": "cid", "client_secret": "csec", "refresh_token": "rt"}}).json()
    fb = c.post("/api/channels", json={"provider": "facebook", "name": "Church Page", "external_id": FB_PAGE[0], "token": "page-token"}).json()
    for ch in (yt, fb):
        assert c.post(f"/api/channels/{ch['id']}/check").json()["status"] == "connected"
    return yt["id"], fb["id"]


def prime(c, entry):
    assert c.app.state.broadcaster.prime(entry["bid"])
    wait_until(lambda: c.get(f"/api/broadcasts/{entry['id']}").json()["status"] == "primed", 10, 0.1)
    return c.get(f"/api/broadcasts/{entry['id']}").json()


@needs_ffmpeg
def test_youtube_and_facebook_follow_the_proven_sequence(live, short_video, fake):
    yt_id, fb_id = connect_both(live)
    entry = schedule_live(live, short_video, [yt_id, fb_id], body="Faith that holds. WATCH LIVE at example.org")
    primed = prime(live, entry)
    by_channel = {d["channel"]: d for d in primed["destinations"]}
    assert by_channel["Church YouTube"]["status"] == "primed"  # YouTube is listed as upcoming a day ahead
    assert by_channel["Church YouTube"]["watch_url"].startswith("https://www.youtube.com/watch?v=")
    assert fake.fb_videos == {}  # Facebook waits until minutes before, so the event can't decay
    yt = next(iter(fake.broadcasts.values()))
    assert yt["status"]["privacyStatus"] == "public" and yt["snippet"]["title"] == "Faith That Holds"
    assert yt["snippet"]["description"] == "Faith that holds. WATCH LIVE at example.org"  # the approved text, exactly

    assert live.app.state.broadcaster.start(entry["bid"])
    done = broadcast_done(live, entry["id"])
    assert done["status"] == "completed"
    assert {d["status"] for d in done["destinations"]} == {"ended"}, [(d["channel"], d["status"], d["error"]) for d in done["destinations"]]
    transitions = [c for c in fake.calls if c.startswith("yt.POST liveBroadcasts/transition")]
    assert transitions == ["yt.POST liveBroadcasts/transition testing", "yt.POST liveBroadcasts/transition live",
                           "yt.POST liveBroadcasts/transition complete"]
    video = next(iter(fake.fb_videos.values()))
    assert video["status"] == "VOD" and "WATCH LIVE" in (video["description"] or "")
    assert any("LIVE_NOW" in c for c in fake.calls) and any(c.endswith(" end") for c in fake.calls)
    cal = live.get("/api/calendar").json()[0]
    assert cal["status"] == "published" and all(d["url"] for d in cal["deliveries"])
    # Neither the stream keys nor the logins ever reach the browser.
    seen = live.get(f"/api/broadcasts/{entry['id']}").text + live.get("/api/channels").text + live.get("/api/calendar").text
    assert "key-" not in seen and "page-token" not in seen and "csec" not in seen


@needs_ffmpeg
def test_the_privacy_chosen_when_scheduling_reaches_youtube(live, short_video, fake):
    yt_id, _ = connect_both(live)
    entry = schedule_live(live, short_video, [yt_id], privacy="unlisted")
    prime(live, entry)
    assert next(iter(fake.broadcasts.values()))["status"]["privacyStatus"] == "unlisted"


def test_facebook_heals_a_decayed_event(fake):
    fake.fb_decayed.add("old-video")
    ch = Channel(provider="facebook", name="Page", external_id=FB_PAGE[0], external_name=FB_PAGE[1])
    ctx = BroadcastCtx("1", "Faith That Holds", "desc", datetime.now(timezone.utc), "public", 60, None)  # type: ignore[arg-type]
    state = {"external_id": "old-video", "stream_url": "rtmps://old"}
    res = FacebookProvider().go_live(ch, {"token": "page-token"}, state, ctx)
    assert res["external_id"] != "old-video" and fake.fb_videos[res["external_id"]]["status"] == "LIVE"
    assert any(c.startswith("fb.DELETE") for c in fake.calls)


def _live_video(fake, monkeypatch):
    monkeypatch.setattr("urpostcore.broadcast.facebook.END_RETRY_S", (0, 0))
    ch = Channel(provider="facebook", name="Page", external_id=FB_PAGE[0], external_name=FB_PAGE[1])
    ctx = BroadcastCtx("1", "Stream intro", "", datetime.now(timezone.utc), "public", 60, None)  # type: ignore[arg-type]
    state: dict = {}
    res = FacebookProvider().go_live(ch, {"token": "page-token"}, state, ctx)
    return ch, ctx, state, res["external_id"]


def test_a_facebook_end_that_errors_but_landed_is_not_a_failure(fake, monkeypatch):
    """Oct 20: Facebook answered the end with 'unexpected error' although the video had stopped."""
    ch, ctx, state, vid = _live_video(fake, monkeypatch)
    fake.fb_end_errors, fake.fb_end_still_lands = 1, True
    FacebookProvider().finish(ch, {"token": "page-token"}, state, ctx)  # no error raised
    assert fake.fb_videos[vid]["status"] == "VOD"
    assert sum(c.startswith("fb.POST") and c.endswith(" end") for c in fake.calls) == 1  # asked, did not end twice


def test_a_facebook_end_that_did_not_land_is_tried_again(fake, monkeypatch):
    ch, ctx, state, vid = _live_video(fake, monkeypatch)
    fake.fb_end_errors = 2
    FacebookProvider().finish(ch, {"token": "page-token"}, state, ctx)
    assert fake.fb_videos[vid]["status"] == "VOD"
    assert sum(c.startswith("fb.POST") and c.endswith(" end") for c in fake.calls) == 3


def test_a_facebook_end_that_never_works_is_reported(fake, monkeypatch):
    ch, ctx, state, vid = _live_video(fake, monkeypatch)
    fake.fb_end_errors = 99
    with pytest.raises(Exception, match="unexpected error"):
        FacebookProvider().finish(ch, {"token": "page-token"}, state, ctx)
    assert fake.fb_videos[vid]["status"] == "LIVE"  # still live: a person has to end it


def test_a_facebook_end_is_not_retried_blind_when_status_cannot_be_asked(fake, monkeypatch):
    ch, ctx, state, vid = _live_video(fake, monkeypatch)
    fake.fb_end_errors, fake.fb_status_down = 1, True
    with pytest.raises(Exception, match="unexpected error"):
        FacebookProvider().finish(ch, {"token": "page-token"}, state, ctx)
    assert sum(c.startswith("fb.POST") and c.endswith(" end") for c in fake.calls) == 1


@needs_ffmpeg
def test_a_login_that_now_points_at_another_account_is_refused(live, short_video, fake):
    yt_id, _ = connect_both(live)
    entry = schedule_live(live, short_video, [yt_id])
    fake.yt_channel = ("UCsomeoneelse", "Personal channel")  # the login now points somewhere else
    assert live.app.state.broadcaster.start(entry["bid"])
    done = broadcast_done(live, entry["id"])
    dest = done["destinations"][0]
    assert dest["status"] == "failed" and "Refusing to publish" in dest["error"]
    assert not fake.broadcasts  # nothing was created on the wrong channel
    assert live.post(f"/api/channels/{yt_id}/check").json()["status"] == "error"


@needs_ffmpeg
def test_preflight_tests_the_stream_and_resets_a_removed_event(live, short_video, fake, monkeypatch):
    from urpostcore.broadcast import preflight

    monkeypatch.setattr(preflight, "TEST_PUSH_S", 2)
    monkeypatch.setattr(preflight, "_reachable", lambda host, port: True)  # no outside network in tests
    yt_id, fb_id = connect_both(live)
    entry = schedule_live(live, short_video, [yt_id, fb_id])
    prime(live, entry)
    bc = live.app.state.broadcaster
    res = preflight.run(bc, entry["bid"], "manual")
    assert res["ok"], [i for i in res["items"] if not i["ok"]]
    labels = [i["label"] for i in res["items"]]
    assert "The whole recording reads cleanly" in labels
    assert any(lb.endswith("a 2-second test stream got through") for lb in labels)
    assert sum(lb.endswith("the stream servers answer") for lb in labels) == 2  # YouTube's and Facebook's

    fake.broadcasts.clear()  # someone deleted the YouTube event
    res = preflight.run(bc, entry["bid"], "manual")
    assert [i["label"] for i in res["items"] if not i["ok"]] == ["Church YouTube: the YouTube event is ready"]
    cur = live.get(f"/api/broadcasts/{entry['id']}").json()
    assert cur["status"] == "scheduled"  # the clock sets it up again
    assert cur["checks"]["manual"]["ok"] is False


@needs_ffmpeg
def test_running_checks_from_the_app(live, short_video, fake, monkeypatch):
    from urpostcore.broadcast import preflight

    monkeypatch.setattr(preflight, "_reachable", lambda host, port: True)
    monkeypatch.setattr(preflight, "TEST_PUSH_S", 1)
    yt_id, _ = connect_both(live)
    entry = schedule_live(live, short_video, [yt_id])
    assert live.post(f"/api/broadcasts/{entry['id']}/checks").status_code == 202
    got = wait_until(lambda: live.get(f"/api/broadcasts/{entry['id']}").json()["checks"].get("manual"), 30, 0.2)
    assert got["items"]


def test_youtube_keeps_its_backup_ingest_addresses(monkeypatch):
    from urpostcore.broadcast import youtube

    calls = []

    def fake_call(method, path, token, params=None, body=None):
        calls.append((method, path, body))
        if path == "liveBroadcasts" and method == "POST":
            return {"id": "b1"}
        if path == "liveStreams":
            return {"id": "s1", "cdn": {"ingestionInfo": {
                "streamName": "key", "ingestionAddress": "rtmp://a.rtmp.youtube.com/live2",
                "backupIngestionAddress": "rtmp://b.rtmp.youtube.com/live2?backup=1",
                "rtmpsIngestionAddress": "rtmps://a.rtmps.youtube.com/live2",
                "rtmpsBackupIngestionAddress": "rtmps://b.rtmps.youtube.com/live2?backup=1"}}}
        return {}

    monkeypatch.setattr(youtube, "call", fake_call)
    monkeypatch.setattr(youtube, "access_token", lambda s: "t")
    ctx = BroadcastCtx(ref="7", title="T", description="", publish_at=datetime.now(timezone.utc) + timedelta(hours=1),
                       privacy="unlisted", duration_s=60, media_root=None)  # type: ignore[arg-type]
    res = youtube.YouTubeProvider().prime(None, {}, ctx)
    sec = res["secret"]
    assert sec["stream_url"] == "rtmps://a.rtmps.youtube.com/live2/key"
    assert youtube.YouTubeProvider().targets(sec, sec["stream_url"]) == [
        "rtmps://a.rtmps.youtube.com/live2/key", "rtmp://a.rtmp.youtube.com/live2/key",
        "rtmps://b.rtmps.youtube.com/live2?backup=1/key", "rtmp://b.rtmp.youtube.com/live2?backup=1/key"]
    created = next(b for m, p, b in calls if p == "liveBroadcasts" and m == "POST")
    assert created["contentDetails"] == {"enableAutoStart": False, "enableAutoStop": False}  # a drop never ends it


@needs_ffmpeg
def test_a_recording_that_is_not_h264_aac_is_warned_about_and_fails_preflight(live, tmp_path, short_video, fake, monkeypatch):
    import subprocess

    from conftest import FFMPEG
    from urpostcore.broadcast import preflight

    monkeypatch.setattr(preflight, "_reachable", lambda host, port: True)
    odd = tmp_path / "odd.mp4"
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(short_video), "-c:v", "mpeg4", "-c:a", "mp3", str(odd)], check=True)
    yt_id, _ = connect_both(live)
    entry = schedule_live(live, odd, [yt_id])
    assert "mpeg4" in entry["warnings"][0] and "H.264" in entry["warnings"][0]
    prime(live, entry)
    res = preflight.run(live.app.state.broadcaster, entry["bid"], "manual")
    bad = [i for i in res["items"] if not i["ok"]]
    assert [i["label"] for i in bad] == ["The recording is H.264 video with AAC audio"]

    good = schedule_live(live, short_video, [yt_id], title="Good one")
    assert "warnings" not in good
