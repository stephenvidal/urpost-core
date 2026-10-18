from conftest import PASSWORD, add_person, signed_in


def test_setup_once_and_sign_in(client, app):
    assert client.get("/api/auth/me").status_code == 401
    r = client.post("/api/setup", json={"org_name": "RORE", "slug": "rore", "email": "A@Example.org", "password": PASSWORD})
    assert r.status_code == 201
    me = client.get("/api/auth/me").json()
    assert me["role"] == "owner" and me["email"] == "a@example.org" and me["org"]["slug"] == "rore"
    again = client.post("/api/setup", json={"org_name": "X", "slug": "x1", "email": "b@example.org", "password": PASSWORD})
    assert again.status_code == 409


def test_wrong_password_and_logout(owner, app):
    from fastapi.testclient import TestClient

    other = TestClient(app)
    assert other.post("/api/auth/login", json={"email": "owner@example.org", "password": "nope-nope-nope"}).status_code == 401
    owner.post("/api/auth/logout")
    assert owner.get("/api/auth/me").status_code == 401


def test_roles_limit_what_people_can_do(owner, app):
    add_person(owner, "viewer@example.org", "viewer")
    add_person(owner, "rev@example.org", "reviewer")
    viewer = signed_in(app, "viewer@example.org")
    assert viewer.get("/api/people").status_code == 403
    assert viewer.post("/api/content", json={"title": "x", "body": "y"}).status_code == 403
    reviewer = signed_in(app, "rev@example.org")
    assert "content.approve" in reviewer.get("/api/auth/me").json()["permissions"]
    assert reviewer.post("/api/library", files={"file": ("a.txt", b"x")}).status_code == 403


def test_organization_keeps_at_least_one_owner(owner):
    uid = owner.get("/api/people").json()[0]["user_id"]
    assert owner.patch(f"/api/people/{uid}", json={"role": "admin"}).status_code == 409


def test_admin_cannot_make_owners(owner, app):
    add_person(owner, "admin@example.org", "admin")
    admin = signed_in(app, "admin@example.org")
    r = admin.post("/api/people", json={"email": "o2@example.org", "password": PASSWORD, "role": "owner"})
    assert r.status_code == 403


def test_setup_status_flips_after_setup(client):
    assert client.get("/api/setup/status").json() == {"needs_setup": True}
    client.post("/api/setup", json={"org_name": "R", "slug": "rore", "email": "a@example.org", "password": PASSWORD})
    assert client.get("/api/setup/status").json() == {"needs_setup": False}
