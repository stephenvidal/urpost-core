"""Studio brand kit: one per organization, read by everyone, changed by owner/admin, never touches saved designs."""

import json

from conftest import add_person, signed_in

JPEG = b"\xff\xd8\xff\xe0" + b"j" * 2000


def logo(c):
    r = c.post("/api/designs", data={"name": "Logo", "doc": json.dumps({"w": 400, "h": 400, "bg": {"color": "#fff"}, "layers": []})},
               files={"file": ("l.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 201, r.text
    return r.json()["media_id"]


def test_defaults_then_saved(owner):
    k = owner.get("/api/studio/brand").json()
    assert k["saved"] is False and k["colors"]["primary"] == "#0e6b73" and k["heading_font"] == "bricolage"
    mid = logo(owner)
    r = owner.put("/api/studio/brand", json={"colors": {"primary": "#112233"}, "heading_font": "anton", "logo_media_id": mid})
    assert r.status_code == 200, r.text
    k = owner.get("/api/studio/brand").json()
    assert k["saved"] and k["colors"]["primary"] == "#112233" and k["colors"]["accent"] == "#e2b45c"
    assert k["heading_font"] == "anton" and k["body_font"] == "instrument" and k["logo_media_id"] == mid


def test_bad_values_are_refused(owner):
    assert owner.put("/api/studio/brand", json={"colors": {"primary": "teal"}}).status_code == 422
    assert owner.put("/api/studio/brand", json={"colors": {"sky": "#112233"}}).status_code == 422
    assert owner.put("/api/studio/brand", json={"heading_font": "comic"}).status_code == 422
    assert owner.put("/api/studio/brand", json={"logo_media_id": 999}).status_code == 422
    assert owner.get("/api/studio/brand").json()["saved"] is False


def test_the_logo_cannot_be_deleted_while_the_kit_uses_it_and_can_be_cleared(owner):
    mid = logo(owner)
    owner.put("/api/studio/brand", json={"logo_media_id": mid})
    assert owner.delete(f"/api/library/{mid}").status_code == 409
    assert owner.put("/api/studio/brand", json={"clear_logo": True}).json()["logo_media_id"] is None


def test_only_owner_and_admin_change_it(app, owner):
    add_person(owner, "pro@example.org", "producer")
    pro = signed_in(app, "pro@example.org")
    assert pro.get("/api/studio/brand").status_code == 200
    assert pro.put("/api/studio/brand", json={"heading_font": "anton"}).status_code == 403
