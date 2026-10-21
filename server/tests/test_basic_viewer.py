"""A Viewer account may read with HTTP Basic (GET only), when URPOST_BASIC_VIEWER is on; never anything else."""

import base64

import pytest
from fastapi.testclient import TestClient

from conftest import PASSWORD, add_person, setup_org
from urpostcore import deps
from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_memory_engine


def basic(email, password=PASSWORD):
    return {"Authorization": "Basic " + base64.b64encode(f"{email}:{password}".encode()).decode()}


@pytest.fixture
def on(tmp_path):
    deps._basic_failures.clear()
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, publisher=False, basic_viewer=True), engine=make_memory_engine())
    owner = setup_org(TestClient(app))
    add_person(owner, "monitor@example.org", "viewer")
    add_person(owner, "producer@example.org", "producer")
    return owner, TestClient(app)


def test_off_by_default(app, owner):
    add_person(owner, "monitor@example.org", "viewer")
    assert TestClient(app).get("/api/auth/me", headers=basic("monitor@example.org")).status_code == 401


def test_a_viewer_can_read(on):
    _, c = on
    r = c.get("/api/auth/me", headers=basic("monitor@example.org"))
    assert r.status_code == 200 and r.json()["role"] == "viewer"
    assert c.get("/api/library", headers=basic("MONITOR@example.org")).status_code == 200
    assert not c.cookies  # no session is started


def test_it_never_writes(on):
    _, c = on
    h = basic("monitor@example.org")
    for method, url in (("POST", "/api/channels"), ("PUT", "/api/library/limits"), ("DELETE", "/api/library/1"), ("PATCH", "/api/library/1")):
        assert c.request(method, url, headers=h, json={}).status_code == 403


def test_only_viewers_may_use_it(on):
    _, c = on
    assert c.get("/api/auth/me", headers=basic("producer@example.org")).status_code == 401
    assert c.get("/api/auth/me", headers=basic("owner@example.org")).status_code == 401


def test_wrong_logins_are_refused_and_limited(on):
    _, c = on
    for _ in range(deps.BASIC_MAX_FAILURES):
        assert c.get("/api/auth/me", headers=basic("monitor@example.org", "nope")).status_code == 401
    assert c.get("/api/auth/me", headers=basic("monitor@example.org")).status_code == 429  # even the right one waits
    assert c.get("/api/auth/me", headers={"Authorization": "Basic !!!"}).status_code in (401, 429)


def test_a_cookie_session_still_wins_and_a_bad_header_is_just_signed_out(on):
    owner, c = on
    assert owner.get("/api/auth/me", headers=basic("monitor@example.org")).json()["role"] == "owner"
    assert c.get("/api/auth/me", headers={"Authorization": "Bearer x"}).status_code == 401
