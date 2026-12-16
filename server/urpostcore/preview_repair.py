"""One-time December 2026 preview repair. Remove after deployment."""
import hashlib
from datetime import date, datetime, timezone

from . import addons, share
from .models import ContentItem, Event, MediaItem, Organization, Revision, ShareLink
from .scope import Scope

PAIR = "48f1f9fa7c1a5eb7c41b11b1830917f19c6a789578fd90106a6e41fe71be09bf"
RESULT = "preview.repair_dec16"


def run(db, settings, box):
    if settings.environment != "production" or share.now().date() != date(2026, 12, 16):
        return
    for org in db.query(Organization):
        scope = Scope(db, org.id)
        c = scope.get(ContentItem, 60)
        if not c or c.media_id != 118 or c.archived_at or c.kind != "broadcast":
            continue
        source, render = (scope.get(MediaItem, mid) for mid in (118, 133))
        if not source or not render or render.parent_id != source.id:
            continue
        if hashlib.sha256(f"{source.sha256}:{render.sha256}".encode()).hexdigest() != PAIR:
            continue
        scope.lock_content(c.id)
        if scope.one(Event, Event.kind == RESULT):
            return
        rev = scope.one(Revision, Revision.content_id == c.id, order_by=Revision.rev.desc())
        if not rev or rev.rev != 6 or rev.media_id != render.id or not share._approved(scope, rev):
            status = "revision_changed"
        else:
            status = repair(scope, settings, box, rev)
        addons.emit(scope, RESULT, content_id=c.id, status=status)
        db.commit()
        return


def repair(scope, settings, box, rev):
    links = [x for x in scope.all(ShareLink, ShareLink.content_id == rev.content_id, ShareLink.kind == "service")
             if share.state(x) == "active"]
    if len(links) != 1:
        return "ambiguous" if links else "no_active_link"
    link = links[0]
    old = link.preview or {}
    if old.get("mode") or not old.get("rev") or old["rev"] >= rev.rev or share.as_utc(link.created_at) >= datetime(2026, 12, 16, 14, 16, tzinfo=timezone.utc):
        return "already_changed"
    token = share.token_of(box, link)
    if not token or share.find(scope.db, token) != link:
        return "unavailable"
    share.follow(scope, link, "latest_approved", rev, [])
    if old.get("extras"):
        # Preserve the originally included materials only. view() limits access to visible blocks.
        pin = link.preview
        link.preview = pin | {k: old[k] for k in ("extras", "posts", "clips", "transcript")} | {
            k: old[k] | pin[k] for k in ("files", "captions")}
    scope.db.flush()
    page = share.view(scope.db, settings, share.find(scope.db, token), text=False)
    if not page or rev.media_id not in page["allowed"] or page["sections"][0]["blocks"][0]["type"] != "video":
        link.preview = old
        return "unavailable"
    scope.audit("share.retarget", f"share:{link.id}", mode="latest_approved", rev=rev.rev, previous=old["rev"])
    return "updated"
