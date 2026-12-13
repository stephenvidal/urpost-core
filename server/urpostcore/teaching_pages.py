"""Lightweight, accessible public pages. No workspace session, application bundle or third-party player."""
from __future__ import annotations

import secrets
from datetime import datetime
from html import escape as h
from urllib.parse import urlencode

from fastapi.responses import HTMLResponse

CSS = """
*{box-sizing:border-box}
:root{--paper:#fbf9f5;--ink:#272238;--muted:#6c6476;--line:#e6dfd8;--purple:#563b8d;--pale:#f4edfb;--card:#fff}
body{margin:0 auto;padding:0 clamp(16px,4vw,68px) 5rem;max-width:1320px;background:var(--paper);color:var(--ink);font:17px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
h1,h2,blockquote{font-family:Georgia,serif;font-weight:500;line-height:1.08;letter-spacing:-.035em}
h1{font-size:clamp(38px,6vw,76px);margin:.3em 0}
h2{font-size:clamp(26px,3vw,38px);margin:.3em 0}
a{color:var(--purple);text-underline-offset:4px}
nav,.row,form,.actions{display:flex;align-items:center;gap:15px;flex-wrap:wrap}
nav{padding:1.4rem 0;justify-content:space-between}
nav a:first-child{display:flex;gap:12px;align-items:center;color:inherit;font-weight:650;text-decoration:none}
.mark{background:linear-gradient(140deg,#f9ae80,#754eaa);border-radius:50% 50% 6px 6px;width:31px;height:31px;display:inline-block;flex-shrink:0}
small,time,.meta,.actions,footer{color:var(--muted);font-size:14px}
header{padding:clamp(22px,4vw,52px);color:#fff;background:linear-gradient(100deg,#221736ef 10%,#3d2755ab 54%,#28172a08),#36234c url('/dawn.svg') center/cover;border-radius:24px}
header p{margin:0 0 1.5em;max-width:28em;text-wrap:balance}
form{background:var(--card);border-radius:15px;padding:6px;gap:0;max-width:590px;flex-wrap:nowrap}
input,button{font:inherit;color:var(--ink);padding:.67em;border:0;border-radius:10px}
input{background:var(--card);flex:1;min-width:0}
button,.primary{background:var(--purple);color:white;padding:.7em 1.2em;font-weight:600;cursor:pointer;text-decoration:none;border-radius:10px}
:focus-visible{outline:3px solid #d18635;outline-offset:3px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(335px,100%),1fr));gap:20px}
.card{padding:clamp(18px,3vw,29px);background:var(--card);border:1px solid var(--line);border-radius:20px}
.card h2 a{color:inherit;text-decoration:none}
.tags{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin-top:14px}
.tags a{font-size:14px;text-decoration:none;background:var(--pale);color:var(--purple);padding:5px 12px;border-radius:30px}
blockquote{font-size:clamp(22px,2.4vw,30px);line-height:1.26;max-width:40ch;margin:1.2em 0;font-style:italic}
.row{margin:28px 0 16px;justify-content:space-between}
.player{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:26px;margin:32px 0}
video,audio{width:100%;max-height:68vh;display:block;border-radius:18px;background:#211a31}
.actions{margin:16px 0}
#lines{overflow:auto;max-height:min(64vh,720px);padding:0 8px 0 0;scroll-margin:20px 0}
#lines a{display:flex;align-items:baseline;gap:12px;border-bottom:1px solid var(--line);text-decoration:none;color:inherit;padding:16px 12px;border-radius:9px}
#lines a:hover,#lines a[aria-current]{background:var(--pale)}
#lines time{min-width:3.5em;color:var(--purple);font-variant-numeric:tabular-nums;}
article p{white-space:pre-wrap;max-width:68ch;font:20px/1.7 Georgia,serif}
footer{border-top:1px solid var(--line);margin-top:44px;padding-top:22px}
@media(max-width:760px){.player{display:block;margin-top:20px}.player>div:first-child{position:sticky;top:0;background:var(--paper);z-index:2;padding:6px 0}.actions{gap:12px;margin:12px 0}.card{padding:19px}video{max-height:40vh}nav{padding:16px 0}header{padding:24px 17px}form{font-size:16px}input{padding:9px}button{padding:10px 12px}#lines{max-height:50vh}}
@media(prefers-color-scheme:dark){:root{--paper:#18151e;--card:#241e2d;--ink:#fff8f2;--line:#42394a;--muted:#c3b9ce;--pale:#38294a;--purple:#d2b7ff}button,.primary{color:#2a1742}}
"""

PLAYER = """
const media=document.querySelector('#media'), list=[...document.querySelectorAll('[data-start]')];
let active;
function tick(){
 const i=list.findLast(a=>Number(a.dataset.start)<=media.currentTime+0.02);
 if(i!==active){active?.removeAttribute('aria-current');i?.setAttribute('aria-current','true');active=i}
}
for(const a of list)a.addEventListener('click',e=>{
 if(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;
 e.preventDefault();
 media.currentTime=Number(a.dataset.start);
 media.play().catch(()=>{});
 history.replaceState(null,'',a.href);tick()
});
media.addEventListener('timeupdate',tick);
media.addEventListener('loadedmetadata',()=>{
 const start=Number(new URLSearchParams(location.search).get('t'))||0;
 if(start>0)media.currentTime=Math.min(media.duration,start);
 tick();
 if(start>0&&active)document.querySelector('#lines').scrollTop=active.offsetTop-list[0].offsetTop;
});
"""


def _clock(t):
    t = int(t)
    return f"{t // 60}:{t % 60:02d}"


def _tags(base, row):
    parts = dict.fromkeys(filter(None, (row["series"], *row["topics"], *row["references"])))
    return '<div class="tags">' + "".join(f'<a href="{base}?{urlencode({"q": tag})}">{h(tag)}</a>' for tag in parts) + '</div>'


def _wrap(org, title, content, headers, script=""):
    nonce = secrets.token_urlsafe(16)
    name = h(org.name)
    policy = f"default-src 'none'; media-src 'self'; img-src 'self'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; form-action 'self'; base-uri 'none'"
    head = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{h(title)} · {name}</title><style nonce="{nonce}">{CSS}</style></head>
<body><nav><a href="/teaching/{h(org.slug)}"><span class="mark"></span>{name}</a>
<a href="/teaching/{h(org.slug)}">All teachings</a></nav><main>"""
    return HTMLResponse(head + content + f"""</main><footer>{name} · Teaching archive</footer>
<script nonce="{nonce}">{script}</script></body></html>""", headers={**headers, "Content-Security-Policy": policy})


def index(org, hits, q, page, headers):
    base = f"/teaching/{h(org.slug)}"
    title = f'Results for “{h(q)}”' if q else "Recent teachings"
    feed = f'<a href="{base}/feed.xml">Podcast feed</a>' if any(row["audio"] for row in hits) else ""
    body = f"""<header><h1>Teaching archive</h1><p>Find a passage, revisit a message or listen from the very moment you remember.</p>
<form action="{base}" role="search"><input aria-label="Search the archive" type="search" name="q" maxlength="140" value="{h(q)}"
placeholder="Topic, series or Scripture"><button>Search</button></form></header>
<div class="row"><h2>{title}</h2>{feed}</div><div class="grid">"""
    for row in hits[:12]:
        cue = row["cue"]
        link = h(row["path"]) + "?t=" + str(cue["start"])
        quote = cue["text"][:230] + ("…" if len(cue["text"]) > 230 else "")
        date = datetime.fromisoformat(row["published"]).strftime("%b %d, %Y")
        body += f"""<section class="card">
<div class="meta">{date} · {_clock(row["duration"])}{" · Article" if row["article"] else ""}</div>
<h2><a href="{link}">{h(row["title"])}</a></h2>{_tags(base, row)}
<blockquote>“{h(quote)}”</blockquote>
<div class="actions"><a href="{link}" class="primary">Play from {_clock(cue["start"])}</a>
<a href="{h(row["path"])}#transcript">Transcript</a></div></section>"""
    if not hits:
        body += f'<p>No matching recordings. Try fewer words or <a href="{base}">show all</a>.</p>'
    body += '</div><div class="row">'
    for label, target in [("Previous", page-1), ("Next", page+1)]:
        if 0 <= target < page or (target > page and len(hits) > 12):
            body += f'<a href="{base}?{h(urlencode({"q": q, "page": target}))}">{label}</a>'
    return _wrap(org, "Teaching archive", body + "</div>", headers)


def detail(org, row, lines, article, t, headers):
    base = f"/teaching/{h(org.slug)}"
    page = f"{base}/{row['key']}"
    tag = "video" if row["type"].startswith("video/") else "audio"
    body = f"""<h1>{h(row["title"])}</h1>{_tags(base, row)}
<div class="player"><div><{tag} id="media" preload="metadata" playsinline controls src="{page}/recording#t={t}">
<track src="{page}/captions.vtt" kind="captions" label="Transcript" srclang="en" default>
</{tag}><div class="actions"><a download href="{page}/captions.vtt">WebVTT</a>
<a download href="{page}/captions.srt">SRT</a>"""
    if row["audio"]:
        body += f'<a href="{page}/episode.mp3">Listen to audio</a><a href="{base}/feed.xml">Podcast feed</a>'
    if article:
        body += '<a href="#article">Read article</a>'
    body += '</div></div><section id="transcript"><h2>Transcript</h2><small>Choose any line to play it.</small><div id="lines">'
    body += "".join(f'<a href="{page}?t={s["start"]}" data-start="{s["start"]}"><time>{_clock(s["start"])}</time><span>{h(s["text"])}</span></a>' for s in lines)
    body += '</div></section></div>'
    if article:
        body += f'<article class="card" id="article"><h2>{h(article["title"])}</h2><p>{h(article["body"])}</p></article>'
    return _wrap(org, row["title"], body, headers, PLAYER)
