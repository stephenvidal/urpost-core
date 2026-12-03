"""The website player: a public page and a small public answer about what is on air, for the church's own site.

A person switches it on (Channels › Website player) and pastes one iframe line into their website, the way a YouTube
embed works. The page and the JSON answer are the only things this serves without a sign-in, and they hold nothing
private: only broadcasts scheduled as Public, with their title, start time and the YouTube video once it is on air.
The JSON has the same shape as the urPost hub's (`state`, `live`, `next`), so the WordPress Latest Video widget reads
either one.
"""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import limits
from ..deps import Auth, current, get_db, require
from ..models import Broadcast, BroadcastDestination, CalendarEntry, Channel, ContentItem, Organization, Revision, title_of
from ..scope import Scope

router = APIRouter(tags=["player"])

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{2,39}$")
UPCOMING_STATES = ("scheduled", "priming", "primed", "starting")
LOOKAHEAD = timedelta(days=14)
NO_STORE = {"Cache-Control": "no-store", "Access-Control-Allow-Origin": "*"}


def _org_by_slug(db: Session, slug: str) -> Organization | None:
    return db.scalars(select(Organization).where(Organization.player_slug == slug.lower())).first()


def _item(sc: Scope, b: Broadcast) -> dict:
    content = sc.get(ContentItem, sc.get(CalendarEntry, b.entry_id).content_id)
    dests = sc.all(BroadcastDestination, BroadcastDestination.broadcast_id == b.id)
    video_id, watch = "", ""
    for d in dests:
        ch = sc.get(Channel, d.channel_id)
        if ch and ch.provider == "youtube" and d.external_id and d.status in ("live", "reconnecting", "retrying"):
            video_id = d.external_id
        if not watch and d.watch_url and d.status in ("live", "reconnecting", "retrying", "primed"):
            watch = d.watch_url
    return {"title": title_of(content, sc.get(Revision, b.revision_id)), "publish_at": b.publish_at.astimezone(timezone.utc).isoformat(),
            "video_id": video_id, "watch_url": watch}


def live_state(db: Session, org: Organization, at: datetime | None = None) -> dict:
    """What a visitor should see now: the broadcast on air, else the next public one."""
    sc = Scope(db, org.id)
    at = at or datetime.now(timezone.utc)
    public = Broadcast.privacy == "public"
    on_air = sc.one(Broadcast, public, Broadcast.status.in_(("live", "finalizing")))
    upcoming = sc.all(Broadcast, public, Broadcast.status.in_(UPCOMING_STATES), Broadcast.publish_at < at + LOOKAHEAD,
                      order_by=Broadcast.publish_at)
    nxt = upcoming[0] if upcoming else None
    state = "live" if on_air else "upcoming" if nxt else "offline"
    return {"state": state, "org": org.name, "live": _item(sc, on_air) if on_air else None, "next": _item(sc, nxt) if nxt else None}


@router.get("/api/public/live/{slug}")
def public_live(slug: str, db: Session = Depends(get_db)):
    org = _org_by_slug(db, slug)
    if org is None:
        return JSONResponse({"state": "offline", "org": "", "live": None, "next": None}, status_code=404, headers=NO_STORE)
    limits.note_seen(db, f"player:{org.id}")  # for Limits and status; written at most once a minute
    return JSONResponse(live_state(db, org), headers=NO_STORE)


# ---- the page people embed ----------------------------------------------------------------------------------

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__ORG__</title><meta name="robots" content="noindex">
<style>
:root{color-scheme:light dark;--bg:#0c1b33;--fg:#f4efe3;--gold:#d7b45a;--red:#d64545}
*{box-sizing:border-box}html,body{height:100%;margin:0}
body{background:var(--bg);color:var(--fg);font:16px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif}
#app{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:16px;gap:8px}
iframe{position:absolute;inset:0;width:100%;height:100%;border:0}
.pill{display:inline-block;font-size:12px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;padding:4px 10px;border-radius:99px;background:var(--red);color:#fff}
.pill.soon{background:transparent;color:var(--gold);border:1px solid var(--gold)}
h1{font-size:clamp(20px,5vw,32px);margin:4px 0 0}.sub{opacity:.75}.count{font-size:clamp(24px,7vw,44px);font-variant-numeric:tabular-nums;color:var(--gold)}
a.btn{color:var(--bg);background:var(--gold);padding:10px 18px;border-radius:99px;text-decoration:none;font-weight:600;margin-top:8px}
</style></head><body><div id="app" aria-live="polite"></div>
<script>
var SLUG=__SLUG__,ORG=__ORGJSON__,TZ=__TZ__,app=document.getElementById('app'),shown='',target=0,timer=0;
function esc(s){var d=document.createElement('div');d.textContent=s;return d.innerHTML}
function fmt(ms){var s=Math.max(0,Math.floor(ms/1000)),d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60),x=s%60;
 var p=function(n){return n<10?'0'+n:n};return (d?d+'d ':'')+(d||h?p(h)+':':'')+p(m)+':'+p(x)}
function whenText(t){var o={weekday:'long',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'},d=new Date(t);
 try{var church=d.toLocaleString([],Object.assign({timeZone:TZ,timeZoneName:'short'},o)),mine=Intl.DateTimeFormat().resolvedOptions().timeZone;
  if(!mine||mine===TZ||d.toLocaleString([],Object.assign({timeZone:TZ},o))===d.toLocaleString([],o))return church;
  return church+' ('+d.toLocaleTimeString([],{hour:'numeric',minute:'2-digit'})+' your time)'}
 catch(e){return d.toLocaleString([],o)}}
function tick(){var el=document.getElementById('count');if(!el)return;var left=target-Date.now();
 if(left<=0){el.textContent='Starting soon';return}el.textContent=fmt(left)}
function render(d){
 var key=d.state+'|'+((d.live||d.next||{}).video_id||'')+'|'+((d.live||d.next||{}).publish_at||'')+'|'+((d.live||d.next||{}).title||'');
 if(key===shown)return;shown=key;clearInterval(timer);var it=d.live||d.next||{};
 if(d.state==='live'&&it.video_id){app.innerHTML='<iframe title="'+esc(it.title||ORG)+'" src="https://www.youtube-nocookie.com/embed/'+encodeURIComponent(it.video_id)+'?autoplay=1&rel=0&playsinline=1" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>';return}
 if(d.state==='live'){app.innerHTML='<span class="pill">Live now</span><h1>'+esc(it.title||ORG)+'</h1>'+(it.watch_url?'<a class="btn" target="_blank" rel="noopener" href="'+esc(it.watch_url)+'">Watch live</a>':'');return}
 if(d.state==='upcoming'){target=Date.parse(it.publish_at);
  var when=whenText(target);
  app.innerHTML='<span class="pill soon">Next service</span><h1>'+esc(it.title||ORG)+'</h1><div class="count" id="count"></div><div class="sub">'+esc(when)+'</div>';
  tick();timer=setInterval(tick,1000);return}
 app.innerHTML='<h1>'+esc(ORG)+'</h1><div class="sub">Nothing is on air right now. Check back at our next service.</div>'}
function load(){fetch('/api/public/live/'+encodeURIComponent(SLUG),{cache:'no-store'}).then(function(r){return r.json()}).then(render).catch(function(){})}
load();setInterval(function(){if(!document.hidden)load()},20000);document.addEventListener('visibilitychange',load);
</script></body></html>"""


OFF_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Nothing on air</title><meta name="robots" content="noindex">
<style>html,body{height:100%;margin:0}body{background:#0c1b33;color:#f4efe3;font:16px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif;
display:flex;align-items:center;justify-content:center;text-align:center;padding:16px;box-sizing:border-box}p{opacity:.75;margin:0}</style>
</head><body><p>Nothing is on air here right now.</p></body></html>"""


def _page(db: Session, slug: str) -> HTMLResponse:
    org = _org_by_slug(db, slug)
    if org is None:
        # A plain page, not JSON: a church site may still frame this address after the player is turned off.
        return HTMLResponse(OFF_PAGE, status_code=404, headers={"Cache-Control": "no-cache", "Content-Security-Policy": "frame-ancestors *"})
    body = (PAGE.replace("__ORGJSON__", json.dumps(org.name).replace("</", "<\\/")).replace("__SLUG__", json.dumps(org.player_slug))
            .replace("__TZ__", json.dumps(org.timezone or "UTC"))
            .replace("__ORG__", html.escape(org.name)))
    # Any site may frame it: that is its job. Nothing on it is private.
    return HTMLResponse(body, headers={"Cache-Control": "no-cache", "Content-Security-Policy": "frame-ancestors *"})


@router.get("/embed/{slug}", response_class=HTMLResponse)
def embed(slug: str, db: Session = Depends(get_db)):
    return _page(db, slug)


@router.get("/watch/{slug}", response_class=HTMLResponse)
def watch(slug: str, db: Session = Depends(get_db)):
    return _page(db, slug)


# ---- switching it on ----------------------------------------------------------------------------------------

def _settings_view(request: Request, org: Organization) -> dict:
    base = (request.app.state.settings.public_url or str(request.base_url)).rstrip("/")
    slug = org.player_slug
    out = {"enabled": bool(slug), "slug": slug, "default_slug": re.sub(r"[^a-z0-9-]", "", org.slug.lower()) or "church"}
    if slug:
        src = f"{base}/embed/{slug}"
        out |= {"embed_url": src, "watch_url": f"{base}/watch/{slug}", "hub_address": base, "live_url": f"{base}/api/public/live/{slug}",
                "snippet": f'<iframe src="{src}" title="{html.escape(org.name, quote=True)} live" width="100%" '
                           f'style="aspect-ratio:16/9;border:0" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" '
                           f'allowfullscreen loading="lazy"></iframe>'}
    return out


class PlayerIn(BaseModel):
    enabled: bool
    slug: str | None = None


@router.get("/api/player")
def get_player(request: Request, auth: Auth = Depends(current)):
    return _settings_view(request, auth.scope.db.get(Organization, auth.org_id))


@router.put("/api/player")
def set_player(body: PlayerIn, request: Request, auth: Auth = Depends(require("channels.manage"))):
    db = auth.scope.db
    org = db.get(Organization, auth.org_id)
    if not body.enabled:
        org.player_slug = None
    else:
        slug = (body.slug or org.player_slug or _settings_view(request, org)["default_slug"]).strip().lower()
        if not SLUG.match(slug):
            raise HTTPException(422, "Use 3 to 40 lowercase letters, numbers or dashes")
        taken = db.scalars(select(Organization).where(Organization.player_slug == slug, Organization.id != org.id)).first()
        if taken:
            raise HTTPException(409, "That name is already used")
        org.player_slug = slug
    auth.scope.audit("player.set", "", enabled=body.enabled, slug=org.player_slug)
    db.flush()
    return _settings_view(request, org)
