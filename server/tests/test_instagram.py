"""Instagram posts and the temporary public links they need, against an in-memory stand-in for Instagram."""

import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from conftest import setup_org
from fake_platforms import FB_PAGE, FakePlatforms
from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_memory_engine
from urpostcore.platforms import http as platform_http
from urpostcore.platforms.instagram import InstagramPosts

AT = datetime(2026, 10, 25, 23, 30, tzinfo=timezone.utc)
IG = ("17841400000000001", "gracechurch")
PUBLIC = "https://hub.example.org"


@pytest.fixture
def fake(monkeypatch):
    f = FakePlatforms()
    f.ig_pages = {FB_PAGE[0]: IG}
    platform_http.set_transport(f.transport())
    monkeypatch.setattr(InstagramPosts, "poll_s", 0.01)
    yield f
    platform_http.set_transport(None)


def make(tmp_path, public_url=PUBLIC):
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, publisher=False, public_url=public_url), engine=make_memory_engine())
    app.state.publisher.retry_delays_s = (0, 0)
    app.state.publisher.clock = lambda: AT + timedelta(minutes=1)
    return app, setup_org(TestClient(app))


def instagram_channel(owner):
    cid = owner.post("/api/channels", json={"provider": "instagram", "name": "Instagram", "external_id": IG[0],
                                            "token": "page-token"}).json()["id"]
    checked = owner.post(f"/api/channels/{cid}/check").json()
    assert checked["status"] == "connected" and checked["external_name"] == f"@{IG[1]}", checked
    return cid


def post_media(owner, app, name, mime, kind, body="Sunday service highlights #worship"):
    m = owner.post("/api/library", files={"file": (name, b"media-bytes", mime)}, data={"kind": kind}).json()
    item = owner.post("/api/content", json={"title": "t", "body": body, "media_id": m["id"]}).json()
    owner.post(f"/api/content/{item['id']}/revisions/1/approve")
    eid = owner.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": AT.isoformat(),
                                            "destinations": [instagram_channel(owner)]}).json()["id"]
    pub = app.state.publisher
    assert pub.tick()["started"] == 1
    pub.wait(eid)
    return next(e for e in owner.get("/api/calendar").json() if e["id"] == eid)


def test_a_picture_is_posted_from_a_temporary_public_link(tmp_path, fake):
    app, owner = make(tmp_path)
    e = post_media(owner, app, "poster.png", "image/png", "image")
    d = e["deliveries"][0]
    assert e["status"] == "published" and d["status"] == "sent" and d["url"].startswith("https://www.instagram.com/p/")
    sent = fake.ig_published[0]
    assert sent["caption"] == "Sunday service highlights #worship" and "media_type" not in sent
    url = urlparse(sent["image_url"])
    assert sent["image_url"].startswith(PUBLIC + "/api/public/media/") and url.path.endswith("/poster.png")
    got = TestClient(app).get(url.path)  # no sign-in: Instagram fetches it by itself
    assert got.status_code == 200 and got.content == b"media-bytes"
    assert "page-token" not in str(owner.get("/api/channels").json())


def test_a_video_goes_out_as_a_reel_once_instagram_has_processed_it(tmp_path, fake):
    fake.ig_polls_before_done = 2
    app, owner = make(tmp_path)
    e = post_media(owner, app, "clip.mp4", "video/mp4", "recording")
    assert e["deliveries"][0]["status"] == "sent"
    sent = fake.ig_published[0]
    assert sent["media_type"] == "REELS" and sent["share_to_feed"] == "true" and sent["polls"] == 3


def test_text_alone_is_skipped_because_instagram_has_no_text_posts(tmp_path, fake):
    app, owner = make(tmp_path)
    cid = instagram_channel(owner)
    item = owner.post("/api/content", json={"title": "t", "body": "words only"}).json()
    owner.post(f"/api/content/{item['id']}/revisions/1/approve")
    eid = owner.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": AT.isoformat(), "destinations": [cid]}).json()["id"]
    app.state.publisher.tick()
    app.state.publisher.wait(eid)
    d = next(e for e in owner.get("/api/calendar").json() if e["id"] == eid)["deliveries"][0]
    assert d["status"] == "skipped" and "picture or a video" in d["error"] and not fake.ig_media


def test_without_a_public_https_address_nothing_is_created(tmp_path, fake):
    app, owner = make(tmp_path, public_url=None)
    d = post_media(owner, app, "poster.png", "image/png", "image")["deliveries"][0]
    assert d["status"] == "failed" and "URPOST_PUBLIC_URL" in d["error"] and d["attempts"] == 1
    assert not fake.ig_media  # nothing was created on Instagram, so nothing is left half-done


def test_a_media_error_is_final_and_never_published(tmp_path, fake):
    app, owner = make(tmp_path)
    orig = fake.facebook

    def broken(req, path, q):
        r = orig(req, path, q)
        for c in fake.ig_media.values():
            c["force_state"] = "ERROR"
        return r

    fake.facebook = broken
    d = post_media(owner, app, "poster.png", "image/png", "image")["deliveries"][0]
    assert d["status"] == "failed" and "ERROR" in d["error"] and d["attempts"] == 1
    assert not fake.ig_published


def test_a_public_link_cannot_be_forged_extended_or_used_after_it_expires(tmp_path, fake):
    app, owner = make(tmp_path)
    m = owner.post("/api/library", files={"file": ("a.png", b"x", "image/png")}, data={"kind": "image"}).json()
    anon = TestClient(app)
    box = app.state.box
    ok = box.seal({"o": 1, "m": m["id"], "exp": int(time.time()) + 60})
    stale = box.seal({"o": 1, "m": m["id"], "exp": int(time.time()) - 1})
    other_org = box.seal({"o": 2, "m": m["id"], "exp": int(time.time()) + 60})
    assert anon.get(f"/api/public/media/{ok}/a.png").status_code == 200
    assert anon.get(f"/api/public/media/{stale}/a.png").status_code == 403
    assert anon.get(f"/api/public/media/{ok[:-4]}AAAA/a.png").status_code == 403
    assert anon.get("/api/public/media/forged/a.png").status_code == 403
    assert anon.get(f"/api/public/media/{other_org}/a.png").status_code == 404  # another organization's id finds nothing


def test_facebook_sign_in_also_connects_the_linked_instagram_account(tmp_path, fake):
    app, owner = make(tmp_path)
    owner.put("/api/connect/apps/facebook", json={"app_id": "9876543210", "app_secret": "fb-app-secret-value"})
    url = owner.post("/api/connect/facebook/start").json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    r = owner.get("/api/oauth/facebook/callback", params={"code": "abc", "state": state}, follow_redirects=False)
    assert "Instagram" in r.headers["location"] and "connected=" in r.headers["location"]
    chans = {c["provider"]: c for c in owner.get("/api/channels").json()}
    assert set(chans) == {"facebook", "instagram"}
    assert chans["instagram"]["external_name"] == f"@{IG[1]}" and chans["instagram"]["status"] == "connected"
    assert "page-token" not in str(chans)
