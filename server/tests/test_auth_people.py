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
    from urpostcore.api import auth

    auth._failures.clear()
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
    assert "content.approve" not in reviewer.get("/api/auth/me").json()["permissions"]  # an Admin approves (Nov 25 2026)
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


def _bad_logins(c, n, headers=None):
    return [c.post("/api/auth/login", json={"email": "owner@example.org", "password": "nope-nope-nope"}, headers=headers).status_code for _ in range(n)]


def test_ten_wrong_passwords_lock_that_address_for_a_while(owner, app):
    from fastapi.testclient import TestClient
    from urpostcore.api import auth

    auth._failures.clear()
    other = TestClient(app)
    assert _bad_logins(other, 10) == [401] * 10
    r = other.post("/api/auth/login", json={"email": "owner@example.org", "password": PASSWORD})
    assert r.status_code == 429  # even the right password waits
    auth._failures.clear()
    assert other.post("/api/auth/login", json={"email": "owner@example.org", "password": PASSWORD}).status_code == 200


def test_behind_a_trusted_proxy_one_visitor_does_not_lock_out_another(tmp_path):
    from fastapi.testclient import TestClient
    from conftest import setup_org
    from urpostcore.api import auth
    from urpostcore.app import create_app
    from urpostcore.config import Settings
    from urpostcore.db import make_memory_engine

    auth._failures.clear()
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, publisher=False, trusted_proxies="172.16.0.0/12"),
                     engine=make_memory_engine())
    setup_org(TestClient(app))
    c = TestClient(app, client=("172.17.0.5", 50000))  # the tunnel container
    mallory = {"CF-Connecting-IP": "203.0.113.9"}
    assert _bad_logins(c, 10, mallory) == [401] * 10
    assert _bad_logins(c, 1, mallory) == [429]
    ok = c.post("/api/auth/login", json={"email": "owner@example.org", "password": PASSWORD}, headers={"CF-Connecting-IP": "198.51.100.4"})
    assert ok.status_code == 200
    auth._failures.clear()


def test_proxy_headers_are_ignored_unless_the_peer_is_trusted(owner, app):
    from fastapi.testclient import TestClient
    from urpostcore.api import auth

    auth._failures.clear()
    c = TestClient(app)
    # Changing the header does not give a fresh allowance: with no trusted proxy it is not read.
    codes = [_bad_logins(c, 1, {"CF-Connecting-IP": f"203.0.113.{i}"})[0] for i in range(11)]
    assert codes[-1] == 429
    auth._failures.clear()
