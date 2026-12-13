"""Share links: a private, expiring, no-sign-in page for one file, one post or a whole service."""

import json
import re
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from conftest import add_person, add_recording, needs_ffmpeg, signed_in
from urpostcore import models
from urpostcore.storage import media_path


def token_of(url: str) -> str:
    return url.rsplit("/s/", 1)[1]


def child(app, parent_id: int, filename: str, content_type: str, data: bytes, kind="file", title=None) -> int:
    with app.state.session_factory() as db:
        p = db.get(models.MediaItem, parent_id)
        m = models.MediaItem(org_id=p.org_id, kind=kind, title=title or filename, filename=filename, content_type=content_type,
                             size=len(data), parent_id=parent_id)
        db.add(m)
        db.flush()
        path = media_path(app.state.settings.media_dir, m)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        db.commit()
        return m.id


def ai_post(app, content_id_of_recording: int, recording_id: int, title: str, body: str, media_id=None) -> int:
    with app.state.session_factory() as db:
        rec = db.get(models.MediaItem, recording_id)
        c = models.ContentItem(org_id=rec.org_id, kind="post", title=title)
        db.add(c)
        db.flush()
        db.add(models.Revision(org_id=rec.org_id, content_id=c.id, rev=1, body=body, author_kind="addon", media_id=media_id,
                               data={"ai": {"recording_id": recording_id, "part": "clip", "quote": "Faith holds."}}))
        db.commit()
        return c.id


TRANSCRIPT = json.dumps({"language": "en", "segments": [
    {"start": 0, "end": 3, "text": "Good morning, church."},
    {"start": 3.2, "end": 6, "text": "Turn with me to Hebrews eleven."},
    {"start": 70, "end": 75, "text": "Faith holds when nothing else does."},
]}).encode()


@needs_ffmpeg
def test_a_whole_service_opens_without_signing_in(live_app, live, short_video):
    rec = add_recording(live, short_video, "Faith That Holds")
    svc = live.post("/api/content", json={"kind": "broadcast", "title": "Faith That Holds", "body": "Hebrews 11, part 2.", "media_id": rec}).json()
    tr = child(live_app, rec, "transcript.json", "application/json", TRANSCRIPT)
    vtt = child(live_app, rec, "captions.vtt", "text/vtt", b"WEBVTT\n\n00:00.000 --> 00:03.000\nGood morning, church.\n")
    clip = child(live_app, rec, "clip-1.mp4", "video/mp4", short_video.read_bytes(), kind="clip", title="Clip 1")
    loose = child(live_app, rec, "clip-2.mp4", "video/mp4", short_video.read_bytes(), kind="clip", title="Clip 2")
    post = ai_post(live_app, svc["id"], rec, "Faith holds", "Faith holds when nothing else does. #Sunday", media_id=clip)

    r = live.post("/api/shares", json={"kind": "service", "content_id": svc["id"], "label": "Bishop", "include_extras": True})
    assert r.status_code == 201, r.text
    link = r.json()
    assert link["state"] == "active" and link["opens"] == 0 and link["label"] == "Bishop" and link["allow_download"] is False
    exp = datetime.fromisoformat(link["expires_at"])
    assert timedelta(days=13, hours=23) < exp - datetime.now(timezone.utc) <= timedelta(days=14)
    token = token_of(link["url"])
    assert len(token) >= 40

    anon = TestClient(live_app)
    page = anon.get(f"/s/{token}")
    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store" and page.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    text = page.text
    assert "Faith That Holds" in text and "Hebrews 11, part 2." in text and "Not approved yet" in text
    assert "Posts for the week" in text and "Faith holds when nothing else does. #Sunday" in text
    assert "Turn with me to Hebrews eleven." in text and "1:10" in text  # transcript paragraphs with times
    assert "Clip 2" in text  # a clip no post uses still shows, under Clips
    assert "download=1" not in text  # downloads are off unless chosen

    for mid in (rec, vtt, clip, loose):
        got = anon.get(f"/api/public/share/{token}/file/{mid}", headers={"Range": "bytes=0-99"})
        assert got.status_code == 206, (mid, got.status_code)
        assert got.headers["content-disposition"].startswith("inline")
    # a file the page doesn't show is never served, even one of the same church's
    other = add_recording(live, short_video, "Something else")
    assert anon.get(f"/api/public/share/{token}/file/{other}").status_code == 404
    assert anon.get(f"/api/public/share/{token}/file/{tr}").status_code == 200  # the transcript itself is part of it
    # the page asked to count the opening; a signed-in member opening it isn't counted
    assert anon.post(f"/api/public/share/{token}/opened").status_code == 204
    assert live.post(f"/api/public/share/{token}/opened").status_code == 204
    again = live.get("/api/shares", params={"content_id": svc["id"]}).json()[0]
    assert again["opens"] == 1 and again["first_opened_at"] and again["last_opened_at"]
    assert again["url"] == link["url"]  # the team can copy it again
    assert post  # the post was listed above


@needs_ffmpeg
def test_one_file_with_download_and_turning_it_off(live_app, live, short_video):
    rec = add_recording(live, short_video, "Sunday")
    link = live.post("/api/shares", json={"kind": "media", "media_id": rec, "days": 7, "allow_download": True}).json()
    token = token_of(link["url"])
    anon = TestClient(live_app)
    page = anon.get(f"/s/{token}").text
    assert "Sunday" in page and "download=1" in page
    got = anon.get(f"/api/public/share/{token}/file/{rec}?download=1")
    assert got.status_code == 200 and got.headers["content-disposition"].startswith("attachment")

    off = live.delete(f"/api/shares/{link['id']}").json()
    assert off["state"] == "off"
    gone = anon.get(f"/s/{token}")
    assert gone.status_code == 410 and "turned off" in gone.text and "Ask RORE for a new link" in gone.text
    assert anon.get(f"/api/public/share/{token}/file/{rec}").status_code == 404
    assert anon.post(f"/api/public/share/{token}/opened").status_code == 404
    assert live.patch(f"/api/shares/{link['id']}", json={"days": 14}).status_code == 409


@needs_ffmpeg
def test_expiry_and_keeping_it_longer(live_app, live, short_video):
    rec = add_recording(live, short_video, "Sunday")
    link = live.post("/api/shares", json={"kind": "media", "media_id": rec}).json()
    token = token_of(link["url"])
    with live_app.state.session_factory() as db:
        row = db.get(models.ShareLink, link["id"])
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    anon = TestClient(live_app)
    assert anon.get(f"/s/{token}").status_code == 410
    assert live.get("/api/shares").json()[0]["state"] == "expired"
    longer = live.patch(f"/api/shares/{link['id']}", json={"days": 30}).json()
    assert longer["state"] == "active"
    assert anon.get(f"/s/{token}").status_code == 200
    assert live.patch(f"/api/shares/{link['id']}", json={"days": 9}).status_code == 422


def test_unknown_links_and_who_may_share(app, owner):
    anon = TestClient(app)
    assert anon.get("/s/not-a-real-link").status_code == 404
    assert anon.get("/api/public/share/nope/file/1").status_code == 404
    add_person(owner, "rev@example.org", "reviewer")
    reviewer = signed_in(app, "rev@example.org")
    assert reviewer.post("/api/shares", json={"kind": "media", "media_id": 1}).status_code == 403
    assert reviewer.get("/api/shares").status_code == 403
    assert owner.post("/api/shares", json={"kind": "media", "media_id": 999}).status_code == 404
    assert owner.post("/api/shares", json={"kind": "nothing"}).status_code == 422


@needs_ffmpeg
def test_a_post_and_what_disappears(live_app, live, short_video):
    rec = add_recording(live, short_video, "Sunday")
    pic = child(live_app, rec, "thumb.jpg", "image/jpeg", b"\xff\xd8\xff\xe0fakejpeg", kind="image", title="Thumb")
    post = live.post("/api/content", json={"kind": "post", "title": "Midweek reminder", "body": "See you Wednesday.\n\nBring a friend.",
                                           "media_id": pic}).json()
    link = live.post("/api/shares", json={"kind": "post", "content_id": post["id"]}).json()
    token = token_of(link["url"])
    anon = TestClient(live_app)
    text = anon.get(f"/s/{token}").text
    assert "Midweek reminder" in text and "<p>See you Wednesday.</p><p>Bring a friend.</p>" in text
    assert re.search(rf'<img src="/api/public/share/{re.escape(token)}/file/{pic}"', text)
    # a service can't be shared from a post
    assert live.post("/api/shares", json={"kind": "service", "content_id": post["id"]}).status_code == 422
    # archiving it takes the page down
    assert live.post(f"/api/content/{post['id']}/archive").status_code == 200
    assert anon.get(f"/s/{token}").status_code == 410
    assert anon.get(f"/api/public/share/{token}/file/{pic}").status_code == 404


def test_the_page_uses_the_churchs_colour_readably():
    from urpostcore.share import accent, season_on
    from datetime import date

    org = models.Organization(slug="x", name="X", appearance={"colour": "custom", "custom": "#F4E04D"})  # a pale yellow
    light, dark = accent(org)
    assert light != "#F4E04D"  # darkened until it reads on a light page
    assert season_on(date(2026, 12, 2)) == "advent" and season_on(date(2026, 12, 25)) == "feast"
    assert season_on(date(2026, 4, 5)) == "feast" and season_on(date(2026, 7, 1)) == "ordinary"
