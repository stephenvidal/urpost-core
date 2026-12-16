"""Designs (thumbnails and title cards): saved with their layout so they reopen, and a thumbnail is part of what
a person approves, so an approved picture never changes underneath them."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from conftest import add_person, signed_in
from fake_platforms import FakePlatforms
from urpostcore.broadcast import youtube
from urpostcore.broadcast.providers import BroadcastCtx
from urpostcore.platforms import http as platform_http

JPEG = b"\xff\xd8\xff\xe0" + b"j" * 2000
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 500


def layout(**over):
    return {"w": 1280, "h": 720, "bg": {"color": "#15264d"},
            "layers": [{"id": "t1", "type": "text", "text": "Walking in the Spirit", "x": 80, "y": 400, "w": 900}]} | over


def new_design(c, name="Sunday thumbnail", doc=None, image=JPEG, mime="image/jpeg"):
    return c.post("/api/designs", data={"name": name, "doc": json.dumps(doc or layout())}, files={"file": ("d.jpg", image, mime)})


def test_a_design_is_saved_with_its_layout_and_picture(owner):
    r = new_design(owner)
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["name"] == "Sunday thumbnail" and (d["width"], d["height"]) == (1280, 720) and d["version"] == 1
    assert d["doc"]["layers"][0]["text"] == "Walking in the Spirit"
    pic = owner.get(f"/api/library/{d['media_id']}").json()
    assert pic["kind"] == "image" and pic["content_type"] == "image/jpeg" and pic["design_id"] == d["id"]
    assert owner.get(f"/api/library/{d['media_id']}/file").content == JPEG
    assert [x["id"] for x in owner.get("/api/designs").json()] == [d["id"]]
    assert "doc" not in owner.get("/api/designs").json()[0]  # the list stays light
    assert owner.get(f"/api/designs/{d['id']}").json()["doc"] == layout()


def test_only_a_real_picture_and_a_sane_layout_are_accepted(owner):
    assert new_design(owner, image=b"<svg/>", mime="image/svg+xml").status_code == 422
    assert new_design(owner, image=b"not a jpeg", mime="image/jpeg").status_code == 422
    assert new_design(owner, doc=layout(w=50)).status_code == 422
    assert new_design(owner, doc=layout(layers=[{"type": "image", "media_id": 999}])).status_code == 422
    assert owner.post("/api/designs", data={"name": "x", "doc": "{nope"}, files={"file": ("d.jpg", JPEG, "image/jpeg")}).status_code == 422
    assert new_design(owner, name="   ").status_code == 422
    assert owner.get("/api/designs").json() == []


def test_an_empty_photo_frame_is_not_a_missing_picture(owner):
    frame = {"id": "p", "type": "image", "media_id": 0, "slot": "photo", "x": 0, "y": 0, "w": 400, "h": 400}
    assert new_design(owner, doc=layout(layers=[frame])).status_code == 201


def test_saving_again_replaces_the_picture_and_refuses_a_stale_editor(owner):
    d = new_design(owner).json()
    first = d["media_id"]
    r = owner.put(f"/api/designs/{d['id']}", data={"name": "Sunday thumbnail v2", "doc": json.dumps(layout(w=1080, h=1080)), "version": 1},
                  files={"file": ("d.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    d2 = r.json()
    assert d2["version"] == 2 and d2["media_id"] != first and (d2["width"], d2["height"]) == (1080, 1080) and not d2["kept_previous"]
    assert owner.get(f"/api/library/{first}").status_code == 404  # nothing used it, so it went
    assert owner.get(f"/api/library/{d2['media_id']}/file").content == PNG
    stale = owner.put(f"/api/designs/{d['id']}", data={"name": "x", "doc": json.dumps(layout()), "version": 1},
                      files={"file": ("d.jpg", JPEG, "image/jpeg")})
    assert stale.status_code == 409


def test_a_picture_content_uses_is_kept_when_the_design_changes_or_goes(owner):
    d = new_design(owner).json()
    post = owner.post("/api/content", json={"title": "Sunday", "body": "Join us", "thumbnail_id": d["media_id"]}).json()
    owner.post(f"/api/content/{post['id']}/revisions/1/approve")
    r = owner.put(f"/api/designs/{d['id']}", data={"name": "v2", "doc": json.dumps(layout()), "version": 1},
                  files={"file": ("d.jpg", JPEG + b"2", "image/jpeg")}).json()
    assert r["kept_previous"]
    old = owner.get(f"/api/library/{d['media_id']}").json()
    assert old["design_id"] is None and owner.get(f"/api/library/{d['media_id']}/file").content == JPEG  # the approved one, unchanged
    assert owner.delete(f"/api/library/{d['media_id']}").status_code == 409
    gone = owner.delete(f"/api/designs/{d['id']}").json()
    assert gone == {"ok": True, "kept_image": False}  # the newest picture wasn't used by anything
    assert owner.get(f"/api/library/{r['media_id']}").status_code == 404
    assert owner.get(f"/api/designs/{d['id']}").status_code == 404


def test_deleting_a_design_picture_from_the_library_deletes_the_design(owner):
    d = new_design(owner).json()
    assert owner.delete(f"/api/library/{d['media_id']}").status_code == 200
    assert owner.get("/api/designs").json() == []


def test_a_picture_another_design_draws_cannot_be_deleted(owner):
    bg = owner.post("/api/library", files={"file": ("speaker.jpg", JPEG, "image/jpeg")}, data={"kind": "image"}).json()
    new_design(owner, doc=layout(bg={"media_id": bg["id"], "color": "#000"}))
    r = owner.delete(f"/api/library/{bg['id']}")
    assert r.status_code == 409 and "design" in r.json()["detail"]["message"]


def test_who_can_make_and_delete_designs(owner, app):
    add_person(owner, "c@example.org", "contributor")
    add_person(owner, "v@example.org", "viewer")
    viewer, contributor = signed_in(app, "v@example.org"), signed_in(app, "c@example.org")
    assert new_design(viewer).status_code == 403
    mine = new_design(contributor).json()
    theirs = new_design(owner).json()
    assert contributor.delete(f"/api/designs/{theirs['id']}").status_code == 403
    assert contributor.delete(f"/api/designs/{mine['id']}").status_code == 200
    assert owner.delete(f"/api/designs/{theirs['id']}").status_code == 200


def test_the_thumbnail_is_part_of_the_approved_revision(owner):
    d = new_design(owner).json()
    c = owner.post("/api/content", json={"title": "Sunday", "body": "Join us"}).json()
    owner.post(f"/api/content/{c['id']}/revisions/1/approve")
    r = owner.post(f"/api/content/{c['id']}/revisions", json={"body": "Join us", "thumbnail_id": d["media_id"]}).json()
    last = r["revisions"][-1]
    assert last["rev"] == 2 and last["thumbnail_id"] == d["media_id"] and not last["approved"]  # a new picture needs approval
    kept = owner.post(f"/api/content/{c['id']}/revisions", json={"body": "Join us this Sunday"}).json()["revisions"][-1]
    assert kept["thumbnail_id"] == d["media_id"]  # changing the words keeps the picture
    off = owner.post(f"/api/content/{c['id']}/revisions", json={"body": "Join us", "thumbnail_id": None}).json()["revisions"][-1]
    assert off["thumbnail_id"] is None
    doc = owner.post("/api/library", files={"file": ("a.txt", b"x")}).json()
    assert owner.post(f"/api/content/{c['id']}/revisions", json={"body": "x", "thumbnail_id": doc["id"]}).status_code == 422


# ---- YouTube --------------------------------------------------------------------------------------------
@pytest.fixture
def fake():
    f = FakePlatforms()
    platform_http.set_transport(f.transport())
    yield f
    platform_http.set_transport(None)


def test_a_video_post_goes_up_with_its_approved_thumbnail(fake, tmp_path):
    from test_youtube_posts import AT, youtube_channel
    from urpostcore.app import create_app
    from urpostcore.config import Settings
    from urpostcore.db import make_memory_engine
    from fastapi.testclient import TestClient
    from conftest import setup_org

    app = create_app(Settings(_env_file=None, data_dir=tmp_path, publisher=False), engine=make_memory_engine())
    app.state.publisher.retry_delays_s = (0, 0)
    app.state.publisher.clock = lambda: AT + timedelta(minutes=1)
    owner = setup_org(TestClient(app))
    d = new_design(owner).json()
    m = owner.post("/api/library", files={"file": ("clip.mp4", b"v" * 4096, "video/mp4")}, data={"kind": "recording"}).json()
    item = owner.post("/api/content", json={"title": "Sunday clip", "body": "A word", "media_id": m["id"], "thumbnail_id": d["media_id"]}).json()
    owner.post(f"/api/content/{item['id']}/revisions/1/approve")
    cid = youtube_channel(owner)
    eid = owner.post("/api/calendar", json={"content_id": item["id"], "rev": 1, "scheduled_at": AT.isoformat(), "destinations": [cid]}).json()["id"]
    app.state.publisher.tick()
    app.state.publisher.wait(eid)
    vid = next(iter(fake.yt_uploads.values()))["video_id"]
    assert fake.thumbnails[vid] == [JPEG]
    with app.state.session_factory() as db:
        from urpostcore.models import Delivery
        assert db.query(Delivery).one().detail["thumbnail"] == "set"


def test_a_refused_thumbnail_never_fails_the_video(fake, tmp_path, monkeypatch):
    big = tmp_path / "big.jpg"
    big.write_bytes(b"\xff\xd8\xff" + b"x" * (2 * 1024 * 1024 + 10))
    assert youtube.set_thumbnail("t", "v1", big, "image/jpeg") == "not set: YouTube takes thumbnails up to 2 MB"
    assert youtube.set_thumbnail("t", "v1", tmp_path / "missing.jpg", "image/jpeg").startswith("not set")
    assert not fake.thumbnails


def test_a_live_event_gets_its_thumbnail_when_it_is_set_up(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(youtube, "access_token", lambda s: "t")
    pic = tmp_path / "card.jpg"
    pic.write_bytes(JPEG)
    ctx = BroadcastCtx(ref="7", title="Sunday", description="", publish_at=datetime.now(timezone.utc) + timedelta(hours=1),
                       privacy="unlisted", duration_s=60, media_root=tmp_path, thumbnail_path=pic, thumbnail_mime="image/jpeg")
    res = youtube.YouTubeProvider().prime(None, {}, ctx)
    assert res["thumbnail"] == "set" and fake.thumbnails[res["external_id"]] == [JPEG]


def test_existing_large_thumbnail_is_fitted_without_modifying_library(fake, tmp_path):
    from test_thumbnail_fit import photo
    path = tmp_path / "original.png"
    original = photo("RGB")
    path.write_bytes(original)
    assert youtube.set_thumbnail("t", "v1", path, "image/png") == "set"
    data, = fake.thumbnails["v1"]
    assert len(data) < 2_000_000 and data.startswith(b"\xff\xd8")
    assert path.read_bytes() == original
