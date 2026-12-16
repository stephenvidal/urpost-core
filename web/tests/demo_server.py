"""Interactive sample church for a private preview. Never mount this in the application.

Run from server/ with .venv/bin/python ../web/tests/demo_server.py 3000 <empty-folder>
Use --preview only behind a private cloud preview. All changes affect the sample folder.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import sys
from datetime import timedelta
from pathlib import Path

for key in list(os.environ):
    if key.startswith("URPOST_"):
        os.environ.pop(key)

import uvicorn
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server" / "tests"))
from seed_server import DATA, FFMPEG, PASSWORD, PORT, ok
from test_addons import addon_client, make_token
from test_cinematic import transcript
from test_postai import fake_ai, with_key
from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_engine
from urpostcore.deps import COOKIE
from sample_insights import add_history
from urpostcore.models import Series, Broadcast, CalendarEntry, Channel, ContentItem, Delivery, ServerState, now
from urpostcore.scope import Scope

PEOPLE = {"owner": "Jordan Ellis", "producer": "Naomi Taylor", "contributor": "Micah Reed"}
LINES = [
    "There is room at this table for you.",
    "In Luke 14 Jesus invites us to notice the people left outside.",
    "Who might be waiting for someone to make the first move?",
    "An invitation can be as simple as an extra chair.",
    "Listening is one way we make room for each other.",
    "This week invite someone to share a meal with you.",
]


def recording(c, title):
    # A local, timed slide recording with the same words in the attached transcript.
    path = DATA / "reflection.mp4"
    if not path.exists():
        draw = ["scale=1280:720:force_original_aspect_ratio=increase", "crop=1280:720:iw-1280:0",
                "drawbox=c=0x231934@0.56:t=fill",
                "drawtext=text='GRACE CHAPEL    /    SAMPLE REFLECTION':fontcolor=0xffe5ab:fontsize=21:x=(w-tw)/2:y=210"]
        for i, line in enumerate(LINES):
            parts = line.split()
            mid = len(parts) // 2
            for j, part in enumerate((" ".join(parts[:mid]), " ".join(parts[mid:]))):
                draw.append(f"drawtext=text='{part}':fontcolor=white:fontsize=47:x=(w-tw)/2:y={300 + j * 64}:enable='gte(t,{i*6})*lt(t,{i*6+6})'")
        subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(ROOT / "web/public/dawn.svg"),
                        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-vf",
                        "loop=loop=899:size=1:start=0," + ",".join(draw), "-t", "36", "-r", "25",
                        "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-g", "25",
                        "-threads", "2", "-c:a", "aac", "-movflags", "+faststart", str(path)], check=True)
    with path.open("rb") as f:
        media = ok(c.post("/api/library", files={"file": (path.name, f, "video/mp4")}, data={"title": title, "kind": "recording"}))
    transcript(c, media["id"], [dict(start=i*6, end=i*6+5.95, text=text) for i, text in enumerate(LINES)])
    return media["id"]


def seed(c, app):
    ok(c.post("/api/setup", json={"org_name": "Grace Chapel", "slug": "grace", "email": "owner@example.org", "password": PASSWORD}))
    ok(c.post("/api/auth/login", json={"email": "owner@example.org", "password": PASSWORD}))
    ok(c.patch("/api/auth/me", json={"name": PEOPLE["owner"]}))
    ok(c.put("/api/appearance", json={"colour": "custom", "custom": "#60459A", "display_font": "fraunces"}))
    ok(c.put("/api/church", json={"name": "Grace Chapel", "timezone": "America/New_York", "service_name": "Sunday Worship", "service_day": 6,
                                 "service_time": "10:30", "study_name": "Bible Study", "study_day": 2, "study_time": "19:00",
                                 "speaker": "Pastor Morgan", "default_privacy": "unlisted"}))
    for role, name in PEOPLE.items():
        if role != "owner":
            ok(c.post("/api/people", json={"email": f"{role}@example.org", "password": PASSWORD, "role": role, "name": name}))
    dests = []
    for label in ["YouTube · Sample", "Facebook · Sample"]:
        channel = ok(c.post("/api/channels", json={"name": label, "provider": "test"}))
        ok(c.post(f"/api/channels/{channel['id']}/check"))
        dests.append(channel["id"])
    ok(c.post("/api/series", json={"name": "Sunday Worship", "time": "10:30", "weekday": 6, "kind": "service", "privacy": "unlisted", "destinations": dests}))
    media = recording(c, "A Place at the Table · sample slides")
    with_key(c)
    base = now().replace(minute=30, second=0, microsecond=0, hour=15)
    def item(title, body, offset=None, video=None, edit=None, destinations=None):
        x = ok(c.post("/api/content", json={"title": title, "kind": "broadcast" if video else "post", "body": body, "media_id": video}))
        if offset is None:
            return
        ok(c.post(f"/api/content/{x['id']}/revisions/1/approve"))
        e = ok(c.post("/api/calendar", json={"content_id": x["id"], "rev": 1, "destinations": destinations or dests,
                                           "scheduled_at": (base + timedelta(days=abs(offset))).isoformat(), "privacy": "unlisted"}))
        if offset < 0:
            with app.state.session_factory() as db:
                scope = Scope(db, 1)
                entry = scope.get(CalendarEntry, e["id"])
                entry.scheduled_at, entry.status = base + timedelta(days=offset), "published"
                for ch in entry.destinations:
                    scope.add(Delivery(entry_id=entry.id, revision_id=entry.revision_id, channel_id=ch,
                                       status="sent", attempts=1, sent_at=entry.scheduled_at))
                db.commit()
        if edit:
            ok(c.post(f"/api/content/{x['id']}/revisions", json={"body": edit}))

    item("A Place at the Table", "Join us for worship and a reflection on hospitality in Luke 14.", 3, media,
         "There is room at this table for you. Join Pastor Morgan for a reflection on hospitality in Luke 14.")
    item("Midweek invitation", "Who could you invite to share a meal?", 1, destinations=dests[:1])
    item("A moment of gratitude", "Thank you to everyone who made our community meal possible.", 5, destinations=dests[1:])
    item("When we make room", "Watching for the quiet invitation.", -5, media)
    item("Community lunch", "Join us after worship for a shared lunch. Everyone is welcome.")
    item("A reflection on hospitality", "Listening is one way we make room for each other.")


def seed_teaching(c, app):
    """One separate, narrated lesson. Never change a user's existing draft or approval."""
    with app.state.session_factory() as db:
        if db.get(ServerState, "sample_teaching"):
            return
        scope = Scope(db, 1)
        if not scope.one(Channel, Channel.provider == "wordpress"):
            scope.add(Channel(name="Church website · Sample draft", provider="wordpress", status="connected",
                              external_id="https://example.org#1", external_name="Private demo · never delivered"))
        for entry in scope.all(CalendarEntry, CalendarEntry.status == "published"):
            b = scope.one(Broadcast, Broadcast.entry_id == entry.id)
            if b and b.status == "scheduled" and scope.get(ContentItem, entry.content_id).title == "When we make room":
                b.status, b.publish_at, b.started_at = "completed", entry.scheduled_at, entry.scheduled_at
                b.ended_at, b.duration_s = entry.scheduled_at + timedelta(seconds=36), 36
        db.commit()
    if " flite " in subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True).stdout:
        path = DATA / "narrated.mp4"
        cues = []
        for i, line in enumerate(LINES):
            src = DATA / f"spoken{i}.txt"
            src.write_text(line)
            cues.append(f"flite=textfile={src.name}:voice=slt,aresample=48000,apad,atrim=duration=6[s{i}]")
        cues.append("".join(f"[s{i}]" for i in range(len(LINES))) + "concat=n=6:v=0:a=1[a]")
        subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-i", "reflection.mp4", "-filter_complex", ";".join(cues),
                        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart", path.name],
                       check=True, cwd=DATA)
        with path.open("rb") as f:
            mid = ok(c.post("/api/library", files={"file": (path.name, f, "video/mp4")},
                            data={"title": "The extra chair · synthetic narration", "kind": "recording"}))["id"]
        transcript(c, mid, [dict(start=i*6, end=i*6+5.95, text=text) for i, text in enumerate(LINES)])
        cid = ok(c.post("/api/content", json={"title": "The extra chair", "kind": "broadcast",
                     "body": "A practice reflection on Luke 14 with a synthetic reading.", "media_id": mid}))["id"]
        ok(c.post(f"/api/content/{cid}/revisions/1/approve"))
    with app.state.session_factory() as db:
        db.add(ServerState(key="sample_teaching", value={"ready": True}))
        db.commit()


def answer(system, user):
    if "Improve a single image prompt" in system:
        prompt = json.loads(user)["prompt"].strip()
        # Simulate an editable suggestion offline. This file is excluded from the production image.
        detail = "Keep the subject in clear focus with precise edges, visible surface detail and balanced spacing."
        suggestion = prompt + (" " if prompt.endswith((".", "?", "!")) else ". ") + detail
        return {"prompt": suggestion if len(suggestion) <= 600 and detail not in prompt else prompt}
    if "Design three distinctive" in system:
        return {"concepts": [dict(name=font.title(), background="#161d38", ink="#ffffff", accent="#f8d07c", font=font,
                                  body="instrument", align=align, width=78, top=26, size=14, upper=False, shapes=[])
                             for font, align in (("anton", "left"), ("playfair", "center"), ("oswald", "right"))]}
    if "alternatives for a church audience" in system:
        return {"options": ["Make room for another person at your table.", "Who could you invite this week?"]}
    if "selecting exact moments" in system:
        return {"moments": [{"first": 3, "last": 4, "question": 3}, {"first": 0, "last": 1, "question": 0},
                            {"first": 4, "last": 5, "question": 1}]}
    if "For this planning request" in system:
        return {"weeks": [{"title": title, "description": line} for title, line in zip(
            ["The open table", "A wider invitation", "The first move", "An extra chair", "The gift of listening", "A shared meal"], LINES)]}
    return {"titles": ["A Place at the Table", "The Extra Chair"], "description": "A reflection on the invitation in Luke 14.",
            "evidence": [s for s in LINES if s in user], "options": [
                {"label": "Warm", "hook": LINES[0], "text": LINES[0] + " Join us as we reflect on hospitality."},
                {"label": "Short", "hook": LINES[2], "text": LINES[2] + " Take time to listen this week."}],
            "text": LINES[4], "versions": {"facebook": LINES[0], "instagram": LINES[2], "youtube": LINES[3]},
            "hashtags": ["#GraceChapel", "#Hospitality"], "hooks": LINES[:2]}


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    marker = DATA / ".urpost-sample"
    if any(DATA.iterdir()) and not marker.is_file():
        raise SystemExit("Use a new empty sample directory.")
    marker.touch()
    settings = Settings(_env_file=None, data_dir=DATA, publisher=False, backup_every_h=0, port=PORT, environment="demo")
    if "--preview" in sys.argv:
        # Keep assets referenced by open tabs available across preview rebuilds.
        shutil.copytree(settings.web_root, DATA / "site", dirs_exist_ok=True)
        settings.web_dir = DATA / "site"
    fresh = not settings.db_path.exists()
    app = create_app(settings, engine=make_engine(settings))
    fake_ai(app, answer)
    sessions = {}
    with TestClient(app) as c:
        if fresh:
            seed(c, app)
        for role in PEOPLE:
            ok(c.post("/api/auth/login", json={"email": role + "@example.org", "password": PASSWORD}))
            sessions[role] = c.cookies[COOKIE]

        c.cookies.set(COOKIE, sessions["owner"], domain="testserver.local", path="/")
        seed_teaching(c, app)
        with app.state.session_factory() as db:
            if not db.get(ServerState, "sample_history"):
                sc = Scope(db, 1)
                add_history(sc, sc.get(Series, 1), sc.get(Channel, 1), sc.get(ContentItem, 1).media_id)
                db.add(ServerState(key="sample_history", value={"fictional": True}))
                db.commit()
        token_path = DATA / "demo-clip.key"
        if not token_path.is_file():
            token_path.write_text(make_token(c, scopes=["jobs.work", "media.read", "media.attach", "drafts.create"],
                                             kinds=("clip",), name="Local preview clips")["token"])
            token_path.chmod(0o600)
    sys.path.insert(0, str(ROOT / "addons" / "clips"))
    from clips_addon import work_once
    worker = addon_client(app, token_path.read_text())
    render_lock = threading.Lock()

    def render():
        with render_lock:
            work_once(worker)

    def offline(event, args):
        if event in {"socket.connect", "socket.getaddrinfo"}:
            raise OSError("Sample workspace is offline")
    sys.addaudithook(offline)

    from starlette.middleware.base import BaseHTTPMiddleware

    async def sample_only(request, call_next):
        path = request.url.path
        if path.startswith("/_demo/"):
            role = path.split("/")[-1]
            response = RedirectResponse("/", status_code=303)
            response.set_cookie(COOKIE, sessions.get(role, sessions["owner"]), httponly=True, samesite="lax")
            return response
        if path in {"/", "/index.html"}:
            script = "<script>window.__URPOST_DEMO__=true;try{localStorage.setItem('getstarted-hidden:1','1')}catch{}</script>"
            html = (settings.web_root / "index.html").read_text().replace("</head>", script + "</head>")
            response = HTMLResponse(html, headers={"Cache-Control": "no-store"})
            if request.cookies.get(COOKIE) not in sessions.values():
                response.set_cookie(COOKIE, sessions["owner"], httponly=True, samesite="lax")
            return response
        if path.startswith("/api/studio/images") and request.method not in ("GET", "HEAD") and not (
                path == "/api/studio/images/enhance" and request.method == "POST"):
            return JSONResponse({"detail": "The demo can suggest wording only."}, status_code=403)
        if path.startswith(("/api/connect", "/api/share/", "/api/oauth", "/api/offsite")) or (
                request.method not in ("GET", "HEAD") and path.startswith(("/api/auth/", "/api/people", "/api/channels", "/api/addon", "/api/streambox",
                "/api/broadcasts", "/api/ask/ai", "/api/images", "/api/alerts/", "/api/backups", "/api/live", "/api/setup"))):
            return JSONResponse({"detail": "Disabled in this private demo. No external accounts or messages."}, status_code=403)
        response = await call_next(request)
        if request.method == "POST" and path.endswith(("/render", "/clip")) and response.status_code < 300:
            threading.Thread(target=render, daemon=True).start()
        return response

    print("Sample ready", flush=True)
    uvicorn.run(BaseHTTPMiddleware(app, dispatch=sample_only), host="0.0.0.0" if "--preview" in sys.argv else "127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
