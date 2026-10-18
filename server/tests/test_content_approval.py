from conftest import add_person, signed_in


def make(owner, body="Join us Sunday"):
    r = owner.post("/api/content", json={"kind": "post", "title": "Sunday", "body": body})
    assert r.status_code == 201, r.text
    return r.json()


def test_edit_adds_a_revision_and_never_changes_an_old_one(owner):
    c = make(owner)
    assert owner.post(f"/api/content/{c['id']}/revisions/1/approve").status_code == 200
    c2 = owner.post(f"/api/content/{c['id']}/revisions", json={"body": "Join us Sunday at 10"}).json()
    first, second = c2["revisions"]
    assert first["body"] == "Join us Sunday" and first["approved"] is True
    assert second["rev"] == 2 and second["approved"] is False
    assert c2["latest_approved_rev"] == 1 and c2["latest_rev"] == 2


def test_approval_is_for_the_exact_revision_and_idempotent(owner):
    c = make(owner)
    owner.post(f"/api/content/{c['id']}/revisions", json={"body": "v2"})
    owner.post(f"/api/content/{c['id']}/revisions/2/approve")
    again = owner.post(f"/api/content/{c['id']}/revisions/2/approve").json()
    assert [r["approved"] for r in again["revisions"]] == [False, True]
    assert owner.post(f"/api/content/{c['id']}/revisions/9/approve").status_code == 404


def test_contributor_cannot_approve(owner, app):
    add_person(owner, "c@example.org", "contributor")
    contributor = signed_in(app, "c@example.org")
    c = contributor.post("/api/content", json={"body": "hi"}).json()
    assert contributor.post(f"/api/content/{c['id']}/revisions/1/approve").status_code == 403
