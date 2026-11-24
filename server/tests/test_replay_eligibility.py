"""Read-only Phase 2 selection on real Core rows; no provider credentials or calls."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from urpostcore.broadcast.replay import ReplayCandidate, eligible_replay
from urpostcore.models import (
    Approval, Broadcast, BroadcastDestination, CalendarEntry, Channel, ContentItem, Delivery,
    MediaItem, Organization, Revision, User,
)


@pytest.fixture
def replay(live_app):
    t = datetime(2026, 11, 24, 17, tzinfo=timezone.utc)
    with live_app.state.session_factory() as db:
        org = Organization(slug="fixture", name="Fixture")
        user = User(email="fixture@example.invalid", password_hash="not-a-real-credential")
        db.add_all([org, user]); db.flush()
        other = Organization(slug="other", name="Other")
        db.add(other); db.flush()
        own = {"org_id": org.id}
        record = MediaItem(**own, kind="recording", title="Recording", filename="test.mp4", content_type="video/mp4", size=1, sha256="synthetic")
        art = MediaItem(**own, kind="image", title="Replay", filename="replay.jpg", content_type="image/jpeg", size=1, sha256="synthetic")
        channel = Channel(**own, provider="youtube", name="Synthetic YouTube", status="connected")
        db.add_all([record, art, channel]); db.flush()
        content = ContentItem(**own, title="Study", kind="broadcast", media_id=record.id)
        db.add(content); db.flush()
        rev = Revision(**own, content_id=content.id, rev=1, replay_thumbnail_id=art.id, replay_thumbnail_intent="apply_after_end")
        db.add(rev); db.flush()
        approval = Approval(**own, revision_id=rev.id, approved_by=user.id, approved_at=t - timedelta(minutes=1))
        entry = CalendarEntry(**own, content_id=content.id, revision_id=rev.id, scheduled_at=t, destinations=[channel.id], status="published")
        db.add_all([entry, approval]); db.flush()
        bc = Broadcast(**own, entry_id=entry.id, revision_id=rev.id, media_id=record.id, publish_at=t,
                       status="completed", started_at=t, ended_at=t + timedelta(minutes=5), receipt={"reason": "finished"})
        db.add(bc); db.flush()
        external = "VideoAbc123"
        dest = BroadcastDestination(**own, broadcast_id=bc.id, channel_id=channel.id, external_id=external,
                                    status="ended", started_at=t, ended_at=t + timedelta(minutes=5), detail={"outcome": "ended"})
        delivery = Delivery(**own, entry_id=entry.id, channel_id=channel.id, revision_id=rev.id,
                            status="sent", external_id=external, detail={"outcome": "ended", "closed_by_hand": False})
        db.add_all([dest, delivery]); db.flush()
        ids = {type(m): m.id for m in (org, channel, art, content, rev, approval, entry, bc, dest, delivery)}
        candidate = ReplayCandidate(org.id, bc.id, dest.id, channel.id, rev.id, art.id, external)
        other_id = other.id
        db.commit()
        yield db, ids, candidate, other_id, t


def test_uses_exact_approved_snapshot_not_newer_draft(replay):
    db, ids, expected, _, _ = replay
    db.add(Revision(org_id=expected.org_id, content_id=ids[ContentItem], rev=2, replay_thumbnail_intent="draft_only"))
    db.commit()
    assert eligible_replay(db, expected.org_id, expected.destination_id) == expected
    assert eligible_replay(db, expected.org_id, expected.destination_id) == expected
    assert not db.new and not db.dirty and not db.deleted
    assert db.scalar(select(Delivery.external_id)) == expected.video_id


def test_selector_reads_only_persisted_values_and_does_not_flush(replay):
    db, ids, expected, _, _ = replay
    revision = db.get(Revision, ids[Revision])
    revision.replay_thumbnail_intent = 'draft_only'
    assert eligible_replay(db, expected.org_id, expected.destination_id) == expected
    assert revision in db.dirty
    db.rollback()


@pytest.mark.parametrize(('model', 'attr', 'bad'), [
    (Revision, 'replay_thumbnail_intent', 'draft_only'),
    (Revision, 'replay_thumbnail_intent', None),
    (Revision, 'replay_thumbnail_id', None),
    (Broadcast, 'status', 'live'),
    (Broadcast, 'status', 'recovery_required'),
    (Broadcast, 'receipt', {'reason': 'stopped by a person'}),
    (Broadcast, 'receipt', {'reason': 'timed out after 1800s'}),
    (Broadcast, 'started_at', None),
    (Broadcast, 'ended_at', None),
    (BroadcastDestination, 'started_at', None),
    (BroadcastDestination, 'ended_at', None),
    (BroadcastDestination, 'detail', {'outcome': 'interrupted'}),
    (BroadcastDestination, 'status', 'failed'),
    (BroadcastDestination, 'external_id', 'not-the-same'),
    (Delivery, 'detail', {'outcome': 'ended', 'closed_by_hand': True}),
    (Delivery, 'detail', {'outcome': 'ended'}),
    (Delivery, 'status', 'failed'),
    (Delivery, 'external_id', None),
    (CalendarEntry, 'status', 'cancelled'),
    (CalendarEntry, 'destinations', 1),
    (Channel, 'provider', 'facebook'),
    (Channel, 'status', 'unchecked'),
    (MediaItem, 'content_type', 'video/mp4'),
    (ContentItem, 'kind', 'post'),
])
def test_uncertain_or_non_youtube_outcome_is_ineligible(replay, model, attr, bad):
    db, ids, expected, _, _ = replay
    setattr(db.get(model, ids[model]), attr, bad)
    db.commit()
    assert eligible_replay(db, expected.org_id, expected.destination_id) is None


def test_late_approval_and_wrong_workspace_are_ineligible(replay):
    db, ids, expected, other, t = replay
    assert eligible_replay(db, other, expected.destination_id) is None
    db.get(MediaItem, expected.media_id).org_id = other
    db.commit()
    assert eligible_replay(db, expected.org_id, expected.destination_id) is None
    db.get(MediaItem, expected.media_id).org_id = expected.org_id
    db.get(Approval, ids[Approval]).approved_at = t + timedelta(seconds=1)
    db.commit()
    assert eligible_replay(db, expected.org_id, expected.destination_id) is None


def test_partial_calendar_can_keep_successful_youtube_destination(replay):
    db, ids, expected, _, _ = replay
    db.get(CalendarEntry, ids[CalendarEntry]).status = 'partial'
    db.commit()
    assert eligible_replay(db, expected.org_id, expected.destination_id) == expected


def test_real_completed_receipt_makes_approved_cover_eligible(live, short_video):
    """Use the actual FFmpeg worker and receipt writer with a local-only provider."""
    from conftest import add_recording, broadcast_done
    from urpostcore.broadcast.providers import TestProvider

    class LocalYouTube(TestProvider):
        key = "youtube"

        def prime(self, ch, secrets, ctx):
            return {"external_id": "VideoAbc123", "watch_url": None, "secret": {}}

    clock = live.app.state.broadcaster
    clock.providers["youtube"] = LocalYouTube()
    recording = add_recording(live, short_video)
    factory = live.app.state.session_factory
    with factory() as db:
        org_id = db.scalar(select(Organization.id))
        ch = Channel(org_id=org_id, provider="youtube", name="Synthetic YouTube", status="connected")
        art = MediaItem(org_id=org_id, kind="image", title="Replay", filename="replay.jpg", content_type="image/jpeg",
                        size=1, sha256="synthetic")
        db.add_all([ch, art]); db.flush()
        channel_id, art_id = ch.id, art.id
        db.commit()
    item = live.post("/api/content", json={"kind": "broadcast", "title": "Synthetic study", "body": "Fixture", "media_id": recording})
    assert item.status_code == 201, item.text
    content_id = item.json()["id"]
    # The explicit opt-in API is not wired yet; seed the intent only on this fixture before approval.
    with factory() as db:
        rev = db.scalar(select(Revision).where(Revision.content_id == content_id))
        rev.replay_thumbnail_id, rev.replay_thumbnail_intent = art_id, 'apply_after_end'
        db.commit()
    assert live.post(f"/api/content/{content_id}/revisions/1/approve").status_code == 200
    at = datetime.now(timezone.utc) + timedelta(hours=2)
    response = live.post("/api/calendar", json={"content_id": content_id, "rev": 1, "scheduled_at": at.isoformat(),
                                               "destinations": [channel_id], "privacy": "unlisted"})
    assert response.status_code == 201, response.text
    entry_id = response.json()["id"]
    bid = live.get(f"/api/broadcasts/{entry_id}").json()["id"]
    assert clock.prime(bid)
    clock.wait(bid)
    with factory() as db:
        dest = db.scalar(select(BroadcastDestination).where(BroadcastDestination.broadcast_id == bid))
        assert dest.status == "primed"
        assert eligible_replay(db, org_id, dest.id) is None
    assert clock.start(bid)
    done = broadcast_done(live, entry_id)
    assert done["status"] == "completed" and done["reason"] == "finished"
    with factory() as db:
        dest = db.scalar(select(BroadcastDestination).where(BroadcastDestination.broadcast_id == bid))
        candidate = eligible_replay(db, org_id, dest.id)
        assert candidate and candidate.media_id == art_id and candidate.video_id == 'VideoAbc123'
