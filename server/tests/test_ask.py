"""Ask urPost search: finds what the organization owns, nothing else, changes nothing, calls no AI."""

from conftest import add_person, setup_org, signed_in
from fastapi.testclient import TestClient


def post(c, title, body):
    r = c.post("/api/content", json={"kind": "post", "title": title, "body": body})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def test_finds_posts_by_title_and_words_and_hides_archived(owner):
    a = post(owner, "Faith that holds", "Walk anyway, even in the dark.")
    b = post(owner, "Sunday recap", "A word about faith and courage")
    g = {x["name"]: x["items"] for x in owner.get("/api/ask/search", params={"q": "faith"}).json()["groups"]}
    assert {i["id"] for i in g["Posts"]} == {a, b}
    assert all(i["go"] == {"tab": "content", "open": {"content": i["id"]}} for i in g["Posts"])
    assert "faith" in next(i for i in g["Posts"] if i["id"] == b)["detail"].lower()
    assert owner.post(f"/api/content/{a}/archive").status_code == 200
    g = {x["name"]: x["items"] for x in owner.get("/api/ask/search", params={"q": "faith"}).json()["groups"]}
    assert [i["id"] for i in g["Posts"]] == [b]


def test_short_and_wildcard_queries(owner):
    post(owner, "100% sure", "x")
    assert owner.get("/api/ask/search", params={"q": "f"}).json()["groups"] == []
    assert owner.get("/api/ask/search", params={"q": "%%"}).json()["groups"] == []
    assert owner.get("/api/ask/search", params={"q": "100%"}).json()["groups"][0]["items"][0]["title"] == "100% sure"


def test_other_organizations_are_not_searched(app, owner):
    post(owner, "Private sermon note", "secret words")
    from conftest import PASSWORD
    from urpostcore import models
    from urpostcore.security import hash_password

    with app.state.session_factory() as db:
        org = models.Organization(slug="two", name="Two")
        user = models.User(email="b@two.org", password_hash=hash_password(PASSWORD))
        db.add_all([org, user])
        db.flush()
        db.add(models.Membership(org_id=org.id, user_id=user.id, role="owner"))
        db.commit()
    other = signed_in(app, "b@two.org")
    assert other.get("/api/ask/search", params={"q": "sermon"}).json()["groups"] == []
    assert other.get("/api/ask/search", params={"q": "secret"}).json()["groups"] == []


def test_viewer_can_search_and_signed_out_cannot(app, owner):
    post(owner, "Hello post", "hi")
    add_person(owner, "v@example.org", "viewer")
    assert signed_in(app, "v@example.org").get("/api/ask/search", params={"q": "hello"}).json()["groups"]
    assert TestClient(app).get("/api/ask/search", params={"q": "hello"}).status_code == 401
