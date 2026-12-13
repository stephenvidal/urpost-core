"""Fictional services shared by the offline walkthrough and the two comparison tests."""
from datetime import timedelta

from urpostcore.models import Approval, Broadcast, BroadcastDestination, CalendarEntry, ContentItem, Delivery, ReachStat, Revision, as_utc, now
from urpostcore.series import org_tz


def add_history(scope, schedule, channel, media):
    tz = org_tz(scope.db, scope.org_id)
    end = (now().astimezone(tz) - timedelta(days=8)).replace(hour=10, minute=30, second=0, microsecond=0)
    end -= timedelta(days=(end.weekday() - 6) % 7)
    readings = []
    names = ["An open door", "A place of rest", "Practicing kindness", "A shared meal", "Being present", "A wider table"]
    for i, views in enumerate([92, 108, 101, 121, 116, 139]):
        at = as_utc(end-timedelta(weeks=5-i))
        finished = at+timedelta(minutes=38)
        checked = finished+timedelta(days=7, minutes=2)
        c = scope.add(ContentItem(kind="broadcast", title=names[i], series_id=schedule.id,
                                  media_id=media, created_at=at-timedelta(days=3)))
        r = scope.add(Revision(content_id=c.id, rev=1, title=c.title, body="A sample Sunday reflection.", created_at=c.created_at))
        scope.add(Approval(revision_id=r.id, approved_by=1, approved_at=c.created_at))
        e = scope.add(CalendarEntry(content_id=c.id, revision_id=r.id, status="published", scheduled_at=at, privacy="public",
                                    destinations=[channel.id], created_at=c.created_at))
        scope.add(Delivery(entry_id=e.id, channel_id=channel.id, revision_id=r.id, status="sent", attempts=1, sent_at=at))
        b = scope.add(Broadcast(entry_id=e.id, revision_id=r.id, media_id=media, status="completed", privacy="public",
                                publish_at=at, started_at=at, ended_at=finished, duration_s=2280))
        scope.add(BroadcastDestination(broadcast_id=b.id, channel_id=channel.id, started_at=at, ended_at=finished,
                                       external_id="sample-" + str(i), status="ended"))
        readings.append(scope.add(ReachStat(channel_id=channel.id, broadcast_id=b.id, provider=channel.provider, reads=4,
                                           views=views, checked_at=checked, views_at=checked, peak_live=views//3)))
    return readings
