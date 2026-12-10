"""Cinematic Bible study add-on: re-makes a recorded study (or another service) as a calm motion-graphics video.

Takes the job kind `cinematic`, queued by core when a person taps "Make the cinematic version" on a service, or by itself
for the service types the church chose (Settings › Cinematic Bible study). For each job it:

  1. downloads the recording and the transcript core names (word times are required: they are what keeps every verse
     on screen exactly while it is read),
  2. asks the church's own AI (the key saved under AI drafts) to pick what is worth showing: scripture, a few key lines,
     study notes, the parts of the teaching. The AI only copies quotes; code finds each quote in the timed words, checks
     it (verbatim, short, a real verse) and decides when and where it shows. Without an AI key it shows only the
     scripture it hears named or quoted,
  3. checks the timing (nothing shows before it is said or leaves before it is finished) and renders 1280x720 H.264/AAC
     with the original sound, in the church's brand kit colours,
  4. hands the video back. Core makes it a new draft revision of the service; an Admin approves it before it can air.
     It never approves anything.

  URPOST_URL=https://core.example URPOST_ADDON_TOKEN=upa_... python cinematic_addon.py

Give a hand-made key the scopes jobs.work, media.read, media.attach and drafts.create and the kind `cinematic`. Run from
core's compose.yaml it needs no key by hand: Settings › Add-ons › Cinematic Bible study › Turn on writes one.
Needs ffmpeg and ffprobe, numpy and Pillow, and the assets fetch_assets.sh downloads (fonts, the public-domain KJV)."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "engine"))
sys.path.insert(0, str(HERE.parent / "drafts"))  # the AI providers are the AI drafts add-on's (copied in by the Dockerfile)

import editorial  # noqa: E402
import pipeline  # noqa: E402
import proofread_ai  # noqa: E402
import render  # noqa: E402

KIND = "cinematic"
PROOFREAD = "proofread"  # the transcript check before the video (proofread_ai.py)
PIECE = 8 * 2**20  # core's upload pieces are at most 8 MB; a tunnel in front of it caps one request near 100 MB

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["parts", "key_lines", "notes", "scriptures", "lesson"],
    "properties": {
        "parts": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["title", "quote"],
                                             "properties": {"title": {"type": "string"}, "quote": {"type": "string"}}}},
        "key_lines": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["quote"],
                                                 "properties": {"quote": {"type": "string"}}}},
        "notes": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["text", "quote"],
                                             "properties": {"text": {"type": "string"}, "quote": {"type": "string"}}}},
        "scriptures": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["ref", "quote"],
                                                  "properties": {"ref": {"type": "string"}, "quote": {"type": "string"}}}},
        "lesson": {"type": "object", "additionalProperties": False, "required": ["title", "subtitle", "quote"],
                   "properties": {"title": {"type": "string"}, "subtitle": {"type": "string"}, "quote": {"type": "string"}}},
    },
}
SYSTEM = ("You are a careful editor for a church's video team. You choose short moments from a teaching for the screen. "
          "You answer only with JSON to the given schema, and every quote is copied exactly from the transcript.")


class CinematicError(Exception):
    def __init__(self, message: str, retry: bool = True) -> None:
        super().__init__(message)
        self.retry = retry


class Canceled(Exception):
    """Core no longer knows this job as ours (turned off, or replaced): stop and leave nothing behind."""


# ---- What the screen says ---------------------------------------------------------------------------------------
def meta_for(look: dict, logo: Path | None) -> dict:
    """The plan's fixed words and look, from what core put in the job. The title's last word is the gold italic accent."""
    title = " ".join((look.get("title") or "Bible study").split())
    title = re.sub(r"\s*·\s*[A-Z][a-z]{2} \d{1,2}, \d{4}$", "", title)  # "Tuesday study · Dec 1, 2026": the date is in the bug
    words = title.split()
    head, accent = (" ".join(words[:-1]), words[-1]) if len(words) > 1 else (title, "")
    org, series = look.get("org") or "", look.get("series") or ""
    kind = {"study": "Bible study", "service": "Service", "special": "Special service"}.get(look.get("kind") or "", "")
    return {
        "style": "v2", "season": "ordinary", "translation": "KJV",
        "theme": {**(look.get("theme") or {}), "glow": (look.get("theme") or {}).get("hero", "#3F78A8")},
        "fonts": {"display": "NotoSerif", "display_italic": "NotoSerif-Italic", "body": "Inter"},
        "title_weight": 500, "title_size": 84, "glow": 0.6,
        "eyebrow": series or kind or org, "title": head, "title_accent": accent, "subtitle": " ", "org": org,
        "bug": "  ·  ".join(x for x in (org, series or kind) if x) or org,
        "speaker": look.get("speaker") or "", "speaker_role": org, "emblem": series or org,
        "outro_lines": look.get("outro_lines") or [], "intro": 7.5, "outro": 5.0,
        "misheard": look.get("misheard") or {},
        # how it looks (Settings › Cinematic Bible study, Nov 30, 2026); a job queued before these existed gets the defaults
        "intro_mode": (look.get("screen") or {}).get("intro") or "auto", "intro_s": (look.get("screen") or {}).get("intro_s"),
        "title_after_intro": bool((look.get("screen") or {}).get("title_after_intro")),
        "centre_label": (look.get("screen") or {}).get("centre_label") or "title",
        **({"logo": str(logo)} if logo else {}),
    }


def ai_picks(writer, doc: dict, look: dict, brand_block: str) -> dict:  # noqa: ANN001
    prompt = editorial.prompt_for(doc, look.get("org") or "the church", brand_block)
    text = writer.write(SYSTEM, prompt, SCHEMA)
    try:
        picks = json.loads(text)
    except ValueError as e:
        raise CinematicError("The AI's answer wasn't JSON") from e
    if not isinstance(picks, dict):
        raise CinematicError("The AI's answer wasn't the expected shape")
    lesson = picks.get("lesson") if isinstance(picks.get("lesson"), dict) else {}
    picks = {k: [x for x in picks.get(k) or [] if isinstance(x, dict)] for k in ("parts", "key_lines", "notes", "scriptures")}
    picks["lesson"] = {k: str(lesson.get(k) or "") for k in ("title", "subtitle", "quote")}
    picks["model"] = getattr(writer, "name", "")
    return picks


def has_words(doc: dict) -> bool:
    segs = [s for s in doc.get("segments") or [] if s.get("text")]
    return bool(segs) and sum(1 for s in segs if s.get("words")) >= 0.8 * len(segs)


# ---- Talking to core ----------------------------------------------------------------------------------------------
class Status:
    """What the add-on is doing, sent with every heartbeat so the app can say it in plain words."""

    def __init__(self) -> None:
        self.stage, self.progress = "Starting", 0.0
        self.worker = os.environ.get("URPOST_WORKER_NAME") or socket.gethostname()
        self.gone = False

    def set(self, stage: str, progress: float | None = None) -> None:
        self.stage = stage
        if progress is not None:
            self.progress = max(0.0, min(1.0, progress))
        print(f"[cinematic] {stage}" + (f" ({self.progress:.0%})" if progress is not None else ""), flush=True)


def _download(client: httpx.Client, media_id: int, dest: Path, st: Status, share: float) -> None:
    """Fetches a library file, carrying on from where it stopped after a dropped connection (Range), 6 tries."""
    have, tries = 0, 0
    while True:
        try:
            headers = {"Range": f"bytes={have}-"} if have else {}
            with client.stream("GET", f"/api/addon/media/{media_id}/file", headers=headers, timeout=120) as r:
                if r.status_code == 409:
                    raise CinematicError("The recording is on the NAS and is being brought back; this will try again")
                r.raise_for_status()
                total = int(r.headers.get("content-range", "/0").split("/")[-1] or 0) or int(r.headers.get("content-length") or 0) + have
                with dest.open("ab" if have else "wb") as f:
                    for chunk in r.iter_bytes(1 << 20):
                        f.write(chunk)
                        have += len(chunk)
                        if total:
                            st.set(f"Downloading the recording ({have / 2**20:.0f} of {total / 2**20:.0f} MB)", share * have / total)
            return
        except httpx.HTTPError:
            tries += 1
            if tries >= 6:
                raise
            time.sleep(min(30, 2 ** tries))


def _attach(client: httpx.Client, parent: int, path: Path, name: str, kind: str, title: str, mime: str) -> dict:
    size = path.stat().st_size
    if size <= PIECE:
        return client.post(f"/api/addon/media/{parent}/derived", params={"filename": name, "kind": kind, "title": title[:300]},
                           content=path.read_bytes(), headers={"content-type": mime}, timeout=300).raise_for_status().json()
    up = client.post(f"/api/addon/media/{parent}/derived/uploads", timeout=60,
                     json={"filename": name, "size": size, "kind": kind, "title": title[:300], "content_type": mime}).raise_for_status().json()
    url, offset, failures = f"/api/addon/uploads/{up['id']}", 0, 0
    with path.open("rb") as f:
        for _ in range(4):  # a finish that finds pieces missing sends what core lacks and finishes again
            while offset < size:
                f.seek(offset)
                try:
                    r = client.put(url, params={"offset": offset}, content=f.read(PIECE), timeout=300)
                    if r.status_code == 409:  # core has a different amount: believe core
                        offset = r.json()["detail"]["received"]
                        continue
                    r.raise_for_status()
                    offset, failures = r.json()["received"], 0
                except httpx.HTTPError:
                    failures += 1
                    if failures > 8:
                        raise
                    time.sleep(min(30, 2 ** failures))
                    try:
                        offset = client.get(url, timeout=30).raise_for_status().json()["received"]
                    except httpx.HTTPError:
                        pass
            r = client.post(f"{url}/finish", timeout=120)
            if r.status_code != 409:
                return r.raise_for_status().json()
            detail = r.json().get("detail")
            offset = detail.get("received", 0) if isinstance(detail, dict) else 0
            time.sleep(1)
        return r.raise_for_status().json()


def plain_error(e: BaseException) -> str:
    """What a person reads on the service page when a try fails: what went wrong in words, not an HTTP library's text
    (which ends with a link to Mozilla's docs)."""
    if isinstance(e, httpx.HTTPStatusError):
        d = None
        try:
            d = e.response.json().get("detail")
        except ValueError:
            pass
        why = d.get("message") if isinstance(d, dict) else d if isinstance(d, str) else ""
        path = e.request.url.path
        what = "the finished video" if "/uploads" in path or "/derived" in path else "the video's hand-back" if "cinematic-video" in path \
            else "the recording" if "/file" in path else "a request"
        return f"urPost turned down {what} ({e.response.status_code}{': ' + why if why else ''}). Try again; if it happens again, tell your admin."
    if isinstance(e, httpx.TimeoutException):
        return "urPost took too long to answer. Try again."
    if isinstance(e, httpx.HTTPError):
        return "Couldn't reach urPost from the cinematic add-on. Try again in a few minutes."
    return f"{type(e).__name__}: {e}"


def _writer(client: httpx.Client, writer_for):  # noqa: ANN001
    settings = client.get("/api/addon/settings").raise_for_status().json().get("settings") or {}
    import drafts_addon

    if not drafts_addon.ready(settings):
        return None
    return (writer_for or drafts_addon.make_writer)(settings)


# ---- One job ---------------------------------------------------------------------------------------------------
DL_END, PICK_END, RENDER_END = 0.08, 0.14, 0.94


def handle(client: httpx.Client, job: dict, work: Path, writer_for=None, workers: int | None = None) -> dict:  # noqa: ANN001
    st = Status()
    stop = threading.Event()

    def keep_alive() -> None:  # its own connection, so a long upload or render never starves the heartbeat
        own = not hasattr(client, "app")  # under test the client is core itself, in this process
        beat = httpx.Client(base_url=str(client.base_url), headers=dict(client.headers), timeout=20) if own else client
        try:
            while not stop.wait(15):
                try:
                    r = beat.post(f"/api/addon/jobs/{job['id']}/heartbeat", json={"progress": st.progress, "stage": st.stage, "worker": st.worker})
                    if r.status_code == 409:
                        st.gone = True
                except httpx.HTTPError as e:
                    print(f"[cinematic] heartbeat for job {job['id']} failed: {e}", flush=True)
        finally:
            if own:
                beat.close()

    threading.Thread(target=keep_alive, daemon=True).start()
    try:
        return _run(client, job, work, st, writer_for, workers)
    finally:
        stop.set()


def _run(client: httpx.Client, job: dict, work: Path, st: Status, writer_for, workers: int | None) -> dict:  # noqa: ANN001
    p, rec = job.get("payload") or {}, job["subject"]["media_id"]
    look = p.get("look") or {}
    doc = client.get(f"/api/addon/media/{p['transcript_id']}/file").raise_for_status().json()
    if not has_words(doc):
        raise CinematicError("This transcript has no word timings. Transcribe the recording again with the current Transcripts add-on.", retry=False)
    src = work / "recording"
    _download(client, rec, src, st, DL_END)
    logo = None
    if look.get("logo_media_id"):
        try:
            raw = work / "logo.src"
            _download(client, int(look["logo_media_id"]), raw, Status(), 0)
            from PIL import Image

            logo = work / "logo.png"
            Image.open(raw).convert("RGBA").save(logo)
        except Exception as e:  # noqa: BLE001  a missing logo never stops the video
            print(f"[cinematic] logo skipped: {e}", flush=True)
            logo = None
    meta = meta_for(look, logo)
    st.set("Choosing what to show (scripture, key lines, notes)", DL_END)
    writer = _writer(client, writer_for)
    if writer is not None:
        brand = ""
        try:
            brand = client.get("/api/addon/brand").raise_for_status().json().get("block") or ""
        except httpx.HTTPError:
            pass
        try:
            meta["editorial"] = ai_picks(writer, doc, look, brand)
        except Exception as e:  # noqa: BLE001  the drafts add-on's AIError carries retry; anything else may be passing
            raise CinematicError(f"AI: {e}", retry=getattr(e, "retry", True)) from e
    if st.gone:
        raise Canceled()
    tr = work / "transcript.json"
    tr.write_text(json.dumps(doc, ensure_ascii=False))
    st.set("Drawing the video", PICK_END)

    def progress(done: int, total: int) -> None:
        st.set(f"Drawing the video, part {done} of {total}", PICK_END + (RENDER_END - PICK_END) * done / total)
        if st.gone:
            raise Canceled()

    try:
        man = pipeline.run(src, work / "out", meta, tr, require_words=True, on_progress=progress,
                           workers=workers or int(os.environ.get("URPOST_CINEMATIC_WORKERS") or os.cpu_count() or 1))
    except pipeline.SyncError as e:
        raise CinematicError(f"The timing check failed, so nothing was drawn: {'; '.join(e.args[0]['problems'][:3])}", retry=False) from e
    out = work / "out" / "cinematic.mp4"
    poster = work / "out" / "poster.jpg"
    import subprocess

    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "5.5", "-i", str(out), "-frames:v", "1", "-q:v", "3", str(poster)], check=False, timeout=120)
    st.set("Sending the video back", RENDER_END)
    stem = re.sub(r"[^a-z0-9]+", "-", (look.get("title") or "service").lower()).strip("-")[:60] or "service"
    title = f"Cinematic · {look.get('title') or 'service'}"
    made = _attach(client, rec, out, f"cinematic-{stem}.mp4", "recording", title, "video/mp4")
    cover = _attach(client, rec, poster, f"cinematic-{stem}-poster.jpg", "image", f"Cover · {title}", "image/jpeg") if poster.exists() else None
    report = {"version": man["version"], "shown": man["shown"], "dropped": [list(d) for d in man["dropped"]][:60], "sync": man["sync"],
              "model": man["model"], "plan_sha256": man["plan_sha256"], "seconds": man["render"]["video_s"], "intro": man["intro"], "title": man["title"]}
    r = client.post(f"/api/addon/jobs/{job['id']}/cinematic-video", json={"media_id": made["id"], "poster_id": cover["id"] if cover else None, "report": report})
    if r.status_code == 409:
        raise Canceled()
    rev = r.raise_for_status().json()
    return {"media_id": made["id"], "content_id": rev["content_id"], "rev": rev["rev"], "shown": man["shown"], "sync_ok": man["sync"]["ok"],
            "render_s": man["render"]["render_s"], "ai": bool(man["model"])}


def proofread(client: httpx.Client, job: dict, writer_for=None) -> dict:  # noqa: ANN001
    """The transcript check: the AI's suggestions go back as they are; core keeps only what it finds in the transcript
    and adds the speech tool's own doubts. Without an AI key there are no suggestions, only those doubts."""
    p = job.get("payload") or {}
    doc = client.get(f"/api/addon/media/{job['subject']['transcript_id']}/file").raise_for_status().json()
    writer = _writer(client, writer_for)
    if writer is None:
        return {"items": [], "model": "", "parts": 0}

    def part(k: int, n: int) -> None:
        client.post(f"/api/addon/jobs/{job['id']}/heartbeat", json={"progress": (k - 1) / n, "stage": f"Reading the transcript, part {k} of {n}"})

    try:
        return proofread_ai.check(writer, doc, p.get("context") or {}, p.get("dictionary") or {}, part)
    except Exception as e:  # noqa: BLE001  the drafts add-on's AIError carries retry
        raise CinematicError(f"AI: {e}", retry=getattr(e, "retry", True)) from e


def work_once(client: httpx.Client, writer_for=None, workers: int | None = None) -> bool:  # noqa: ANN001
    """Takes at most one job. Returns whether there was one."""
    job = client.post("/api/addon/jobs/lease", json={"kinds": [KIND, PROOFREAD]}).raise_for_status().json()["job"]
    if not job:
        return False
    if job["kind"] == PROOFREAD:
        print(f"[cinematic] job {job['id']}: checking transcript {job['subject'].get('transcript_id')}", flush=True)
        try:
            result = proofread(client, job, writer_for)
        except CinematicError as e:
            client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": str(e)[:900], "retry": e.retry})
        except Exception as e:  # noqa: BLE001
            client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": plain_error(e)[:300]})
        else:
            client.post(f"/api/addon/jobs/{job['id']}/complete", json={"result": result}).raise_for_status()
        return True
    print(f"[cinematic] job {job['id']} (try {job.get('attempts')}): service {job['subject'].get('content_id')}", flush=True)
    with tempfile.TemporaryDirectory(prefix="urpost-cinematic-", dir=os.environ.get("URPOST_CINEMATIC_TMP") or None) as tmp:
        try:
            result = handle(client, job, Path(tmp), writer_for, workers)
        except Canceled:
            print(f"[cinematic] job {job['id']}: no longer ours, stopped", flush=True)
            return True
        except CinematicError as e:
            print(f"[cinematic] job {job['id']} failed: {e}", flush=True)
            client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": str(e)[:900], "retry": e.retry})
        except Exception as e:  # noqa: BLE001  report it; core decides whether to retry
            print(f"[cinematic] job {job['id']} failed: {type(e).__name__}: {e}", flush=True)
            client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": plain_error(e)[:300]})
        else:
            print(f"[cinematic] job {job['id']} done: {result}", flush=True)
            client.post(f"/api/addon/jobs/{job['id']}/complete", json={"result": result}).raise_for_status()
    return True


def current_token() -> str:
    """The key from the environment, or else from the file core writes when a person turns this add-on on."""
    if os.environ.get("URPOST_ADDON_TOKEN"):
        return os.environ["URPOST_ADDON_TOKEN"]
    try:
        return Path(os.environ.get("URPOST_ADDON_TOKEN_FILE", "/key/token")).read_text().strip()
    except OSError:
        return ""


def main() -> None:
    if not (render.FONTS / "Inter.ttf").exists():
        print(f"[cinematic] fonts missing in {render.FONTS}: run fetch_assets.sh", flush=True)
    client, token = None, ""
    while True:
        latest = current_token()
        if not latest:  # not turned on yet (or turned off): wait quietly
            time.sleep(10)
            continue
        if client is None or latest != token:
            token = latest
            client = httpx.Client(base_url=os.environ.get("URPOST_URL", "http://core:8200"), headers={"Authorization": f"Bearer {token}"}, timeout=60)
        try:
            busy = work_once(client)
        except httpx.HTTPError:
            busy = False  # core is restarting or unreachable, or the key was turned off; try again shortly
        if not busy:
            time.sleep(float(os.environ.get("URPOST_POLL_S", "10")))


if __name__ == "__main__":
    shutil.which("ffmpeg") or print("[cinematic] ffmpeg is not on the PATH", flush=True)
    main()
