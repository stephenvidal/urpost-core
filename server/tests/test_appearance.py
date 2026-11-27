"""White label: the organization's colour, fonts and name (owner/admin) and a person's own mode and text size."""

from conftest import add_person, signed_in


def test_defaults_follow_the_church_year(owner):
    me = owner.get("/api/auth/me").json()
    a = me["org"]["appearance"]
    assert a["colour"] == "year" and a["display_font"] == "bodoni" and a["body_font"] == "hanken" and a["saved"] is False
    assert me["prefs"] == {"mode": "auto", "text_size": 100, "motion": "auto"}


def test_owner_saves_and_everyone_reads(owner, app):
    r = owner.put("/api/appearance", json={"colour": "custom", "custom": "#e0442a", "display_font": "fraunces", "body_font": "inter", "app_name": "Harbor Light Media"})
    assert r.status_code == 200, r.text
    add_person(owner, "viewer@x.org", "viewer")
    v = signed_in(app, "viewer@x.org")
    a = v.get("/api/auth/me").json()["org"]["appearance"]
    assert a["colour"] == "custom" and a["custom"] == "#E0442A" and a["app_name"] == "Harbor Light Media" and a["saved"]


def test_bad_choices_are_refused(owner):
    for body in ({"colour": "teal"}, {"custom": "red"}, {"display_font": "comic"}, {"body_font": "papyrus"}, {"logo_media_id": 99999}):
        assert owner.put("/api/appearance", json=body).status_code == 422, body
    assert owner.get("/api/appearance").json()["saved"] is False


def test_only_owner_or_admin_change_the_church_look(owner, app):
    add_person(owner, "producer@x.org", "producer")
    assert signed_in(app, "producer@x.org").put("/api/appearance", json={"colour": "feast"}).status_code == 403


def test_reset_goes_back_to_defaults(owner):
    owner.put("/api/appearance", json={"colour": "feast"})
    a = owner.put("/api/appearance", json={"reset": True}).json()
    assert a["colour"] == "year" and a["saved"] is False


def test_a_persons_look_is_theirs_alone(owner, app):
    add_person(owner, "viewer@x.org", "viewer")
    v = signed_in(app, "viewer@x.org")
    assert v.put("/api/appearance/me", json={"mode": "dark", "text_size": 140}).status_code == 200
    assert v.get("/api/auth/me").json()["prefs"] == {"mode": "dark", "text_size": 140, "motion": "auto"}
    assert owner.get("/api/auth/me").json()["prefs"]["text_size"] == 100
    for body in ({"mode": "sepia"}, {"text_size": 77}, {"motion": "wild"}):
        assert v.put("/api/appearance/me", json=body).status_code == 422, body
