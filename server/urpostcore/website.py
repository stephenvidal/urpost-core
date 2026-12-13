"""Only trusted article origins may enter WordPress. Persist intent before the first create."""
from __future__ import annotations

import hashlib

from . import creative, service_source
from .models import Approval, ContentItem, MediaItem, Revision, StudioOrigin, WorkspaceNote, as_utc, now
from .platforms import ProviderError
from .platforms.wordpress import render


def article(scope, c):
    if not c or c.kind != "post" or c.archived_at:
        return None
    origin = scope.one(StudioOrigin, StudioOrigin.content_id == c.id)
    if origin:
        return origin.proof.get("recording_id") if origin.kind == "article" else None
    # A human can edit an add-on's article without losing its original recording. A self-reported
    # "ai" field in a user-created post does not turn that post into an article.
    first = scope.one(Revision, Revision.content_id == c.id, Revision.rev == 1)
    ai = (first.data or {}).get("ai") if first and first.author_kind == "addon" else None
    if isinstance(ai, dict) and ai.get("part") == "article" and type(ai.get("recording_id")) is int:
        return ai["recording_id"]
    return None


def check(scope, settings, c, r, opts):
    rid = article(scope, c)
    if not rid or r.content_id != c.id or not scope.one(Approval, Approval.revision_id == r.id):
        raise ProviderError("WordPress accepts approved articles from a service only.", False)
    m = scope.get(MediaItem, rid)
    if not m or m.removed_at or creative.blocked(scope, settings, c.id, r) or service_source.raw_blocked(scope, m, settings):
        raise ProviderError("Review the recording again. The article source is protected or has changed.", False)
    image = r.media_id or c.media_id
    if image and (not (file := scope.get(MediaItem, image)) or file.kind != "image"):
        raise ProviderError("A website article can only carry an approved picture.", False)
    if opts.get("featured") and not (r.thumbnail_id or image):
        raise ProviderError("Choose a version with an approved image.", False)
    if not r.body.strip():
        raise ProviderError("The article has no text.", False)
    render(r.body)


def prepare(scope, settings, entry, ch, item):
    opts = dict(entry.website or {})
    c, r = scope.get(ContentItem, entry.content_id), scope.get(Revision, entry.revision_id)
    check(scope, settings, c, r, opts)
    if opts.get("publish") and (not opts.get("approved_by") or r.id != opts.get("revision")
                                or ch.id not in opts.get("channels", [])):
        raise ProviderError("Confirm this public website release again.", False)
    site = ch.external_id.split("#")[0]
    key = f"{scope.org_id}|{site}|{c.id}|{as_utc(c.created_at).isoformat()}|{r.id}"
    slug = f"urpost-{c.id}-{r.rev}-" + hashlib.sha256(key.encode()).hexdigest()[:24]

    def find():
        return scope.one(WorkspaceNote, WorkspaceNote.topic == "wordpress", WorkspaceNote.subject == slug,
                         WorkspaceNote.user_id == 0)

    note = find()
    ai = (r.data or {}).get("ai")
    data = ai.get("article") if isinstance(ai, dict) else None
    opts.update(slug=slug, excerpt=str(data.get("excerpt") or "")[:1200] if isinstance(data, dict) else "")
    opts.update(note.value if note else {})

    def save(**changes):
        scope.lock_content(c.id)
        current = find()
        if current:
            scope.db.refresh(current)
        previous = current.value if current else {}
        if changes.get("started") and previous.get("started") and not opts.get("started"):
            scope.db.rollback()
            raise ProviderError("Another delivery already started this website article. Retry to get its receipt.", False)
        updated = {**previous, **changes}
        if not current:
            scope.add(WorkspaceNote(topic="wordpress", subject=slug, user_id=0, value=updated, updated_by=entry.created_by or 0))
        else:
            current.value, current.updated_at = updated, now()
            current.version += 1
        scope.db.commit()
        opts.update(changes)

    opts["save"] = save
    item.website = opts
    item.text = r.body
    scope.db.commit()  # never hold a database write lock across HTTP
