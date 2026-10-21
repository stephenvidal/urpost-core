"""The Monitor role: read-only troubleshooting access that an admin can switch off at any time."""

import base64

import pytest
from fastapi.testclient import TestClient

from conftest import PASSWORD, add_person, setup_org
from urpostcore import deps
from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_memory_engine


def basic(email):
    return {"Authorization": "Basic " + base64.b64encode(f"{email}:{PASSWORD}".encode()).decode()}


@pytest.fixture
def env(tmp_path):
    deps._basic_failures.clear()
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, publisher=False, basic_viewer=True), engine=make_memory_engine())
    owner = setup_org(TestClient(app))
    add_person(owner, "mon@example.org", "monitor")
    uid = next(p["user_id"] for p in owner.get("/api/people").json() if p["email"] == "mon@example.org")
    return owner, TestClient(app), uid


def test_monitor_reads_jobs_addons_and_activity(env):
    _, c, _ = env
    h = basic("mon@example.org")
    assert c.get("/api/auth/me", headers=h).json()["role"] == "monitor"
    for url in ("/api/jobs", "/api/jobs/kinds", "/api/addons", "/api/activity", "/api/library", "/api/calendar"):
        assert c.get(url, headers=h).status_code == 200, url
    rows = c.get("/api/activity", headers=h).json()
    assert any(e["action"] == "person.add" for e in rows)
    assert c.get(f"/api/activity?after={rows[-1]['id']}", headers=h).json() == []


def test_monitor_cannot_write(env):
    _, c, _ = env
    assert c.post("/api/jobs", json={"kind": "x"}, headers=basic("mon@example.org")).status_code == 403
    c.post("/api/auth/login", json={"email": "mon@example.org", "password": PASSWORD})  # a real session can't write either
    assert c.post("/api/jobs", json={"kind": "x"}).status_code == 403
    assert c.post("/api/addons", json={"name": "n", "scopes": [], "kinds": []}).status_code == 403
    assert c.get("/api/people").status_code == 403


def test_other_roles_do_not_read_the_log(env):
    owner, c, _ = env
    add_person(owner, "rev@example.org", "reviewer")
    c.post("/api/auth/login", json={"email": "rev@example.org", "password": PASSWORD})
    assert c.get("/api/activity").status_code == 403


def test_switching_off_signs_out_and_refuses(env):
    owner, c, uid = env
    assert c.post("/api/auth/login", json={"email": "mon@example.org", "password": PASSWORD}).status_code == 200
    assert c.get("/api/auth/me").status_code == 200
    r = owner.patch(f"/api/people/{uid}", json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    assert c.get("/api/auth/me").status_code == 401  # the open session is gone
    assert TestClient(c.app).get("/api/auth/me", headers=basic("mon@example.org")).status_code == 401
    assert TestClient(c.app).post("/api/auth/login", json={"email": "mon@example.org", "password": PASSWORD}).status_code == 403
    assert next(p for p in owner.get("/api/people").json() if p["user_id"] == uid)["active"] is False
    owner.patch(f"/api/people/{uid}", json={"active": True})
    assert TestClient(c.app).get("/api/auth/me", headers=basic("mon@example.org")).status_code == 200
    actions = [e["action"] for e in owner.get("/api/activity").json()]
    assert "person.off" in actions and "person.on" in actions


def test_off_switch_guards(env):
    owner, c, uid = env
    me = owner.get("/api/auth/me").json()
    owner_id = next(p["user_id"] for p in owner.get("/api/people").json() if p["email"] == me["email"])
    assert owner.patch(f"/api/people/{owner_id}", json={"active": False}).status_code == 409
    add_person(owner, "adm@example.org", "admin")
    admin = TestClient(c.app)
    admin.post("/api/auth/login", json={"email": "adm@example.org", "password": PASSWORD})
    assert admin.patch(f"/api/people/{owner_id}", json={"active": False}).status_code == 403
    assert admin.patch(f"/api/people/{uid}", json={"active": False}).status_code == 200  # an admin may switch the monitor off
