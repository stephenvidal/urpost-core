"""What the deploy timer and the container rely on: when it is quiet, and the backup."""

import sqlite3
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from urpostcore import healthcheck
from urpostcore.backup import create_backup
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
    left = sorted((tmp_path / "backups").glob("core-*.db"))
    assert left == sorted(made)[-3:]
    assert sqlite3.connect(left[-1]).execute("select slug from organizations").fetchall() == [("rore",)]


def test_host_and_port_come_from_settings(monkeypatch):
    monkeypatch.setenv("URPOST_HOST", "0.0.0.0")
    monkeypatch.setenv("URPOST_PORT", "8200")
    s = Settings(_env_file=None)
    assert (s.host, s.port) == ("0.0.0.0", 8200)
