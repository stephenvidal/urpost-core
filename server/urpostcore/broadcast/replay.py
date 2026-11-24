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
    """Require the same org, approved revision, and final video across both receipts."""
    row = db.execute(
        select(BroadcastDestination, Broadcast, CalendarEntry, Revision, Approval, Delivery)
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
        )
    ).one_or_none()
    if row is None:
        return None
    dest, broadcast, entry, rev, approval, delivery = row
    if not dest.external_id or not _YOUTUBE_VIDEO_ID.fullmatch(dest.external_id):
        return None
    if dest.channel_id not in (entry.destinations or []) or rev.replay_thumbnail_id == rev.thumbnail_id:
        return None
    if not (broadcast.started_at and broadcast.ended_at and dest.started_at and dest.ended_at and approval.approved_at):
        return None
    if not (as_utc(approval.approved_at) <= as_utc(broadcast.started_at) <= as_utc(dest.ended_at) <= as_utc(broadcast.ended_at)
            and as_utc(broadcast.started_at) <= as_utc(dest.started_at) < as_utc(dest.ended_at)):
        return None
    if not all(isinstance(receipt, dict) for receipt in (broadcast.receipt, dest.detail, delivery.detail)):
        return None
    if (broadcast.receipt.get("reason") != "finished" or dest.detail.get("outcome") != "ended"
            or delivery.detail.get("outcome") != "ended" or delivery.detail.get("closed_by_hand") is not False):
        return None
    return ReplayCandidate(org_id, broadcast.id, dest.id, dest.channel_id, rev.id, rev.replay_thumbnail_id, dest.external_id)
