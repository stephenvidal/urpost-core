"""The off-site backup copy: encrypted before it leaves, restore-tested, never printing the key. Fake R2 only."""
import zipfile

import httpx
import pytest

from test_streambox import FakeR2, save_r2
from urpostcore import backup, offsite


class ReadableR2(FakeR2):
    def handle(self, request):
        if request.method == "GET" and "Credential=GOODKEY/" in request.headers.get("authorization", ""):
            name = request.url.path.split("/", 2)[2] if request.url.path.count("/") >= 2 else ""
            return httpx.Response(200, content=self.objects[name]) if name in self.objects else httpx.Response(404)
        return super().handle(request)


@pytest.fixture
def r2(live):
    fake = ReadableR2()
    live.app.state.r2_transport = fake.transport
    return fake


def test_encrypt_round_trip_and_wrong_key(tmp_path):
    src = tmp_path / "a.bin"
    src.write_bytes(b"x" * (offsite.CHUNK + 10))
    key = offsite.new_key()
    offsite.encrypt_file(src, tmp_path / "a.enc", key)
    assert b"x" * 64 not in (tmp_path / "a.enc").read_bytes()
    offsite.decrypt_file(tmp_path / "a.enc", tmp_path / "a.out", key)
    assert (tmp_path / "a.out").read_bytes() == src.read_bytes()
    with pytest.raises(offsite.OffsiteError):
        offsite.decrypt_file(tmp_path / "a.enc", tmp_path / "b.out", offsite.new_key())


def test_it_needs_the_r2_login_first(owner, r2):
    assert owner.post("/api/offsite/enable").status_code == 409
    assert owner.post("/api/offsite/run").status_code == 409


def test_copy_goes_up_encrypted_and_the_restore_test_passes(live, r2):
    assert save_r2(live).status_code == 200
    on = live.post("/api/offsite/enable").json()
    key = on["recovery_key"]
    assert on["enabled"] and "recovery_key" not in live.get("/api/offsite").json()
    assert live.post("/api/offsite/run").status_code == 200
    (name,) = [n for n in r2.objects if n.startswith("backups/core-")]
    blob = r2.objects[name]
    assert not blob.startswith(b"PK") and b"secret.key" not in blob  # not a plain zip
    st = live.get("/api/offsite").json()
    assert st["last_ok_at"] and st["last_verified_at"] is None
    res = live.post("/api/offsite/verify").json()["result"]
    assert res["database"] == "ok" and res["key"] is True and res["organizations"] == 1
    assert live.get("/api/offsite").json()["last_verified_at"]
    assert key not in str(live.get("/api/offsite").json()) and key not in str(live.get("/api/activity").json())


def test_nightly_backup_copies_off_site_and_a_failure_keeps_the_local_backup(live, r2):
    save_r2(live)
    live.post("/api/offsite/enable")
    zp = backup.create_backup(live.app.state.settings)
    offsite.run_all(live.app.state.settings, live.app.state.session_factory, live.app.state.box, zp, transport=r2.transport)
    assert any(n.startswith("backups/") for n in r2.objects)
    bad = ReadableR2()
    bad.handle = lambda request: httpx.Response(403)  # R2 refuses everything
    offsite.run_all(live.app.state.settings, live.app.state.session_factory, live.app.state.box, zp, transport=httpx.MockTransport(bad.handle))
    assert zp.exists() and live.get("/api/offsite").json()["last_error"]


def test_restore_from_the_downloaded_file(live, r2, tmp_path):
    save_r2(live)
    key = live.post("/api/offsite/enable").json()["recovery_key"]
    live.post("/api/offsite/run")
    (name,) = [n for n in r2.objects if n.startswith("backups/")]
    enc = tmp_path / "got.enc"
    enc.write_bytes(r2.objects[name])
    zp = tmp_path / "got.zip"
    offsite.decrypt_file(enc, zp, key)
    assert "core.db" in zipfile.ZipFile(zp).namelist()
    backup.restore(zp, tmp_path / "new")
    assert (tmp_path / "new" / "core.db").exists()


def test_only_owner_admin_and_readiness_row(owner, app):
    from conftest import add_person, signed_in

    add_person(owner, "p@example.org", "producer")
    assert signed_in(app, "p@example.org").get("/api/offsite").status_code == 403
    rows = {r["key"]: r for r in owner.get("/api/cutover").json()["rows"]}
    assert rows["offsite"]["state"] == "todo"
