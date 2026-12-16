"""Share links: a private address that lets someone without an account look at or listen to something (Stephen, Dec 2
2026: the minister previews each service before it goes out the next week).

Three kinds: one library file (`media`), one post (`post`), or a whole service (`service`: its video, thumbnail, title and
description and optionally its posts, clips and transcript). A link pins the reviewed revisions and files.
Recheck access on every request. Only approved revisions can advance a following link.

The link's secret is 32 random bytes. Only its hash finds the row; a sealed copy lets the team copy the link again. A
link stops working when it expires (14 days unless chosen otherwise) or a person turns it off. Opening the page is
counted by the page itself (link previews in chat apps don't run it), and never when someone signed in to this
organization opens it.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from . import postplan, security, service_source
from .models import CalendarEntry, Approval, ContentItem, MediaItem, Organization, Revision, ShareLink, as_utc, title_of
from .scope import Scope
from .storage import media_path

KINDS = ("media", "post", "service")
DAYS = (3, 7, 14, 30)
DEFAULT_DAYS = 14
TRANSCRIPT_CHARS = 200_000  # a 3-hour service is well under this; anything longer is cut with a note


def now() -> datetime:
    return datetime.now(timezone.utc)


# ---- making and finding links ---------------------------------------------------------------------------------

def make(scope: Scope, box, *, kind: str, media_id: int | None, content_id: int | None, days: int, label: str,  # noqa: ANN001
         allow_download: bool, by: int | None) -> tuple[ShareLink, str]:
    token = security.new_token()
    link = scope.add(ShareLink(kind=kind, media_id=media_id, content_id=content_id, label=label, allow_download=allow_download,
                               token_hash=security.token_hash(token), token_sealed=box.seal({"t": token}), created_by=by,
                               expires_at=now() + timedelta(days=days)))
    return link, token


def token_of(box, link: ShareLink) -> str | None:  # noqa: ANN001
    return (box.open(link.token_sealed) or {}).get("t")


def find(db: Session, token: str) -> ShareLink | None:
    """The link this secret names, whatever its state (the page words an expired one kindly)."""
    if not token or len(token) > 100:
        return None
    return db.query(ShareLink).filter_by(token_hash=security.token_hash(token)).first()  # the hash is the only key


def state(link: ShareLink, at: datetime | None = None) -> str:
    if link.revoked_at is not None:
        return "off"
    return "expired" if as_utc(link.expires_at) <= (at or now()) else "active"


def address(base: str, token: str) -> str:
    return f"{base.rstrip('/')}/s/{token}"


# ---- what a link shows ------------------------------------------------------------------------------------------

def _usable(scope: Scope, media_id: int | None) -> MediaItem | None:
    m = scope.get(MediaItem, media_id) if media_id else None
    return m if m is not None and m.removed_at is None else None


def kind_of(m: MediaItem) -> str:
    ct = (m.content_type or "").lower()
    if m.filename == "transcript.json":
        return "transcript"
    if ct.startswith("video/") or m.kind in ("recording", "clip") and not ct.startswith("audio/"):
        return "video"
    if ct.startswith("audio/"):
        return "audio"
    if ct.startswith("image/"):
        return "image"
    return "file"


def _clock(s: float) -> str:
    s = int(max(0, s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def transcript_lines(media_dir, m: MediaItem) -> tuple[list[dict], bool]:  # noqa: ANN001
    """Readable paragraphs from transcript.json: a new paragraph at a pause of 2 s or every ~60 s, each with its start."""
    try:
        doc = json.loads(media_path(media_dir, m).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], False
    out: list[dict] = []
    total, cut = 0, False
    last_end = None
    for seg in doc.get("segments") or []:
        text = str(seg.get("text") or "").strip()
        if not text:
            continue
        start, end = float(seg.get("start") or 0), float(seg.get("end") or 0)
        if not out or (last_end is not None and start - last_end >= 2) or start - out[-1]["start"] >= 60:
            out.append({"start": start, "at": _clock(start), "text": text})
        else:
            out[-1]["text"] += " " + text
        last_end = end
        total += len(text)
        if total > TRANSCRIPT_CHARS:
            cut = True
            break
    return out, cut


def _block(scope: Scope, media_dir, m: MediaItem | None, label: str = "", poster: MediaItem | None = None,  # noqa: ANN001
           text: bool = True, captions: dict | None = None) -> dict | None:
    if m is None:
        return None
    k = kind_of(m)
    path = media_path(media_dir, m)
    b = {"type": k, "label": label, "title": m.title, "media_id": m.id, "filename": m.filename, "size": m.size,
         "content_type": m.content_type, "alt": m.alt or m.title}
    if m.offloaded_at is not None and not path.exists():
        return b | {"type": "away", "why": "This file is stored away right now, so it can't be played here."}
    if not path.exists():
        return b | {"type": "away", "why": "This file isn't available any more."}
    if k == "video":
        cap = _usable(scope, (captions or {}).get(str(m.id)))
        b["captions_id"] = cap.id if cap else None
        b["poster_id"] = poster.id if poster is not None and kind_of(poster) == "image" else None
    if k == "transcript" and text:
        b["lines"], b["cut"] = transcript_lines(media_dir, m)
    return b


def _approved(scope: Scope, rev: Revision | None) -> bool:
    return rev is not None and scope.one(Approval, Approval.revision_id == rev.id) is not None


def _latest(scope: Scope, c: ContentItem) -> Revision | None:
    revs = scope.all(Revision, Revision.content_id == c.id, order_by=Revision.rev)
    return revs[-1] if revs else None


def _post(scope: Scope, media_dir, c: ContentItem, rev: Revision, captions: dict) -> dict:  # noqa: ANN001
    data = (rev.data if rev else None) or {}
    ai = data["ai"] if isinstance(data.get("ai"), dict) else {}
    media = _usable(scope, (rev.media_id if rev else None) or c.media_id)
    thumb = _usable(scope, rev.thumbnail_id if rev else None)
    kind = {"video": "Video post", "clip": "Clip", "notes": "Study notes", "post": "Post"}.get(str(ai.get("part") or ""), "Post")
    if media is not None and media.kind == "clip":
        kind = "Clip"
    blocks = [b for b in (_block(scope, media_dir, media, poster=thumb, captions=captions) if media is not None else None,
                          _block(scope, media_dir, thumb, "Thumbnail") if thumb is not None and (media is None or kind_of(media) != "video") else None) if b]
    return {"id": c.id, "kind": kind, "title": title_of(c, rev), "body": rev.body if rev else "", "approved": _approved(scope, rev),
            "rev": rev.rev if rev else 0, "blocks": blocks, "quote": str(ai.get("quote") or "")}


def _posts_from(scope: Scope, recording_id: int) -> list[ContentItem]:
    """Posts written from this recording (the AI drafts add-on and clips name it in `data.ai.recording_id`)."""
    posts = scope.all(ContentItem, ContentItem.kind == "post", ContentItem.archived_at.is_(None), order_by=ContentItem.id)
    if not posts:
        return []
    ids = {p.id for p in posts}
    found: set[int] = set()
    for r in scope.all(Revision, Revision.content_id.in_(ids)):
        ai = (r.data or {}).get("ai") or {}
        if isinstance(ai, dict) and str(ai.get("recording_id")) == str(recording_id):
            found.add(r.content_id)
    return [p for p in posts if p.id in found]


def _when(scope: Scope, c: ContentItem, rev: Revision, tz: ZoneInfo) -> str:
    from .api.content import airs  # the same answer the service sheet shows

    a = airs(SimpleNamespace(scope=scope), c) or {}
    if (a.get("rev") != rev.rev if a.get("rev") else rev.id != _latest(scope, c).id):
        return ""
    if not a.get("at") or a.get("state") not in ("scheduled", "waiting") or a.get("paused"):
        return ""
    at = datetime.fromisoformat(a["at"]).astimezone(tz)
    words = at.strftime("%A, %B ") + str(at.day) + at.strftime(", %I:%M %p").replace(" 0", " ")
    return ("Airs " if a.get("state") != "waiting" else "Set for ") + words


def capture(scope: Scope, link: ShareLink, rev: Revision | None, extras: bool = False) -> dict:
    """Only identifiers, revision numbers and checksums. Do not copy bodies, tokens or filesystem paths."""
    files, caps, clips, posts = {}, {}, [], []

    def remember(m: MediaItem | None):
        if m and as_utc(m.created_at) <= as_utc(link.created_at):
            files[str(m.id)] = m.sha256
            return m.id
        return None

    def child(mid: int, filename: str) -> int | None:
        matches = scope.all(MediaItem, MediaItem.parent_id == mid, MediaItem.filename == filename,
                            MediaItem.removed_at.is_(None), MediaItem.created_at <= link.created_at, order_by=MediaItem.id)
        return remember(matches[-1]) if matches else None

    def main_file(mid: int | None):
        m = _usable(scope, mid)
        if remember(m) and kind_of(m) == "video":
            caps[str(mid)] = child(mid, "captions.vtt")
        return m

    c = scope.get(ContentItem, link.content_id) if link.content_id else None
    if rev:
        remember(_usable(scope, rev.thumbnail_id))
    m = main_file((rev.media_id or c.media_id) if rev and c else link.media_id)
    source_id = postplan.source_media(scope, m.id) if m else None
    transcript = None
    if extras and source_id:
        transcript = child(source_id, "transcript.json")
        if link.kind == "service":
            for item in _posts_from(scope, source_id):
                r = _as_of(scope, item, link)
                if not r:
                    continue
                ai = (r.data or {}).get("ai")
                if not isinstance(ai, dict) or str(ai.get("recording_id")) != str(source_id):
                    continue
                posts.append(r.id)
                main_file(r.media_id or item.media_id)
                remember(_usable(scope, r.thumbnail_id))
            for clip in scope.all(MediaItem, MediaItem.parent_id == source_id, MediaItem.kind == "clip",
                                  MediaItem.removed_at.is_(None), MediaItem.created_at <= link.created_at, order_by=MediaItem.id):
                main_file(clip.id)
                clips.append(clip.id)
    return {"revision_id": rev.id if rev else None, "rev": rev.rev if rev else None,
            "draft": bool(rev and not _approved(scope, rev)), "extras": extras, "files": files,
            "captions": caps, "transcript": transcript, "posts": posts, "clips": clips}


def _as_of(scope: Scope, c: ContentItem, link: ShareLink) -> Revision | None:
    return scope.db.scalars(scope.select(Revision).where(Revision.content_id == c.id, Revision.created_at <= link.created_at)
                            .order_by(Revision.rev.desc()).limit(1)).first()


def backfill(db: Session) -> None:
    """Older links can at most see what existed when they were issued, never a later revision or upload."""
    from sqlalchemy import select
    for link in db.scalars(select(ShareLink).where(ShareLink.preview.is_(None), ShareLink.revoked_at.is_(None))):
        scope = Scope(db, link.org_id)
        c = scope.get(ContentItem, link.content_id) if link.content_id else None
        link.preview = capture(scope, link, _as_of(scope, c, link) if c else None, extras=True)
    db.commit()


def scheduled(scope: Scope, cid: int):
    return scope.one(CalendarEntry, CalendarEntry.content_id == cid, CalendarEntry.status == "scheduled",
                     order_by=CalendarEntry.scheduled_at)


def snapshot(scope: Scope, link: ShareLink, rev: Revision) -> dict:
    target = SimpleNamespace(kind=link.kind, content_id=link.content_id, media_id=None, created_at=now())
    return capture(scope, target, rev)


def follow(scope: Scope, link: ShareLink, mode: str, rev: Revision, approved: list[Revision]) -> None:
    """Keep file checksums fixed even if the calendar switches back to an earlier approval."""
    pin = snapshot(scope, link, rev)
    if mode == "scheduled":
        pin["versions"] = {str(r.id): snapshot(scope, link, r) for r in approved if r.id != rev.id}
    link.preview = pin | {"mode": mode}


def on_approval(scope: Scope, rev: Revision) -> None:
    for link in scope.all(ShareLink, ShareLink.content_id == rev.content_id, ShareLink.revoked_at.is_(None)):
        pin = link.preview or {}
        if pin.get("mode") == "latest_approved" and rev.rev > pin["rev"]:
            follow(scope, link, "latest_approved", rev, [])
        elif pin.get("mode") == "scheduled":
            link.preview = pin | {"versions": pin["versions"] | {str(rev.id): snapshot(scope, link, rev)}}


def resolve(scope: Scope, link: ShareLink) -> dict:
    pin = link.preview or {}
    if pin.get("mode") != "scheduled":
        return pin
    entry = scheduled(scope, link.content_id)
    if not entry:
        return {}
    return pin if entry.revision_id == pin["revision_id"] else pin["versions"].get(str(entry.revision_id), {})


def available(scope: Scope, settings, link: ShareLink) -> bool:  # noqa: ANN001
    return valid(scope, settings, link, resolve(scope, link))


def valid(scope: Scope, settings, link: ShareLink, pin: dict) -> bool:  # noqa: ANN001
    """A changed file or restriction suspends the whole preview, including captions, clips and old range URLs."""
    if not pin:
        return False
    rev = scope.get(Revision, pin["revision_id"]) if pin["revision_id"] else None
    if link.content_id:
        c = scope.get(ContentItem, link.content_id)
        if not c or c.archived_at or not rev or rev.content_id != c.id:
            return False
    expected = pin["files"]
    ids = [int(x) for x in expected]
    media = scope.all(MediaItem, MediaItem.id.in_(ids)) if ids else []
    if len(media) != len(ids):
        return False
    seen = set()
    for m in media:
        if m.removed_at or m.sha256 != expected[str(m.id)]:
            return False
        source = service_source.root_recording(scope, m)
        if source and source not in seen:
            if service_source.for_recording(scope, source, settings, include=rev).restricted:
                return False
            seen.add(source)
    return True


def view(db: Session, settings, link: ShareLink, text: bool = True) -> dict | None:  # noqa: ANN001
    """Rebuild a fixed preview from scoped rows. Only those exact files can be served."""
    scope = Scope(db, link.org_id)
    pin = resolve(scope, link)
    if not valid(scope, settings, link, pin):
        return None
    org = db.get(Organization, link.org_id)
    media_dir = settings.media_dir
    out: dict = {"org": org.name if org else "", "kind": link.kind, "download": bool(link.allow_download), "sections": []}

    def block(mid, label="", poster=None):
        return _block(scope, media_dir, _usable(scope, mid), label, poster=poster, text=text, captions=pin["captions"])

    if link.kind == "media":
        m = _usable(scope, link.media_id)
        b = block(link.media_id)
        if b is None:
            return None
        out |= {"eyebrow": "Shared with you", "title": m.title, "meta": "", "sections": [{"title": "", "blocks": [b]}]}
    else:
        c = scope.get(ContentItem, link.content_id)
        rev = scope.get(Revision, pin["revision_id"])
        meta = f"Revision {rev.rev} · {_status(_approved(scope, rev))}"
        if link.kind == "post":
            p = _post(scope, media_dir, c, rev, pin["captions"])
            out |= {"eyebrow": p["kind"], "title": p["title"] or "Post", "meta": meta, "body": p["body"], "quote": p["quote"],
                    "sections": [{"title": "", "blocks": p["blocks"]}] if p["blocks"] else []}
        else:
            thumb = _usable(scope, rev.thumbnail_id)
            date = _when(scope, c, rev, _zone(org))
            out |= {"eyebrow": "Service preview", "title": title_of(c, rev) or "Service",
                    "meta": " · ".join(x for x in (date, meta) if x), "body": rev.body}
            main = [b for b in (block(rev.media_id or c.media_id, "The service", thumb), block(rev.thumbnail_id, "Thumbnail")) if b]
            if main:
                out["sections"].append({"title": "", "blocks": main})
            posts = []
            for rid in pin["posts"]:
                r = scope.get(Revision, rid)
                item = scope.get(ContentItem, r.content_id) if r else None
                if item and not item.archived_at:
                    posts.append(_post(scope, media_dir, item, r, pin["captions"]))
            if posts:
                out["sections"].append({"title": "Posts for the week", "posts": posts, "blocks": []})
            used = {b["media_id"] for p in posts for b in p["blocks"]}
            clips = [b for mid in pin["clips"] if mid not in used and (b := block(mid))]
            if clips:
                out["sections"].append({"title": "Clips", "blocks": clips})
    if pin["transcript"] and (tb := block(pin["transcript"], "Transcript")):
        out["sections"].append({"title": "Transcript", "blocks": [tb]})
    allowed: set[int] = set()
    for section in out["sections"]:
        for b in section.get("blocks", []) + [b for p in section.get("posts", []) for b in p["blocks"]]:
            if b["type"] != "away":
                allowed.add(b["media_id"])
                allowed |= {x for x in (b.get("captions_id"), b.get("poster_id")) if x}
    if not allowed.issubset({int(x) for x in pin["files"]}):
        return None
    out["allowed"] = allowed
    out["expires_at"] = as_utc(link.expires_at)
    out["accent"] = accent(org)
    return out


def _status(approved: bool) -> str:
    return "Approved" if approved else "Not approved yet"


def _zone(org: Organization | None) -> ZoneInfo:
    try:
        return ZoneInfo(org.timezone if org else "UTC")
    except Exception:  # noqa: BLE001
        return ZoneInfo("UTC")


# ---- the church's colour, for the page --------------------------------------------------------------------------
# The same presets as web/src/theme.ts (light values, which pass contrast on a light page).
PRESETS = {"advent": "#4B44C2", "feast": "#8A5A00", "ordinary": "#2A6E4D", "pentecost": "#B03221"}


def _easter(y: int) -> date:  # anonymous Gregorian algorithm, as theme.ts
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * l_) // 433
    month = (h + l_ - 7 * m + 90) // 25
    return date(y, month, (h + l_ - 7 * m + 33 * month + 19) % 32)


def season_on(d: date) -> str:
    dec24 = date(d.year, 12, 24)
    advent = dec24 - timedelta(days=(dec24.weekday() + 1) % 7 + 21)
    if advent <= d <= dec24:
        return "advent"
    if d >= date(d.year, 12, 25) or d <= date(d.year, 1, 6):
        return "feast"
    e = _easter(d.year)
    if e - timedelta(days=46) <= d <= e - timedelta(days=1):
        return "advent"
    if e <= d < e + timedelta(days=49):
        return "feast"
    if d == e + timedelta(days=49):
        return "pentecost"
    return "ordinary"


DARK = {"advent": "#B0AAFF", "feast": "#EDBE57", "ordinary": "#86D3A6", "pentecost": "#FF927C"}


def _rgb(hex_: str) -> tuple[int, int, int]:
    return int(hex_[1:3], 16), int(hex_[3:5], 16), int(hex_[5:7], 16)


def _lum(hex_: str) -> float:
    def ch(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(hex_)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def _mix(hex_: str, to: int, t: float) -> str:
    return "#" + "".join(f"{round(v + (to - v) * t):02X}" for v in _rgb(hex_))


def accent(org: Organization | None) -> tuple[str, str]:
    """The church's colour for a light page and for a dark one, each readable as text (4.5:1) on its background."""
    a = (org.appearance if org else None) or {}
    colour = a.get("colour") or "year"
    custom = a.get("custom") if isinstance(a.get("custom"), str) else ""
    if colour == "custom" and len(custom) == 7 and custom.startswith("#"):
        try:
            light = dark = custom.upper()
            for i in range(20):  # nudge towards black until it reads on white, towards white until it reads on near-black
                if (1.05) / (_lum(light) + 0.05) >= 4.5:
                    break
                light = _mix(custom, 0, (i + 1) * 0.05)
            for i in range(20):
                if (_lum(dark) + 0.05) / (_lum("#111214") + 0.05) >= 4.5:
                    break
                dark = _mix(custom, 255, (i + 1) * 0.05)
            return light, dark
        except ValueError:
            pass
    season = colour if colour in PRESETS else season_on(datetime.now(_zone(org)).date())
    return PRESETS[season], DARK[season]
