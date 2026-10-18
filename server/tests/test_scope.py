"""Organization isolation is structural: these tests fail if a new table or route skips the scope."""

import re
from pathlib import Path

import pytest
from sqlalchemy import inspect

from conftest import PASSWORD, add_person, setup_org, signed_in
from urpostcore import models
from urpostcore.db import Base
from urpostcore.scope import Scope


def test_every_table_with_org_id_is_declared_org_owned():
    owned = {m.__tablename__ for m in models.ORG_OWNED}
    with_org = {t.name for t in Base.metadata.sorted_tables if "org_id" in t.columns}
    # login_sessions carry org_id as the session's active organization, not as org data
    assert with_org - {"login_sessions"} == owned


def test_scope_refuses_models_that_are_not_org_data(app):
    with app.state.session_factory() as db:
        with pytest.raises(TypeError):
            Scope(db, 1).select(models.User)


def test_routes_never_query_org_models_directly():
    """api/ code reaches org data through auth.scope; a raw db.query on an org-owned model is a leak."""
    names = "|".join(m.__name__ for m in models.ORG_OWNED)
    bad = re.compile(rf"(db\.query\(\s*(?:{names})\b|select\(\s*(?:{names})\b)")
    for path in Path(__file__).parent.parent.joinpath("urpostcore", "api").glob("*.py"):
        text = path.read_text()
        for m in bad.finditer(text):
            line = text[: m.start()].count("\n") + 1
            pytest.fail(f"{path.name}:{line} queries an org-owned model without Scope")


def test_two_organizations_never_see_each_other(app, client):
    from fastapi.testclient import TestClient

    one = setup_org(client, "one", "a@one.org")
    one.post("/api/content", json={"title": "secret", "body": "b"})
    with app.state.session_factory() as db:
        from urpostcore.security import hash_password

        org = models.Organization(slug="two", name="Two")
        user = models.User(email="b@two.org", password_hash=hash_password(PASSWORD))
        db.add_all([org, user])
        db.flush()
        db.add(models.Membership(org_id=org.id, user_id=user.id, role="owner"))
        db.commit()
    two = signed_in(app, "b@two.org")
    assert two.get("/api/content").json() == []
    assert two.get("/api/content/1").status_code == 404
    assert two.post("/api/content/1/revisions/1/approve").status_code == 404
    assert [p["email"] for p in two.get("/api/people").json()] == ["b@two.org"]
