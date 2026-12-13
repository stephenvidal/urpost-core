from conftest import add_person, signed_in


def test_private_resume_then_consume_once(app, owner):
    path = "/api/workspace/draft"
    payload = {"version": 0, "title": "Sunday", "body": "An invitation", "plan": {"channels": ["facebook"]}}
    draft = owner.put(path, json=payload).json()
    assert draft["version"] == 1 and draft["value"]["title"] == "Sunday"
    add_person(owner, "crew@example.org", "producer")
    other = signed_in(app, "crew@example.org")
    assert other.get(path).json()["value"] == {}
    assert owner.put(path, json=payload).status_code == 409
    post = {"title": "Sunday", "body": "Welcome", "compose_version": 1}
    assert owner.post("/api/content", json={**post, "media_id": 9999}).status_code == 422
    assert owner.get(path).json()["version"] == 1
    assert owner.post("/api/content", json=post).status_code == 201
    assert owner.post("/api/content", json=post).status_code == 409
    assert owner.get(path).json()["value"] == {}
    assert len(other.get("/api/content").json()) == 1


def test_discard_prevents_revival(app, owner):
    path = "/api/workspace/draft"
    add_person(owner, "visitor@example.org", "viewer")
    viewer = signed_in(app, "visitor@example.org")
    assert viewer.get(path).status_code == 403
    assert viewer.put(path, json={"version": 0}).status_code == 403
    assert owner.delete(path + "?version=0").status_code == 200
    assert owner.put(path, json={"version": 0, "title": "stale"}).status_code == 409
