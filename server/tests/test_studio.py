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


def layout():
    return {"w": 1280, "h": 720, "bg": {"color": "#15264d"},
            "layers": [{"id": "t1", "type": "text", "slot": "title", "text": "Title", "x": 80, "y": 400, "w": 900}]}


def test_templates_are_saved_listed_and_removed(app, owner):
    r = owner.post("/api/studio/templates", json={"name": "Sunday look", "doc": layout()})
    assert r.status_code == 201, r.text
    t = r.json()
    assert (t["width"], t["height"]) == (1280, 720) and t["doc"]["layers"][0]["slot"] == "title"
    assert [x["id"] for x in owner.get("/api/studio/templates").json()] == [t["id"]]
    assert owner.post("/api/studio/templates", json={"name": " ", "doc": layout()}).status_code == 422
    assert owner.post("/api/studio/templates", json={"name": "x", "doc": {"w": 5, "h": 5}}).status_code == 422
    add_person(owner, "pro@example.org", "producer")
    pro = signed_in(app, "pro@example.org")
    assert pro.delete(f"/api/studio/templates/{t['id']}").status_code == 403  # not theirs
    assert owner.delete(f"/api/studio/templates/{t['id']}").status_code == 200
    assert owner.get("/api/studio/templates").json() == []
    assert owner.delete(f"/api/studio/templates/{t['id']}").status_code == 404


def test_a_picture_a_template_uses_stays_in_the_library(owner):
    mid = logo(owner)
    d = layout()
    d["bg"]["media_id"] = mid
    assert owner.post("/api/studio/templates", json={"name": "With photo", "doc": d}).status_code == 201
    assert owner.delete(f"/api/library/{mid}").status_code == 409


def test_a_schedule_keeps_a_look_and_forgets_it_when_the_design_goes(owner):
    import json as _json
    from test_designs import JPEG, layout
    from test_series import make_series
    s = make_series(owner)
    assert s["look_design_id"] is None
    d = owner.post("/api/designs", data={"name": "Sunday look", "doc": _json.dumps(layout())}, files={"file": ("d.jpg", JPEG, "image/jpeg")}).json()
    r = owner.patch(f"/api/series/{s['id']}", json={"look_design_id": d["id"]})
    assert r.status_code == 200 and r.json()["look_design_id"] == d["id"]
    assert owner.patch(f"/api/series/{s['id']}", json={"look_design_id": 9999}).status_code == 422
    square = owner.post("/api/designs", data={"name": "Square", "doc": _json.dumps(layout(w=1080, h=1080))}, files={"file": ("d.jpg", JPEG, "image/jpeg")}).json()
    assert owner.patch(f"/api/series/{s['id']}", json={"look_design_id": square["id"]}).status_code == 422
    assert owner.delete(f"/api/designs/{d['id']}").status_code == 200
    assert owner.get("/api/series").json()[0]["look_design_id"] is None
    assert owner.patch(f"/api/series/{s['id']}", json={"look_design_id": None}).status_code == 200
