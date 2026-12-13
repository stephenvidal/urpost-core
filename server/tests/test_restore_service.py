"""A silent, disposable restore drill with the recording recovered separately from the database archive."""

import hashlib
import json
import shutil
import zipfile

import pytest
from fastapi.testclient import TestClient

from conftest import PASSWORD, approve_latest, needs_ffmpeg, schedule_live
from test_blackouts import bright_video, loudest, wait_prepared
from test_program import length, rgb
from test_series import channel, make_series, slots
from test_service_details import save
from urpostcore.app import create_app
from urpostcore.backup import create_backup, restore
from urpostcore.config import Settings
from urpostcore.db import make_engine
from urpostcore.models import MediaItem
from urpostcore.storage import media_path


@needs_ffmpeg
def test_restore_scheduled_service_date_and_playable_copy_in_an_isolated_install(live, tmp_path, bright_video):
    src = live.app.state.settings
    assert not src.publisher
    s = make_series(live)
    details = save(live, s["slots"][0], title="Peace in the storm", description="A reflection on Mark 4.").json()
    booked = schedule_live(live, bright_video, [channel(live, "Rehearsal only")], privacy="private", hours=72)
    cid = booked["content_id"]
    assert live.put(f"/api/services/{cid}/airs", json={"end_s": 9, "blackouts": [{"start_s": 3, "end_s": 6}]}).is_success
    assert approve_latest(live, cid) == 2
    wait_prepared()
    archive = create_backup(src)
    with zipfile.ZipFile(archive) as z:
        manifest = json.loads(z.read("manifest.json"))
    dest = Settings(_env_file=None, data_dir=tmp_path / "spare", publisher=False)
    restore(archive, dest.data_dir)
    engine = make_engine(dest)
    spare = create_app(dest, engine=engine)
    try:
        with TestClient(spare) as client:
            assert client.post("/api/auth/login", json={"email": "owner@example.org", "password": PASSWORD}).is_success
            assert all(ch["provider"] == "test" for ch in client.get("/api/channels").json())
            assert slots(client)[0] == details
            restored = client.get(f"/api/content/{cid}").json()
            assert restored["latest_approved_rev"] == restored["airs"]["rev"] == 2
            assert restored["airs"]["privacy"] == "private" and restored["airs"]["at"] == booked["scheduled_at"]
            kit = f"/api/planb/{booked['id']}"
            assert client.get(kit).json()["recording"] is None
            # Recover independently held media and compare it with the backup manifest before allowing the rehearsal.
            row, = [m for m in manifest["media"] if m["id"] == restored["media_id"]]
            with spare.state.session_factory() as db:
                m = db.get(MediaItem, row["id"])
                recovered = media_path(dest.media_dir, m)
                recovered.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(bright_video, recovered)
                assert recovered.stat().st_size == row["size"]
                with recovered.open("rb") as handle:
                    assert hashlib.file_digest(handle, "sha256").hexdigest() == row["sha256"]
            spare.state.broadcaster.prepare(booked["bid"])
            recording = client.get(kit).json()["recording"]
            assert recording["composite"]
            r = client.get(recording["download"])
            assert r.is_success, r.content[:100]
            output = tmp_path / "offline.mp4"
            output.write_bytes(r.content)
            assert length(output) == pytest.approx(9, abs=0.3)
            assert max(rgb(output, 4)) < 15 and loudest(output, 4, 1) < -60
            assert loudest(output, 1, 1) > -30 and loudest(output, 7, 1) > -30
            entry, = client.get("/api/calendar").json()
            assert entry["status"] == "scheduled" and not entry["deliveries"]
    finally:
        engine.dispose()
