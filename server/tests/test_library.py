from conftest import add_person, signed_in


def test_upload_download_and_hash(owner):
    r = owner.post("/api/library", files={"file": ("../evil name.txt", b"hello")}, data={"title": "Hi", "kind": "document"})
    assert r.status_code == 201
    m = r.json()
    assert m["size"] == 5 and len(m["sha256"]) == 64
    got = owner.get(f"/api/library/{m['id']}/file")
    assert got.content == b"hello"


def test_cannot_delete_a_file_content_uses(owner):
    m = owner.post("/api/library", files={"file": ("a.txt", b"x")}).json()
    owner.post("/api/content", json={"body": "b", "media_id": m["id"]})
    assert owner.delete(f"/api/library/{m['id']}").status_code == 409


def test_content_cannot_point_at_another_organizations_file(owner, app):
    m = owner.post("/api/library", files={"file": ("a.txt", b"x")}).json()
    from fastapi.testclient import TestClient

    from conftest import PASSWORD

    other = TestClient(app)
    # a second organization on the same install, made directly
    from urpostcore.models import Membership, Organization, User
    from urpostcore.security import hash_password

    with app.state.session_factory() as db:
        org = Organization(slug="other", name="Other")
        user = User(email="x@other.org", password_hash=hash_password(PASSWORD))
        db.add_all([org, user])
        db.flush()
        db.add(Membership(org_id=org.id, user_id=user.id, role="owner"))
        db.commit()
    other = signed_in(app, "x@other.org")
    assert other.get(f"/api/library/{m['id']}").status_code == 404
    assert other.get(f"/api/library/{m['id']}/file").status_code == 404
    assert other.post("/api/content", json={"body": "b", "media_id": m["id"]}).status_code == 422
