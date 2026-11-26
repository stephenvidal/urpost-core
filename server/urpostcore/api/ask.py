"""Ask urPost, part 1: one search box for everything in the workspace. No AI is called and nothing is changed.

Finds posts (title or any revision's words), library files and designs, schedules and channels, and says where
each one opens. Only what the signed-in person's organization owns is searched (through the scope), and archived or
removed things are left out.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..deps import Auth, current
from ..models import Channel, ContentItem, Design, MediaItem, Revision, Series

router = APIRouter(prefix="/api/ask", tags=["ask"])

PER_GROUP = 6


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"


def _snippet(text: str, q: str, width: int = 90) -> str:
    flat = " ".join(text.split())
    at = flat.lower().find(q.lower())
    if at < 0:
        return flat[:width]
    start = max(0, at - 25)
    return ("…" if start else "") + flat[start:start + width] + ("…" if start + width < len(flat) else "")


@router.get("/search")
def search(q: str = Query("", max_length=100), auth: Auth = Depends(current)):
    q = " ".join(q.split())
    if len(q) < 2:
        return {"q": q, "groups": []}
    pat = _like(q)
    s = auth.scope
    groups: list[dict] = []

    by_title = s.all(ContentItem, ContentItem.archived_at.is_(None), ContentItem.title.ilike(pat, escape="\\"),
                     order_by=ContentItem.id.desc())
    revs = s.all(Revision, Revision.body.ilike(pat, escape="\\"), order_by=Revision.id.desc())
    seen: dict[int, str] = {c.id: "" for c in by_title}
    kinds = {c.id: c for c in by_title}
    for r in revs:
        if r.content_id in seen and seen[r.content_id]:
            continue
        c = kinds.get(r.content_id) or s.get(ContentItem, r.content_id)
        if not c or c.archived_at is not None:
            continue
        kinds[c.id] = c
        seen[c.id] = _snippet(r.body, q)
    posts = [{"id": cid, "title": kinds[cid].title or f"Post {cid}", "detail": seen[cid] or kinds[cid].kind.capitalize(),
              "go": {"tab": "content", "open": {"content": cid}}} for cid in list(seen)[:PER_GROUP]]
    if posts:
        groups.append({"name": "Posts", "items": posts})

    files = [m for m in s.all(MediaItem, MediaItem.parent_id.is_(None),
                              MediaItem.title.ilike(pat, escape="\\") | MediaItem.filename.ilike(pat, escape="\\")
                              | MediaItem.alt.ilike(pat, escape="\\"), order_by=MediaItem.id.desc())][:PER_GROUP]
    if files:
        groups.append({"name": "Files", "items": [{"id": m.id, "title": m.title, "detail": m.kind.capitalize() + (" · Generated" if m.generated else ""),
                                                   "go": {"tab": "library", "open": None}} for m in files]})

    designs = s.all(Design, Design.name.ilike(pat, escape="\\"), order_by=Design.id.desc())[:PER_GROUP]
    if designs:
        groups.append({"name": "Designs", "items": [{"id": d.id, "title": d.name, "detail": f"{d.width} × {d.height}",
                                                      "go": {"tab": "library", "open": None}} for d in designs]})

    sched = s.all(Series, Series.removed_at.is_(None), Series.name.ilike(pat, escape="\\"), order_by=Series.id.desc())[:PER_GROUP]
    if sched:
        groups.append({"name": "Schedules", "items": [{"id": x.id, "title": x.name, "detail": "Schedule",
                                                        "go": {"tab": "services", "open": {"view": "schedules"}}} for x in sched]})

    chans = s.all(Channel, Channel.status != "removed", Channel.name.ilike(pat, escape="\\") | Channel.external_name.ilike(pat, escape="\\"),
                  order_by=Channel.id.desc())[:PER_GROUP]
    if chans:
        groups.append({"name": "Channels", "items": [{"id": c.id, "title": c.name, "detail": c.external_name or c.kind,
                                                       "go": {"tab": "channels", "open": None}} for c in chans]})
    return {"q": q, "groups": groups}
