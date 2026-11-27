"""A new team member's first day: an invite link, their own password, their own name, and Home's Get set up list."""

from fastapi.testclient import TestClient

from conftest import PASSWORD, add_person, signed_in

NEW = "new-password-123"


def _invite(owner, email="jordan@example.org", role="producer", name="Jordan"):
    r = owner.post("/api/people/invites", json={"email": email, "role": role, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def _token(inv: dict) -> str:
    return inv["path"].split("invite=", 1)[1]


def test_invite_link_lets_a_new_person_choose_a_password_and_join(app, owner):
    inv = _invite(owner)
    assert inv["role"] == "producer" and inv["path"].startswith("/?invite=")
    assert [i["email"] for i in owner.get("/api/people/invites").json()] == ["jordan@example.org"]

    guest = TestClient(app)
    info = guest.get(f"/api/invites/{_token(inv)}").json()
    assert info == {**info, "org": "RORE", "email": "jordan@example.org", "role": "producer", "has_account": False}

    assert guest.post(f"/api/invites/{_token(inv)}/accept", json={"name": "Jordan Lee", "password": "short"}).status_code == 422
    r = guest.post(f"/api/invites/{_token(inv)}/accept", json={"name": "Jordan Lee", "password": NEW})
    assert r.status_code == 200, r.text
    me = guest.get("/api/auth/me").json()
    assert (me["email"], me["name"], me["role"]) == ("jordan@example.org", "Jordan Lee", "producer")

    # used once: the same link never works again, and it leaves the open list
    assert TestClient(app).get(f"/api/invites/{_token(inv)}").status_code == 404
    assert TestClient(app).post(f"/api/invites/{_token(inv)}/accept", json={"password": NEW}).status_code == 404
    assert owner.get("/api/people/invites").json() == []
    assert TestClient(app).post("/api/auth/login", json={"email": "jordan@example.org", "password": NEW}).status_code == 200
    assert "person.joined" in [e["action"] for e in owner.get("/api/activity").json()]


def test_revoked_or_replaced_invites_stop_working(app, owner):
    first = _invite(owner)
    second = _invite(owner)  # a new link for the same address replaces the first
    assert TestClient(app).get(f"/api/invites/{_token(first)}").status_code == 404
    assert owner.delete(f"/api/people/invites/{second['id']}").status_code == 200
    assert TestClient(app).get(f"/api/invites/{_token(second)}").status_code == 404
    assert TestClient(app).get("/api/invites/nonsense").status_code == 404


def test_invite_rules(app, owner):
    add_person(owner, "admin@example.org", "admin")
    admin = signed_in(app, "admin@example.org")
    assert admin.post("/api/people/invites", json={"email": "x@example.org", "role": "owner"}).status_code == 403
    assert owner.post("/api/people/invites", json={"email": "x@example.org", "role": "wizard"}).status_code == 422
    assert owner.post("/api/people/invites", json={"email": "admin@example.org", "role": "viewer"}).status_code == 409
    add_person(owner, "prod@example.org", "producer")
    assert signed_in(app, "prod@example.org").post("/api/people/invites", json={"email": "y@example.org", "role": "viewer"}).status_code == 403


def test_an_existing_account_proves_its_own_password_and_is_never_reset(app, owner, tmp_path):
    # an account that exists (here: made in another organization) joins with its own password, which stays as it was
    with app.state.session_factory() as db:
        from urpostcore import models
        from urpostcore.security import hash_password

        org = models.Organization(slug="two", name="Two")
        db.add_all([org, models.User(email="both@example.org", password_hash=hash_password(PASSWORD))])
        db.commit()
    inv = _invite(owner, email="both@example.org", role="viewer")
    guest = TestClient(app)
    assert guest.get(f"/api/invites/{_token(inv)}").json()["has_account"] is True
    assert guest.post(f"/api/invites/{_token(inv)}/accept", json={"password": NEW}).status_code == 401
    assert guest.post(f"/api/invites/{_token(inv)}/accept", json={"password": PASSWORD}).status_code == 200
    assert signed_in(app, "both@example.org", org="rore").get("/api/auth/me").json()["role"] == "viewer"


def test_your_account_name_and_password(app, owner):
    add_person(owner, "jo@example.org", "producer")
    jo = signed_in(app, "jo@example.org")
    other_browser = signed_in(app, "jo@example.org")
    assert jo.patch("/api/auth/me", json={"name": "Jo Park"}).json()["name"] == "Jo Park"
    assert jo.post("/api/auth/password", json={"current": "wrong", "new": NEW}).status_code == 401
    assert jo.post("/api/auth/password", json={"current": PASSWORD, "new": PASSWORD}).status_code == 422
    assert jo.post("/api/auth/password", json={"current": PASSWORD, "new": NEW}).status_code == 200
    assert jo.get("/api/auth/me").status_code == 200  # this browser stays signed in
    assert other_browser.get("/api/auth/me").status_code == 401  # every other one is signed out
    assert TestClient(app).post("/api/auth/login", json={"email": "jo@example.org", "password": PASSWORD}).status_code == 401
    assert TestClient(app).post("/api/auth/login", json={"email": "jo@example.org", "password": NEW}).status_code == 200


def test_get_set_up_list_follows_what_exists_and_who_can_do_it(app, owner):
    first = owner.get("/api/getstarted").json()
    keys = [s["key"] for s in first["steps"]]
    assert keys[:5] == ["church", "channels", "team", "alerts", "schedule"] and first["done"] == 0
    assert all(s["can"] for s in first["steps"])

    add_person(owner, "prod@example.org", "producer")
    prod = signed_in(app, "prod@example.org").get("/api/getstarted").json()
    by = {s["key"]: s for s in prod["steps"]}
    assert by["team"]["done"] is True  # two people now
    assert by["channels"]["can"] is False and by["schedule"]["can"] is True and by["recording"]["can"] is True

    owner.post("/api/channels", json={"provider": "test", "name": "Test"})
    assert {s["key"]: s for s in owner.get("/api/getstarted").json()["steps"]}["channels"]["done"] is False  # test channels don't go live
