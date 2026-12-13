from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

from fastapi.testclient import TestClient

from conftest import add_person, add_recording, needs_ffmpeg, setup_org, signed_in
from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_engine
from urpostcore.deps import COOKIE
from urpostcore.models import Organization

BASE = "/api/installation"


@needs_ffmpeg
def test_two_isolated_teams_can_practice_export_and_restore_simultaneously(tmp_path, short_video):
    def one(slug):
        settings = Settings(_env_file=None, data_dir=tmp_path/slug, publisher=False, backup_every_h=0)
        app = create_app(settings, engine=make_engine(settings))
        c = setup_org(TestClient(app), slug)
        assert c.post("/api/operations/practice", json={"title": slug, "approver": "Admin", "scenario": "first",
                      "alert_seen": True, "decision": 1}).json()["receipt"]["public_sends"] == 0
        mid = add_recording(c, short_video, slug)
        c.post("/api/content", json={"title": slug, "body": "Private to " + slug, "kind": "broadcast", "media_id": mid})
        c.post("/api/channels", json={"provider": "test", "name": "Sample", "token": "test-private-token"})
        c.put("/api/workspace/draft", json={"version": 0, "title": "autosave-only", "body": "unsaved private draft"})
        status = c.get(BASE)
        assert status.status_code == 200 and status.json()["isolated"]
        backup = c.post(BASE + "/rehearse")
        assert backup.status_code == 200, backup.text
        assert backup.json()["title"] == slug and backup.json()["sha256"] == sha256(short_video.read_bytes()).hexdigest()
        assert not list(settings.data_dir.glob(".drill-*"))
        assert c.get(BASE).json()["drill"]["media"]
        payload = c.get(BASE + "/export")
        assert "test-private-token" not in payload.text and "autosave-only" not in payload.text and "sealed" not in payload.text
        assert [c["title"] for c in payload.json()["content"]] == [slug]
        return c
    with ThreadPoolExecutor(2) as pool:
        a, b = list(pool.map(one, ["chapel-one", "chapel-two"]))
    for source, other in [(a,b), (b,a)]:
        outsider = TestClient(other.app)
        outsider.cookies.set(COOKIE, source.cookies[COOKIE])
        assert outsider.get(BASE + "/export").status_code == 401
    assert (tmp_path / "chapel-one/secret.key").read_bytes() != (tmp_path / "chapel-two/secret.key").read_bytes()


def test_admin_cannot_export_and_an_owner_cannot_cross_organizations(owner, app):
    add_person(owner, "admin@example.org", "admin")
    admin = signed_in(app, "admin@example.org")
    assert admin.get(BASE).status_code == admin.get(BASE + "/export").status_code == admin.post(BASE + "/rehearse").status_code == 403
    from urpostcore.scope import Scope
    from urpostcore.models import ContentItem
    with app.state.session_factory() as db:
        org = Organization(name="Elsewhere", slug="other")
        db.add(org)
        db.flush()
        Scope(db, org.id).add(ContentItem(title="cross-tenant marker"))
        db.commit()
    assert "cross-tenant marker" not in owner.get(BASE + "/export").text
    assert not owner.get(BASE).json()["isolated"]
    assert owner.post(BASE + "/rehearse").status_code == 409
