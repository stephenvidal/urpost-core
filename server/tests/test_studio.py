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


# ---- templates kept apart from thumbnails (Dec 2, 2026) -------------------------------------------------------

def tpl(c, name, doc=None):
    r = c.post("/api/studio/templates", json={"name": name, "doc": doc or layout()})
    assert r.status_code == 201, r.text
    return r.json()


def thumb_from(c, template_id, name="Sunday thumbnail"):
    r = c.post("/api/designs", data={"name": name, "doc": json.dumps(layout()), "template_id": str(template_id)},
               files={"file": ("d.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 201, r.text
    return r.json()


def test_using_a_template_makes_a_thumbnail_and_leaves_the_template_alone(owner):
    t = tpl(owner, "Sermon hero")
    d = thumb_from(owner, t["id"])
    assert d["template_id"] == t["id"]
    rows = owner.get("/api/studio/templates").json()
    assert len(rows) == 1 and rows[0]["doc"] == t["doc"] and rows[0]["version"] == 1 and rows[0]["used_by"] == 1
    assert owner.get(f"/api/designs/{d['id']}").json()["template_id"] == t["id"]
    # a removed or unknown template is not recorded
    assert thumb_from(owner, 9999)["template_id"] is None


def test_update_template_saves_over_it_and_a_stale_editor_is_refused(app, owner):
    t = tpl(owner, "Sermon hero")
    d = thumb_from(owner, t["id"])
    new = layout()
    new["layers"][0]["text"] = "Bigger title"
    r = owner.put(f"/api/studio/templates/{t['id']}", json={"version": 1, "doc": new})
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 2 and r.json()["doc"]["layers"][0]["text"] == "Bigger title"
    assert len(owner.get("/api/studio/templates").json()) == 1  # no copy made
    assert owner.put(f"/api/studio/templates/{t['id']}", json={"version": 1, "doc": new}).status_code == 409
    # the thumbnail made from it keeps its own layout
    assert owner.get(f"/api/designs/{d['id']}").json()["doc"]["layers"][0]["text"] == "Title"
    # a different size is a new template, not an update
    assert owner.put(f"/api/studio/templates/{t['id']}", json={"version": 2, "doc": layout() | {"w": 1080, "h": 1080}}).status_code == 422
    # renaming
    assert owner.put(f"/api/studio/templates/{t['id']}", json={"version": 2, "name": "Sermon hero bold"}).json()["name"] == "Sermon hero bold"
    # someone else's template: only its maker, an owner or an admin
    add_person(owner, "pro@example.org", "producer")
    pro = signed_in(app, "pro@example.org")
    assert pro.put(f"/api/studio/templates/{t['id']}", json={"version": 3, "name": "Mine"}).status_code == 403
    mine = tpl(pro, "Producer look")
    assert pro.put(f"/api/studio/templates/{mine['id']}", json={"version": 1, "name": "Producer look 2"}).status_code == 200


def test_a_template_name_is_used_once(owner):
    t = tpl(owner, "Sermon hero")
    r = owner.post("/api/studio/templates", json={"name": "  sermon HERO ", "doc": layout()})
    assert r.status_code == 409 and "Update template" in r.json()["detail"]
    other = tpl(owner, "Quote card")
    assert owner.put(f"/api/studio/templates/{other['id']}", json={"version": 1, "name": "Sermon Hero"}).status_code == 409
    assert owner.put(f"/api/studio/templates/{t['id']}", json={"version": 1, "name": "Sermon Hero"}).status_code == 200  # its own name


def test_removed_templates_go_to_recently_removed_and_come_back(owner):
    t = tpl(owner, "Sermon hero")
    assert owner.delete(f"/api/studio/templates/{t['id']}").status_code == 200
    assert owner.get("/api/studio/templates").json() == []
    item = [b for b in owner.get("/api/bin").json() if b["kind"] == "template"]
    assert item and item[0]["id"] == t["id"] and item[0]["name"] == "Sermon hero"
    tpl(owner, "Sermon hero")  # the name is free again
    r = owner.post(f"/api/bin/template/{t['id']}/restore")
    assert r.status_code == 200 and r.json()["name"] == "Sermon hero (2)"
    assert sorted(x["name"] for x in owner.get("/api/studio/templates").json()) == ["Sermon hero", "Sermon hero (2)"]
    assert owner.post(f"/api/bin/template/{t['id']}/restore").status_code == 404


def test_look_alikes_are_found_and_merged_into_one(owner):
    a = tpl(owner, "Sermon hero")
    b = tpl(owner, "Sermon hero 2")
    plain = layout()
    plain["layers"] += [{"id": "t2", "type": "text", "slot": "speaker", "text": "x", "x": 1, "y": 1, "w": 100}]
    c = tpl(owner, "My Sunday", plain)  # same name pattern? no; layers 1 of 2 the same: not alike
    other = layout()
    other["layers"] = [{"id": "s", "type": "shape", "shape": "rect", "x": 0, "y": 0, "w": 10, "h": 10}] * 3
    d = tpl(owner, "Totally different", other)
    square = tpl(owner, "Sermon hero copy", layout() | {"w": 1080, "h": 1080})
    groups = owner.get("/api/studio/templates/alike").json()
    assert len(groups) == 1 and sorted(groups[0]) == sorted([a["id"], b["id"]])
    assert c["id"] not in groups[0] and d["id"] not in groups[0] and square["id"] not in groups[0]
    made = thumb_from(owner, b["id"])
    assert owner.post("/api/studio/templates/merge", json={"keep": a["id"], "remove": [square["id"]]}).status_code == 422  # sizes differ
    assert owner.post("/api/studio/templates/merge", json={"keep": a["id"], "remove": [a["id"]]}).status_code == 422
    r = owner.post("/api/studio/templates/merge", json={"keep": a["id"], "remove": [b["id"]]})
    assert r.status_code == 200, r.text
    assert r.json()["kept"]["used_by"] == 1 and r.json()["removed"] == [b["id"]]
    assert owner.get(f"/api/designs/{made['id']}").json()["template_id"] == a["id"]
    assert b["id"] not in [x["id"] for x in owner.get("/api/studio/templates").json()]
    assert owner.get("/api/studio/templates/alike").json() == []
    assert any(x["kind"] == "template" and x["id"] == b["id"] for x in owner.get("/api/bin").json())


def test_rows_say_who_may_change_a_template(app, owner):
    t = tpl(owner, "Sermon hero")
    add_person(owner, "pro@example.org", "producer")
    pro = signed_in(app, "pro@example.org")
    assert owner.get("/api/studio/templates").json()[0]["can_change"] is True
    assert pro.get("/api/studio/templates").json()[0]["can_change"] is False
    assert tpl(pro, "Producer look")["can_change"] is True
    assert t["id"]
