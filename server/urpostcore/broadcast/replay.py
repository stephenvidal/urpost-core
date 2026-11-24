"""Read-only eligibility for a future post-broadcast replay thumbnail worker.

A candidate is not authority to call YouTube: a worker must still prove provider
identity and replay readiness, then claim a durable operation. This module does
not start a worker, obtain credentials, mutate the database, or call a provider.
"""
from dataclasses import dataclass
import re

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from ..models import (
    Approval, Broadcast, BroadcastDestination, CalendarEntry, Channel, ContentItem,
    Delivery, MediaItem, Revision, as_utc,
)

APPLY_AFTER_END = "apply_after_end"
_YOUTUBE_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


@dataclass(frozen=True)
class ReplayCandidate:
    org_id: int
    broadcast_id: int
    destination_id: int
    channel_id: int
    revision_id: int
    media_id: int
    video_id: str


def eligible_replay(db: Session, org_id: int, destination_id: int) -> ReplayCandidate | None:
    """Read persisted receipt fields without loading credentials or flushing the session."""
    row = db.execute(
        select(
            BroadcastDestination.id.label("destination_id"), BroadcastDestination.channel_id,
            BroadcastDestination.external_id.label("video_id"), BroadcastDestination.started_at.label("dest_started"),
            BroadcastDestination.ended_at.label("dest_ended"), BroadcastDestination.detail.label("dest_detail"),
            Broadcast.id.label("broadcast_id"), Broadcast.started_at.label("broadcast_started"),
            Broadcast.ended_at.label("broadcast_ended"), Broadcast.receipt,
            CalendarEntry.destinations, Revision.id.label("revision_id"),
            Revision.replay_thumbnail_id, Revision.thumbnail_id, Approval.approved_at,
            Delivery.detail.label("delivery_detail"),
        )
        .select_from(BroadcastDestination)
        .join(Broadcast, Broadcast.id == BroadcastDestination.broadcast_id)
        .join(CalendarEntry, and_(CalendarEntry.id == Broadcast.entry_id, CalendarEntry.revision_id == Broadcast.revision_id))
        .join(Revision, and_(Revision.id == Broadcast.revision_id, Revision.content_id == CalendarEntry.content_id))
        .join(ContentItem, ContentItem.id == Revision.content_id)
        .join(Approval, Approval.revision_id == Revision.id)
        .join(Channel, Channel.id == BroadcastDestination.channel_id)
        .join(Delivery, and_(Delivery.entry_id == CalendarEntry.id, Delivery.channel_id == Channel.id, Delivery.revision_id == Revision.id))
        .join(MediaItem, MediaItem.id == Revision.replay_thumbnail_id)
        .where(
            BroadcastDestination.id == destination_id,
            *(model.org_id == org_id for model in (BroadcastDestination, Broadcast, CalendarEntry, Revision,
                                                    ContentItem, Approval, Channel, Delivery, MediaItem)),
            Channel.provider == "youtube", Channel.status == "connected",
            ContentItem.kind == "broadcast",
            Broadcast.status == "completed", CalendarEntry.status.in_(("published", "partial")),
            BroadcastDestination.status == "ended", Delivery.status == "sent",
            Revision.replay_thumbnail_intent == APPLY_AFTER_END,
            BroadcastDestination.external_id == Delivery.external_id,
            MediaItem.kind == "image", MediaItem.content_type.in_(("image/jpeg", "image/png")),
            MediaItem.offloaded_at.is_(None),
        ).execution_options(autoflush=False)
    ).one_or_none()
    if row is None or not row.video_id or not _YOUTUBE_VIDEO_ID.fullmatch(row.video_id):
        return None
    if not isinstance(row.destinations, list) or row.channel_id not in row.destinations:
        return None
    if row.replay_thumbnail_id == row.thumbnail_id:
        return None
    times = (row.approved_at, row.broadcast_started, row.dest_started, row.dest_ended, row.broadcast_ended)
    if any(t is None for t in times):
        return None
    approved, started, dest_started, dest_ended, ended = map(as_utc, times)
    if not approved <= started <= dest_started < dest_ended <= ended:
        return None
    if not all(isinstance(receipt, dict) for receipt in (row.receipt, row.dest_detail, row.delivery_detail)):
        return None
    if (row.receipt.get("reason") != "finished" or row.dest_detail.get("outcome") != "ended"
            or row.delivery_detail.get("outcome") != "ended" or row.delivery_detail.get("closed_by_hand") is not False):
        return None
    return ReplayCandidate(org_id, row.broadcast_id, row.destination_id, row.channel_id, row.revision_id,
                           row.replay_thumbnail_id, row.video_id)
