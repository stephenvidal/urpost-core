"""What the deploy timer and the container rely on: when it is quiet, and the backup."""

import json
import os
import sqlite3
import time
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from urpostcore import healthcheck
from urpostcore.backup import Backups, create_backup, list_backups, restore
from urpostcore.config import Settings
from urpostcore.db import make_engine, init_db
from urpostcore.models import Broadcast, CalendarEntry, ContentItem, MediaItem, Organization, Revision

NOW = datetime(2026, 10, 18, 12, 0, tzinfo=timezone.utc)


def seed(db: Session):
    org = Organization(slug="rore", name="RORE")
    db.add(org)
    db.flush()
    media = MediaItem(org_id=org.id, kind="recording", title="S", filename="s.mp4")
    content = ContentItem(org_id=org.id, kind="broadcast", title="Service")
    db.add_all([media, content])
    db.flush()
    rev = Revision(org_id=org.id, content_id=content.id, rev=1, body="x")
    db.add(rev)
    db.flush()
    return org, media, content, rev


def entry(db, org, content, rev, at, status="scheduled"):
    e = CalendarEntry(org_id=org.id, content_id=content.id, revision_id=rev.id, scheduled_at=at, status=status)
    db.add(e)
    db.flush()
    return e


def test_quiet_when_nothing_is_near(app):
    with app.state.session_factory() as db:
        org, media, content, rev = seed(db)
        entry(db, org, content, rev, NOW + timedelta(hours=5))
        assert healthcheck.quiet_reason(db, NOW, 120) is None


def test_not_quiet_for_a_broadcast_about_to_start(app):
    with app.state.session_factory() as db:
        org, media, content, rev = seed(db)
        entry(db, org, content, rev, NOW + timedelta(minutes=90))
        assert "scheduled for" in healthcheck.quiet_reason(db, NOW, 120)
        assert healthcheck.quiet_reason(db, NOW, 60) is None


def test_not_quiet_while_on_air_or_needing_a_person(app):
    for status in ("priming", "primed", "starting", "live", "finalizing", "recovery_required"):
        with app.state.session_factory() as db:
            org, media, content, rev = seed(db) if not db.query(Organization).count() else (
                db.query(Organization).one(), db.query(MediaItem).one(), db.query(ContentItem).one(), db.query(Revision).one())
            e = entry(db, org, content, rev, NOW - timedelta(minutes=5), status="publishing")
            bc = Broadcast(org_id=org.id, entry_id=e.id, revision_id=rev.id, media_id=media.id, publish_at=NOW - timedelta(minutes=5), status=status)
            db.add(bc)
            db.flush()
            assert status.replace("_", " ") in healthcheck.quiet_reason(db, NOW, 120)
            db.rollback()


def test_a_finished_broadcast_and_a_far_one_do_not_block(app):
    with app.state.session_factory() as db:
        org, media, content, rev = seed(db)
        e = entry(db, org, content, rev, NOW - timedelta(hours=3), status="published")
        db.add(Broadcast(org_id=org.id, entry_id=e.id, revision_id=rev.id, media_id=media.id, publish_at=NOW - timedelta(hours=3), status="completed"))
        e2 = entry(db, org, content, rev, NOW + timedelta(days=3))
        db.add(Broadcast(org_id=org.id, entry_id=e2.id, revision_id=rev.id, media_id=media.id, publish_at=NOW + timedelta(days=3), status="scheduled"))
        db.flush()
        assert healthcheck.quiet_reason(db, NOW, 120) is None


def test_backup_is_a_consistent_copy_and_keeps_only_the_newest(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path)
    engine = make_engine(settings)
    init_db(engine)
    with Session(engine) as db:
        db.add(Organization(slug="rore", name="RORE"))
        db.commit()
    engine.dispose()
    made = [create_backup(settings, keep=3) for _ in range(5)]
    left = list_backups(settings)
    assert left == sorted(made)[-3:]
    with zipfile.ZipFile(left[-1]) as z:
        z.extract("core.db", tmp_path / "x")
    assert sqlite3.connect(tmp_path / "x" / "core.db").execute("select slug from organizations").fetchall() == [("rore",)]


def test_a_backup_restores_into_an_empty_folder_and_still_opens_logins(tmp_path):
    from urpostcore.crypto import SecretBox
    from urpostcore.models import Channel

    src = tmp_path / "src"
    settings = Settings(_env_file=None, data_dir=src)
    engine = make_engine(settings)
    init_db(engine)
    box = SecretBox(settings.key_file)
    with Session(engine) as db:
        org = Organization(slug="rore", name="RORE")
        db.add(org)
        db.flush()
        db.add(MediaItem(org_id=org.id, title="Sunday", filename="sunday.mp4", size=7, sha256="ab" * 32))
        db.add(Channel(org_id=org.id, provider="youtube", name="Church", sealed=box.seal({"refresh_token": "r-123"})))
        db.commit()
    engine.dispose()
    made = create_backup(settings)
    with zipfile.ZipFile(made) as z:
        assert set(z.namelist()) == {"core.db", "secret.key", "manifest.json"}
        manifest = json.loads(z.read("manifest.json"))
    assert manifest["media"] == [{"id": 1, "org_id": 1, "filename": "sunday.mp4", "size": 7, "sha256": "ab" * 32}]

    new = tmp_path / "new"
    restore(made, new)
    again = Settings(_env_file=None, data_dir=new)
    with Session(make_engine(again)) as db:
        ch = db.query(Channel).one()
        assert SecretBox(again.key_file).open(ch.sealed) == {"refresh_token": "r-123"}
    with pytest.raises(SystemExit):
        restore(made, new)  # never over a folder that already has data


def test_the_schedule_makes_a_backup_only_when_the_newest_is_old(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path, backup_every_h=24)
    init_db(make_engine(settings))
    loop = Backups(settings)
    loop.check_once()
    assert len(list_backups(settings)) == 1
    loop.check_once()
    assert len(list_backups(settings)) == 1  # the first is fresh
    old = list_backups(settings)[0]
    os.utime(old, (time.time() - 25 * 3600,) * 2)
    loop.check_once()
    assert len(list_backups(settings)) == 2


def test_host_and_port_come_from_settings(monkeypatch):
    monkeypatch.setenv("URPOST_HOST", "0.0.0.0")
    monkeypatch.setenv("URPOST_PORT", "8200")
    s = Settings(_env_file=None)
    assert (s.host, s.port) == ("0.0.0.0", 8200)


def test_not_quiet_while_a_streambox_feed_comes_in(app):
    """Heavy add-on work and a deploy wait while the box's push is being recorded (Dec 7, 2026)."""
    from urpostcore.models import StreamboxFeed
    with app.state.session_factory() as db:
        org, media, content, rev = seed(db)
        f = StreamboxFeed(org_id=org.id, key_id=1, status="receiving")
        db.add(f)
        db.flush()
        assert "streambox feed" in healthcheck.quiet_reason(db, NOW, 120)
        f.status = "finishing"
        db.flush()
        assert "streambox feed" in healthcheck.quiet_reason(db, NOW, 120)
        f.status = "done"
        db.flush()
        assert healthcheck.quiet_reason(db, NOW, 120) is None


def test_the_smoke_check_passes_on_a_migrated_database_and_names_what_is_missing(app):
    engine = app.state.engine
    assert healthcheck.schema_problems(engine) == []
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE share_links")
    assert "table share_links is missing" in healthcheck.schema_problems(engine)


def test_health_names_the_build_and_the_stack(app):
    from fastapi.testclient import TestClient

    h = TestClient(app).get("/api/health").json()
    assert h == {"ok": True, "build": "dev", "environment": "production"}
