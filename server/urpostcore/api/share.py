"""Share links (`share.py`): the team makes, lists, extends and turns off links; anyone with a link sees a no-sign-in
page (`/s/{token}`) that plays what it shares on a phone. The page and its files are the only things served without a
sign-in here, and only for a link that is still on and not expired, and only the files that link shows right now."""

from __future__ import annotations

import html
import re
from typing import Literal
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import services, share
from ..deps import Auth, current, get_db, require
from ..models import ContentItem, MediaItem, Organization, Revision, ShareLink, User, as_utc, title_of
from ..scope import Scope
from ..storage import media_path

router = APIRouter(tags=["share"])


def _base(request: Request) -> str:
    return (request.app.state.settings.public_url or str(request.base_url)).rstrip("/")


def _row(request: Request, auth: Auth, link: ShareLink, names: dict[int, str]) -> dict:
    pin = share.resolve(auth.scope, link)
    available = share.state(link) == "active" and share.valid(auth.scope, request.app.state.settings, link, pin)
    token = share.token_of(request.app.state.box, link) if available else None
    return {
        "id": link.id, "kind": link.kind, "media_id": link.media_id, "content_id": link.content_id, "label": link.label,
        "allow_download": bool(link.allow_download), "state": share.state(link), "available": available,
        "rev": pin.get("rev"), "draft": pin.get("draft"), "include_extras": pin.get("extras"),
        "url": share.address(_base(request), token) if token else None,
        "created_at": as_utc(link.created_at).isoformat(), "created_by": names.get(link.created_by or 0),
        "expires_at": as_utc(link.expires_at).isoformat(),
        "revoked_at": as_utc(link.revoked_at).isoformat() if link.revoked_at else None,
        "opens": link.opens, "first_opened_at": as_utc(link.first_opened_at).isoformat() if link.first_opened_at else None,
        "last_opened_at": as_utc(link.last_opened_at).isoformat() if link.last_opened_at else None,
        "what": _what(auth, link, pin), "mode": (link.preview or {}).get("mode", "locked"),
    }


def _what(auth: Auth, link: ShareLink, pin: dict) -> str:
    if link.kind == "media":
        m = auth.scope.get(MediaItem, link.media_id or 0)
        return m.title if m and m.removed_at is None else "A file that was deleted"
    c = auth.scope.get(ContentItem, link.content_id or 0)
    rev = auth.scope.get(Revision, pin.get("revision_id") or 0)
    return (title_of(c, rev) or f"Content {c.id}") if c else "Content that was deleted"


def _names(request: Request, auth: Auth, links: list[ShareLink]) -> dict[int, str]:
    ids = {x.created_by for x in links if x.created_by}
    if not ids:
        return {}
    db = auth.scope.db
    return {u.id: (u.name or u.email.split("@")[0]) for u in db.query(User).filter(User.id.in_(ids))}


Mode = Literal["latest_approved", "scheduled", "locked"]


def _choose(auth: Auth, cid: int, mode: Mode | None, number: int | None):
    auth.scope.lock_content(cid)
    c = auth.scope.get(ContentItem, cid)
    if not c or c.archived_at:
        raise HTTPException(409, "Restore the content before sharing.")
    revs, ids = services.revisions(auth.scope, c)
    approved = [r for r in revs if r.id in ids]
    if mode is None:
        mode = "locked" if number or not approved else "latest_approved"
    if mode == "scheduled":
        entry = share.scheduled(auth.scope, cid)
        rev = next((r for r in approved if entry and r.id == entry.revision_id), None)
        if not rev:
            raise HTTPException(409, "Schedule an approved revision first.")
    elif mode == "locked" and number:
        rev = next((r for r in revs if r.rev == number and (r.id in ids or r == revs[-1])), None)
        if not rev:
            raise HTTPException(409, "That version changed. Choose a revision again.")
    elif approved:
        rev = approved[-1]
    elif mode == "locked" and not number:
        rev = revs[-1]
    else:
        raise HTTPException(409, "Approve a revision first or lock a draft for review.")
    return mode, rev, approved


class ShareIn(BaseModel):
    mode: Mode | None = None
    kind: str
    media_id: int | None = None
    content_id: int | None = None
    days: int = share.DEFAULT_DAYS
    label: str = Field(default="", max_length=120)
    allow_download: bool = False
    rev: int | None = Field(default=None, ge=1)
    include_extras: bool = False


@router.post("/api/shares", status_code=201)
def create(body: ShareIn, request: Request, auth: Auth = Depends(require("library.write"))):
    if body.kind not in share.KINDS:
        raise HTTPException(422, "Share a file, a post or a service")
    if body.days not in share.DAYS:
        raise HTTPException(422, f"A link lasts {', '.join(map(str, share.DAYS))} days")
    mode = "locked"
    rev = None
    if body.kind == "media":
        m = auth.scope.get(MediaItem, body.media_id or 0)
        if not m or m.removed_at is not None:
            raise HTTPException(404, "That file isn't in the library")
        target = {"media_id": m.id, "content_id": None}
    else:
        c = auth.scope.get(ContentItem, body.content_id or 0)
        if not c:
            raise HTTPException(404, "Not found")
        if c.archived_at is not None:
            raise HTTPException(409, "It's archived. Restore it to share it.")
        if body.kind == "service" and not (c.kind == "broadcast" and c.media_id):
            raise HTTPException(422, "Only a service with a recording can be shared as a whole service")
        mode, rev, approved = _choose(auth, c.id, body.mode or ("locked" if body.include_extras else None), body.rev)
        if body.include_extras and mode != "locked":
            raise HTTPException(422, "Lock a revision to include related material.")
        target = {"media_id": None, "content_id": c.id}
    link, _ = share.make(auth.scope, request.app.state.box, kind=body.kind, days=body.days, label=body.label.strip(),
                         allow_download=body.allow_download, by=auth.user.id, **target)
    if rev and mode != "locked":
        share.follow(auth.scope, link, mode, rev, approved)
    else:
        link.preview = share.capture(auth.scope, link, rev, body.include_extras and link.kind in ("service", "media")) | {"mode": mode}
    row = _row(request, auth, link, _names(request, auth, [link]))
    if not row["available"]:
        raise HTTPException(409, "This recording has cuts, hidden sections or timing changes. Share a cleared export instead.")
    auth.scope.audit("share.create", f"share:{link.id}", kind=link.kind, media_id=link.media_id, content_id=link.content_id,
                     days=body.days, mode=mode, rev=link.preview["rev"], extras=link.preview["extras"])
    auth.scope.db.commit()
    return row


@router.get("/api/shares")
def list_links(request: Request, kind: str | None = None, media_id: int | None = None, content_id: int | None = None,
               auth: Auth = Depends(require("library.write"))):
    where = []
    if kind:
        where.append(ShareLink.kind == kind)
    if media_id is not None:
        where.append(ShareLink.media_id == media_id)
    if content_id is not None:
        where.append(ShareLink.content_id == content_id)
    links = auth.scope.all(ShareLink, *where, order_by=ShareLink.id.desc())[:200]
    names = _names(request, auth, links)
    return [_row(request, auth, x, names) for x in links]


class SharePatch(BaseModel):
    mode: Mode | None = None
    rev: int | None = Field(default=None, ge=1)
    days: int | None = None  # from now
    label: str | None = Field(default=None, max_length=120)
    allow_download: bool | None = None


def _mine(auth: Auth, link_id: int) -> ShareLink:
    link = auth.scope.get(ShareLink, link_id)
    if not link:
        raise HTTPException(404, "Not found")
    return link


@router.patch("/api/shares/{link_id}")
def change(link_id: int, body: SharePatch, request: Request, auth: Auth = Depends(require("library.write"))):
    link = _mine(auth, link_id)
    if link.revoked_at is not None:
        raise HTTPException(409, "This link is turned off. Make a new one.")
    if body.mode:
        if not link.content_id or share.state(link) != "active":
            raise HTTPException(409, "Choose an active service or post link.")
        mode, rev, approved = _choose(auth, link.content_id, body.mode, body.rev)
        if rev not in approved:
            raise HTTPException(409, "Only approved revisions can replace an existing preview.")
        share.follow(auth.scope, link, mode, rev, approved)
        if not share.available(auth.scope, request.app.state.settings, link):
            raise HTTPException(409, "This preview is restricted or unavailable.")
        auth.scope.audit("share.retarget", f"share:{link.id}", mode=mode, rev=rev.rev)
    if body.days is not None:
        if body.days not in share.DAYS:
            raise HTTPException(422, f"A link lasts {', '.join(map(str, share.DAYS))} days")
        link.expires_at = share.now() + timedelta(days=body.days)
    if body.label is not None:
        link.label = body.label.strip()
    if body.allow_download is not None:
        link.allow_download = body.allow_download
    auth.scope.audit("share.change", f"share:{link.id}", days=body.days, allow_download=body.allow_download)
    return _row(request, auth, link, _names(request, auth, [link]))


@router.delete("/api/shares/{link_id}")
def turn_off(link_id: int, request: Request, auth: Auth = Depends(require("library.write"))):
    link = _mine(auth, link_id)
    if link.revoked_at is None:
        link.revoked_at = share.now()
        auth.scope.audit("share.off", f"share:{link.id}")
    return _row(request, auth, link, _names(request, auth, [link]))


# ---- the public side ---------------------------------------------------------------------------------------------

PRIVATE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow"}
PAGE_HEADERS = PRIVATE | {"Content-Security-Policy": "default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'; "
                                                      "script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"}


def _open(db: Session, token: str) -> ShareLink | None:
    link = share.find(db, token)
    return link if link is not None and share.state(link) == "active" else None


def _member_of(request: Request, db: Session, org_id: int) -> bool:
    """Someone signed in to this organization (checking the link they made) isn't counted as an opening."""
    if not request.cookies:
        return False
    try:
        return current(request, db).org_id == org_id
    except HTTPException:
        return False


@router.get("/s/{token}", response_class=HTMLResponse, include_in_schema=False)
def page(token: str, request: Request, db: Session = Depends(get_db)):
    link = share.find(db, token)
    org = db.get(Organization, link.org_id) if link else None
    if link is None or share.state(link) != "active":
        why = ("This link was turned off." if link and link.revoked_at else "This link has expired." if link else "This link doesn't work.")
        return HTMLResponse(_gone(org, why), status_code=410 if link else 404, headers=PAGE_HEADERS)
    v = share.view(db, request.app.state.settings, link)
    if v is None:
        return HTMLResponse(_gone(org, "What this link shared isn't available any more."), status_code=410, headers=PAGE_HEADERS)
    return HTMLResponse(render(v, token, _zone(org)), headers=PAGE_HEADERS)


@router.post("/api/public/share/{token}/opened", status_code=204)
def opened(token: str, request: Request, db: Session = Depends(get_db)):
    link = _open(db, token)
    if link is None or not share.available(Scope(db, link.org_id), request.app.state.settings, link):
        raise HTTPException(404, "Not found")
    if not _member_of(request, db, link.org_id):
        t = share.now()
        link.opens = (link.opens or 0) + 1
        link.first_opened_at = link.first_opened_at or t
        link.last_opened_at = t
        db.commit()
    return JSONResponse(None, status_code=204, headers=PRIVATE)


@router.get("/api/public/share/{token}/file/{media_id}")
def file(token: str, media_id: int, request: Request, download: bool = False, db: Session = Depends(get_db)):
    link = _open(db, token)
    if link is None:
        raise HTTPException(404, "This link has expired or was turned off")
    v = share.view(db, request.app.state.settings, link, text=False)
    if v is None or media_id not in v["allowed"]:
        raise HTTPException(404, "Not found")
    m = Scope(db, link.org_id).get(MediaItem, media_id)
    path = media_path(request.app.state.settings.media_dir, m)
    if not path.exists():
        raise HTTPException(404, "Not found")
    # Starlette answers Range requests, so the player can seek a long recording on a phone.
    return FileResponse(path, media_type=m.content_type, filename=m.filename, headers=PRIVATE,
                        content_disposition_type="attachment" if download and link.allow_download else "inline")


def _zone(org: Organization | None) -> ZoneInfo:
    return share._zone(org)


# ---- the page ------------------------------------------------------------------------------------------------------

def _e(s: object) -> str:
    return html.escape(str(s or ""), quote=True)


BOLD = re.compile(r"\*\*(.+?)\*\*")


def _paras(text: str) -> str:
    """Plain paragraphs; **bold** (which AI drafts use) shows as bold, like the app's Prose."""
    parts = [p.strip() for p in (text or "").replace("\r", "").split("\n\n") if p.strip()]
    return "".join("<p>" + BOLD.sub(r"<strong>\1</strong>", _e(p)).replace("\n", "<br>") + "</p>" for p in parts)


def _size(n: int) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def _block_html(b: dict, token: str, download: bool, main: bool = False) -> str:
    src = f"/api/public/share/{_e(token)}/file/{b['media_id']}"
    label = f'<p class="label">{_e(b["label"])}</p>' if b.get("label") and b["type"] != "transcript" else ""
    dl = (f'<a class="btn" href="{src}?download=1" download>Download{" (" + _size(b["size"]) + ")" if b.get("size") else ""}</a>'
          if download and b["type"] not in ("away", "transcript") else "")
    t = b["type"]
    if t == "video":
        poster = f' poster="/api/public/share/{_e(token)}/file/{b["poster_id"]}"' if b.get("poster_id") else ""
        track = (f'<track kind="captions" srclang="en" label="Captions" src="/api/public/share/{_e(token)}/file/{b["captions_id"]}">'
                 if b.get("captions_id") else "")
        nodl = "" if download else ' controlslist="nodownload"'
        return (f'<figure class="media">{label}<video{" id=main" if main else ""} controls playsinline preload="metadata"{poster}{nodl}>'
                f'<source src="{src}#t=0.1" type="{_e(b["content_type"])}">{track}</video>'
                f'{"" if main else "<figcaption>" + _e(b["title"]) + "</figcaption>"}{dl}</figure>')
    if t == "audio":
        nodl = "" if download else ' controlslist="nodownload"'
        return (f'<figure class="media">{label}<audio{" id=main" if main else ""} controls preload="metadata" src="{src}"{nodl}></audio>'
                f'<figcaption>{_e(b["title"])}</figcaption>{dl}</figure>')
    if t == "image":
        return f'<figure class="media">{label}<img src="{src}" alt="{_e(b["alt"])}" loading="lazy">{dl}</figure>'
    if t == "transcript":
        lines = b.get("lines") or []
        if not lines:
            return '<p class="muted">The transcript is empty.</p>'
        rows = "".join(f'<p><button type="button" class="at" data-t="{x["start"]:.1f}">{_e(x["at"])}</button> {_e(x["text"])}</p>' for x in lines)
        more = '<p class="muted">The rest is left out here because it is very long.</p>' if b.get("cut") else ""
        return f'<details class="transcript"><summary>Read the transcript</summary><div class="lines">{rows}{more}</div></details>'
    if t == "away":
        return f'<div class="card away"><strong>{_e(b["title"])}</strong><p class="muted">{_e(b["why"])}</p></div>'
    return (f'<div class="card file"><strong>{_e(b["title"])}</strong><p class="muted">{_e(b["filename"])} · {_size(b.get("size") or 0)}</p>'
            f'<a class="btn" href="{src}" target="_blank" rel="noopener">Open</a>{dl}</div>')


def _post_html(p: dict, token: str, download: bool) -> str:
    pill = f'<span class="pill {"ok" if p["approved"] else ""}">{"Approved" if p["approved"] else "Not approved yet"}</span>'
    quote = f'<blockquote>{_e(p["quote"])}</blockquote>' if p.get("quote") else ""
    media = "".join(_block_html(b, token, download) for b in p["blocks"])
    title = f'<h3>{_e(p["title"])}</h3>' if p.get("title") else ""
    return (f'<article class="card post"><div class="spread"><span class="kind">{_e(p["kind"])}</span>{pill}</div>{title}{quote}'
            f'{media}<div class="words">{_paras(p["body"]) or "<p class=muted>No words yet.</p>"}</div></article>')


def render(v: dict, token: str, tz: ZoneInfo) -> str:
    light, dark = v["accent"]
    download = v["download"]
    first = True
    body = []
    for s in v["sections"]:
        inner = []
        for b in s.get("blocks", []):
            inner.append(_block_html(b, token, download, main=first and b["type"] in ("video", "audio")))
            if b["type"] in ("video", "audio"):
                first = False
        for p in s.get("posts", []):
            inner.append(_post_html(p, token, download))
        head = f'<h2>{_e(s["title"])}</h2>' if s.get("title") else ""
        body.append(f'<section>{head}{"".join(inner)}</section>')
    words = f'<div class="words lead">{_paras(v.get("body", ""))}</div>' if v.get("body") else ""
    quote = f'<blockquote>{_e(v["quote"])}</blockquote>' if v.get("quote") else ""
    meta = f'<p class="meta">{_e(v["meta"])}</p>' if v.get("meta") else ""
    until = v["expires_at"].astimezone(tz)
    until_s = until.strftime("%A, %B ") + str(until.day)
    italic = " italic" if v["kind"] == "service" else ""
    # The words go after the video for a service (watch first), before it for a post (read first).
    top, rest = ((words + quote, "") if v["kind"] == "post" else ("", words))
    return PAGE.format(
        title=_e(v["title"]), org=_e(v["org"]), eyebrow=_e(v.get("eyebrow", "")), italic=italic, meta=meta,
        light=light, dark=dark, top=top, sections="".join(body[:1]) + rest + "".join(body[1:]), until=_e(until_s),
        token=_e(token),
    )


def _gone(org: Organization | None, why: str) -> str:
    light, dark = share.accent(org)
    who = f"Ask {_e(org.name)} for a new link." if org else "Ask whoever sent it for a new link."
    return PAGE.format(title="Link not available", org=_e(org.name if org else "urPost"), eyebrow="", italic="", meta="",
                       light=light, dark=dark, top=f'<div class="words lead"><p>{_e(why)} {who}</p></div>', sections="", until="",
                       token="").replace('<p class="foot">This link works until .</p>', "")


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer">
<title>{title} · {org}</title>
<style>
:root{{color-scheme:light dark;--bg:#FBFAF7;--card:#FFFFFF;--ink:#1C1B1A;--ink2:#55524C;--line:#E6E2DA;--accent:{light};--ok:#2A6E4D;--okbg:#E3F1E8;
 --serif:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,"Times New Roman",serif;--sans:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111214;--card:#1A1B1E;--ink:#F1EEE8;--ink2:#B4AFA6;--line:#2C2D31;--accent:{dark};--ok:#86D3A6;--okbg:#17271E}}}}
*{{box-sizing:border-box}}html{{-webkit-text-size-adjust:100%}}
body{{margin:0;background:var(--bg);color:var(--ink);font:1.0625rem/1.55 var(--sans)}}
main{{max-width:760px;margin:0 auto;padding:28px 16px 56px}}
.org{{font-size:.8rem;letter-spacing:.12em;text-transform:uppercase;color:var(--accent);font-weight:700;margin:0}}
.eyebrow{{font-size:.85rem;color:var(--ink2);margin:.6rem 0 0}}
h1{{font-family:var(--serif);font-weight:600;font-size:clamp(1.8rem,7vw,2.6rem);line-height:1.12;margin:.2rem 0 .4rem;overflow-wrap:anywhere}}
h1.italic{{font-style:italic}}
.meta{{color:var(--ink2);margin:0 0 1rem}}
h2{{font-family:var(--serif);font-weight:600;font-size:1.35rem;margin:2.2rem 0 .8rem}}
h3{{font-size:1.05rem;margin:.4rem 0}}
section{{display:flex;flex-direction:column;gap:14px}}
figure{{margin:0}}
.media video,.media img{{display:block;width:100%;max-height:min(78vh,640px);border-radius:14px;background:#000;object-fit:contain}}
.media img{{background:transparent;height:auto}}
.media audio{{width:100%}}
figcaption{{color:var(--ink2);font-size:.9rem;margin-top:.4rem}}
.label{{font-size:.8rem;letter-spacing:.08em;text-transform:uppercase;color:var(--ink2);margin:0 0 .4rem;font-weight:600}}
.words p{{margin:0 0 .8rem;overflow-wrap:anywhere}}.words.lead{{margin-top:1rem}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px;display:flex;flex-direction:column;gap:10px}}
.spread{{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}}
.kind{{font-size:.8rem;letter-spacing:.08em;text-transform:uppercase;color:var(--accent);font-weight:700}}
.pill{{font-size:.8rem;border-radius:99px;padding:2px 10px;border:1px solid var(--line);color:var(--ink2)}}
.pill.ok{{background:var(--okbg);color:var(--ok);border-color:transparent}}
blockquote{{margin:0;padding-left:14px;border-left:3px solid var(--accent);font-family:var(--serif);font-style:italic;font-size:1.1rem}}
.btn{{align-self:flex-start;display:inline-block;margin-top:8px;padding:9px 16px;border-radius:99px;border:1px solid var(--accent);color:var(--accent);
 text-decoration:none;font-weight:600;font-size:.95rem;min-height:44px;line-height:24px}}
.muted{{color:var(--ink2)}}
details.transcript{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:4px 16px}}
details.transcript summary{{cursor:pointer;padding:12px 0;font-weight:600;color:var(--accent);min-height:44px}}
.lines{{padding-bottom:12px;max-height:70vh;overflow:auto}}.lines p{{margin:0 0 .8rem}}
.at{{font:600 .85rem var(--sans);color:var(--accent);background:none;border:0;padding:0 4px 0 0;cursor:pointer;font-variant-numeric:tabular-nums}}
.foot{{margin-top:3rem;color:var(--ink2);font-size:.85rem;border-top:1px solid var(--line);padding-top:1rem}}
:focus-visible{{outline:3px solid var(--accent);outline-offset:2px}}
</style></head><body><main>
<p class="org">{org}</p><p class="eyebrow">{eyebrow}</p>
<h1 class="{italic}">{title}</h1>{meta}{top}
{sections}
<p class="foot">This link works until {until}.</p>
</main>
<script>
(function(){{var t="{token}";if(!t)return;
 try{{fetch("/api/public/share/"+encodeURIComponent(t)+"/opened",{{method:"POST",credentials:"same-origin",keepalive:true}})}}catch(e){{}}
 var v=document.getElementById("main");
 document.addEventListener("click",function(e){{var b=e.target.closest&&e.target.closest(".at");if(!b||!v)return;
  v.currentTime=parseFloat(b.getAttribute("data-t"))||0;v.play&&v.play();v.scrollIntoView({{behavior:"smooth",block:"center"}})}});
}})();
</script></body></html>"""
