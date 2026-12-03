"""Batch 2 of the prototype features: a picture per post (a revision's own picture, square and portrait builder saves),
and a service's title and description written from its transcript for the schedule wizard. Fake AI only."""

from __future__ import annotations

import json
import subprocess
from uuid import uuid4

import pytest

from conftest import add_person, signed_in
from test_postai import KEY, fake_ai, with_key


def jpeg_of(size: str) -> bytes:
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=navy:s={size}",
                           "-frames:v", "1", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"], check=True, capture_output=True).stdout


@pytest.fixture(scope="module")
def square():
    return jpeg_of("1080x1080")


def a_post(owner, text="Fear knocks. Let faith answer the door."):
    r = owner.post("/api/content", json={"kind": "post", "title": "Quote", "body": text})
    assert r.status_code == 201, r.text
    return r.json()


def picture(owner, data, size=(1080, 1080), frame=None):
    doc = {"w": size[0], "h": size[1], "bg": {"color": "#15264d"}, "layers": [{"id": "t", "type": "text", "text": "Faith", "x": 80, "y": 400, "w": 900}]}
    files = {"file": ("p.jpg", data, "image/jpeg")}
    if frame:
        files["frame"] = ("f.jpg", frame, "image/jpeg")
    return owner.post("/api/designs", data={"name": "Post picture: Quote", "doc": json.dumps(doc), "create_key": str(uuid4())}, files=files)


# ---- A picture per post ---------------------------------------------------------------------------------------------------
def test_a_square_post_picture_saves_with_its_frame_and_becomes_the_posts_next_revision(owner, square):
    d = picture(owner, square, frame=square)
    assert d.status_code == 201, d.text
    d = d.json()
    assert (d["width"], d["height"]) == (1080, 1080) and d["doc"]["bg"]["media_id"]  # the frame is kept as a library picture
    post = a_post(owner)
    r = owner.post(f"/api/content/{post['id']}/revisions", json={"body": post["revisions"][0]["body"], "media_id": d["media_id"]})
    assert r.status_code == 201, r.text
    last = r.json()["revisions"][-1]
    assert last["rev"] == 2 and last["media_id"] == d["media_id"] and last["approved"] is False
    # the same picture again is no change: no revision to approve again
    assert owner.post(f"/api/content/{post['id']}/revisions", json={"body": post["revisions"][0]["body"], "media_id": d["media_id"]}).json()["latest_rev"] == 2
    # editing the words keeps the picture
    r = owner.post(f"/api/content/{post['id']}/revisions", json={"body": "Fear knocks. Faith answers."}).json()
    assert r["revisions"][-1]["media_id"] == d["media_id"]
    # a picture a post uses can't be deleted from under it
    assert owner.delete(f"/api/library/{d['media_id']}").status_code == 409
    # removing it is a revision too
    r = owner.post(f"/api/content/{post['id']}/revisions", json={"body": "Fear knocks. Faith answers.", "media_id": None}).json()
    assert r["revisions"][-1]["media_id"] is None and r["latest_rev"] == 4


def test_portrait_saves_and_a_size_that_does_not_match_its_picture_is_refused(owner, square):
    assert picture(owner, jpeg_of("1080x1350"), size=(1080, 1350)).status_code == 201
    assert picture(owner, square, size=(1080, 1350)).status_code == 422  # picture and layout disagree
    assert picture(owner, jpeg_of("900x900"), size=(900, 900)).status_code == 422  # not a size a builder makes


def test_only_a_posts_picture_changes_and_only_to_a_library_picture(owner, square):
    post = a_post(owner)
    body = post["revisions"][0]["body"]
    assert owner.post(f"/api/content/{post['id']}/revisions", json={"body": body, "media_id": 9999}).status_code == 422
    doc = owner.post("/api/library", files={"file": ("notes.txt", b"hello", "text/plain")}, data={"title": "Notes"}).json()
    assert owner.post(f"/api/content/{post['id']}/revisions", json={"body": body, "media_id": doc["id"]}).status_code == 422
    rec = owner.post("/api/library", files={"file": ("s.mp4", b"x" * 10, "video/mp4")}, data={"kind": "recording", "title": "S"}).json()
    svc = owner.post("/api/content", json={"kind": "broadcast", "title": "Sunday", "body": "x", "media_id": rec["id"]}).json()
    assert owner.post(f"/api/content/{svc['id']}/revisions", json={"body": "x", "media_id": None}).status_code == 422


def test_a_producer_sets_a_picture_but_only_an_admin_approves_it(owner, square):
    add_person(owner, "p@example.org", "producer")
    p = signed_in(owner.app, "p@example.org")
    post = a_post(p)
    d = picture(p, square).json()
    r = p.post(f"/api/content/{post['id']}/revisions", json={"body": post["revisions"][0]["body"], "media_id": d["media_id"]})
    assert r.status_code == 201
    assert p.post(f"/api/content/{post['id']}/revisions/2/approve").status_code == 403
    assert owner.post(f"/api/content/{post['id']}/revisions/2/approve").status_code == 200


# ---- The schedule wizard's title and description from the transcript -------------------------------------------------------
def service_with_transcript(app, owner, segments):
    rec = owner.post("/api/library", files={"file": ("s.mp4", b"x" * 10, "video/mp4")}, data={"kind": "recording", "title": "Sunday"}).json()
    from urpostcore.models import MediaItem
    from urpostcore.storage import media_path

    if segments is not None:
        with app.state.session_factory() as db:
            m = MediaItem(org_id=1, kind="document", title="transcript", filename="transcript.json", parent_id=rec["id"],
                          content_type="application/json", size=1, sha256="x")
            db.add(m)
            db.flush()
            path = media_path(app.state.settings.media_dir, m)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"segments": segments}))
            db.commit()
    c = owner.post("/api/content/from-media", json={"media_id": rec["id"]})
    assert c.status_code == 201, c.text
    return c.json()


SEGMENTS = [{"start": float(i * 20), "end": float(i * 20 + 20), "text": t} for i, t in enumerate([
    "Good morning church, turn with me to Acts chapter two.", "The same power that raised Christ lives in you.",
    "When fear knocks, let faith answer the door.", "This week, take one step of faith.", "God is not finished with you."] * 3)]
DESCRIBED = {"titles": ["Let Faith Answer the Door", "let faith answer the door", "The Power That Lives in You", "x" * 140],
             "description": "From Acts 2, a message about the power that lives in you.\n\nWatch and share.\n\n#Faith #Acts #Hope #Sunday #Church",
             "hashtags": ["#Faith"]}


def test_describe_writes_titles_and_a_description_from_the_transcript_and_changes_nothing(app, owner):
    with_key(owner)
    calls = []
    fake_ai(app, lambda s, u: DESCRIBED, calls)
    c = service_with_transcript(app, owner, SEGMENTS)
    r = owner.post("/api/postai", json={"task": "describe", "content_id": c["id"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["titles"] == ["Let Faith Answer the Door", "The Power That Lives in You"]  # the duplicate and the 140-char one dropped
    assert out["text"].startswith("From Acts 2") and "#" not in out["text"] and len(out["tags"]) <= 3
    user = calls[0]["messages"][-1]["content"]
    assert "[0:20] The same power that raised Christ lives in you." in user and "Transcript" in user
    assert owner.get(f"/api/content/{c['id']}").json()["revisions"][-1]["rev"] == 1  # only shown; nothing saved
    assert KEY not in r.text


def test_describe_says_what_is_missing_before_spending_anything(app, owner):
    with_key(owner)
    calls = []
    fake_ai(app, lambda s, u: DESCRIBED, calls)
    none = service_with_transcript(app, owner, None)
    r = owner.post("/api/postai", json={"task": "describe", "content_id": none["id"]})
    assert r.status_code == 409 and "no transcript" in r.json()["detail"]
    post = a_post(owner)
    assert owner.post("/api/postai", json={"task": "describe", "content_id": post["id"]}).status_code == 422
    assert owner.post("/api/postai", json={"task": "describe"}).status_code == 422
    assert calls == []
