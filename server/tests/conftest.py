from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_memory_engine

PASSWORD = "correct horse battery"


@pytest.fixture
def app(tmp_path):
    return create_app(Settings(_env_file=None, data_dir=tmp_path, publisher=False), engine=make_memory_engine())


@pytest.fixture
def client(app):
    return TestClient(app)


def setup_org(client: TestClient, slug="rore", email="owner@example.org") -> TestClient:
    r = client.post(
        "/api/setup",
        json={"org_name": slug.upper(), "slug": slug, "email": email, "password": PASSWORD},
    )
    assert r.status_code == 201, r.text
    return client


def add_person(owner: TestClient, email: str, role: str) -> None:
    r = owner.post("/api/people", json={"email": email, "password": PASSWORD, "role": role})
    assert r.status_code == 201, r.text


def signed_in(app, email: str, org: str | None = None) -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": PASSWORD, "org": org})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def owner(client):
    return setup_org(client)
