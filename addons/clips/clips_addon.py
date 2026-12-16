"""Clips add-on: cuts a clip post's moment out of its recording as a short video.

Takes the job kind `clip` (queued when someone taps "Make the video" on a clip draft). It downloads the
recording through the core API, cuts the moment, frames it (vertical 9:16, square, or landscape with bars),
burns in captions from the recording's transcript when asked, and hands the video back. Core then gives the
post a new draft revision carrying that video, which a person approves like any other. It never approves.

  URPOST_URL=https://core.example URPOST_ADDON_TOKEN=upa_... python clips_addon.py

Give its key the scopes jobs.work, media.read, media.attach and drafts.create, and the kind `clip`. Run from
core's compose.yaml it needs no key by hand: Add-ons › Clips › Turn on writes one to URPOST_ADDON_TOKEN_FILE.
Needs ffmpeg (with libass for captions) and ffprobe on the PATH.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import httpx

KIND = "clip"
FRAMES = {
    "vertical": ("crop='min(iw,ih*9/16)':'min(ih,iw*16/9)',scale=1080:1920,setsar=1", (1080, 1920)),
    "square": ("crop='min(iw,ih)':'min(iw,ih)',scale=1080:1080,setsar=1", (1080, 1080)),
    "landscape": ("scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1", (1920, 1080)),
}


class ClipError(Exception):
    def __init__(self, message: str, retry: bool = True) -> None:
        super().__init__(message)
        self.retry = retry


class Canceled(Exception):
    """A newer cut replaced this one, or the add-on was turned off: stop and leave no video behind."""


def clock(s: float) -> str:
    s = int(max(0, s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def cues_between(segments: list[dict], start: float, end: float, max_chars: int = 42) -> list[tuple[float, float, str]]:
    """Caption lines for the clip, in the clip's own time. Long segments are split into short lines that
    share the segment's time evenly, so a phone screen never shows a paragraph."""
    out: list[tuple[float, float, str]] = []
    for s in segments:
        a, b, text = float(s.get("start", 0)), float(s.get("end", 0)), " ".join(str(s.get("text", "")).split())
        if not text or b <= start or a >= end:
            continue
        lines, line = [], ""
        for w in text.split():
            if line and len(line) + 1 + len(w) > max_chars:
                lines.append(line)
                line = w
            else:
                line = f"{line} {w}".strip()
        lines.append(line)
        step = (b - a) / len(lines)
        for i, ln in enumerate(lines):
            la, lb = a + i * step, a + (i + 1) * step
            if lb <= start or la >= end:
                continue
            out.append((max(0.0, la - start), min(end, lb) - start, ln))
    return out


def srt(cues: list[tuple[float, float, str]]) -> str:
    def ts(t: float) -> str:
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d},{ms % 1000:03d}"

    return "".join(f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(cues, 1))


def has_video(ffprobe: str, path: Path) -> bool:
    try:
        out = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-of", "json", str(path)],
                             capture_output=True, text=True, timeout=60, check=True).stdout
    except (subprocess.SubprocessError, OSError) as e:
        raise ClipError("ffprobe couldn't read the recording", retry=False) from e
    return any(s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1
               for s in json.loads(out or "{}").get("streams", []))


def study_emblem(directory: Path) -> str:
    """Draw an open book and light in native portrait coordinates, with a gentle entrance."""
    book = ("m 0 36 b 27 32 59 36 84 56 l 84 112 b 64 95 31 88 0 91 "
            "m 90 56 b 116 36 148 32 174 36 l 174 91 b 142 88 111 95 90 112 "
            "m 84 0 l 90 0 90 18 105 18 105 24 90 24 90 44 84 44 84 24 69 24 69 18 84 18")
    doc = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Book,DejaVu Sans,20,&H0088CDF4,&H0088CDF4,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    (directory / "book.ass").write_text(doc + r"Dialogue: 0,0:00:00.00,0:03:01.00,Book,,0,0,0,,{\move(453,393,453,356,0,1200)\fad(420,0)\p1}" + book + "\n", encoding="utf-8")
    return "ass=book.ass"


def lettering(directory: Path, brand: str, study: bool) -> list[str]:
    """Keep editable wording out of the filter expression and disable drawtext expansions."""
    lines = []
    def line(name, text, y, size, colour, font="DejaVuSans"):
        value = " ".join(text.split())
        (directory / f"{name}.txt").write_text(value, encoding="utf-8")
        lines.append(f"drawtext=fontfile=/usr/share/fonts/truetype/dejavu/{font}.ttf:textfile={name}.txt:"
                     f"expansion=none:fontcolor={colour}:fontsize={min(size, 900 // max(1, len(value)))}:"
                     f"x=(w-text_w)/2:y={y}:shadowcolor=black@0.6:shadowy=2")
    if brand:
        if brand.lower().endswith(" broadcast"):
            line("name", brand[:-10].strip().upper(), 164, 55, "0xFFF4D8", "DejaVuSerif-Bold")
            line("label", "B R O A D C A S T", 244, 28, "0xF4CD88", "DejaVuSans-Bold")
        else:
            line("name", brand, 186, 48, "0xFFF4D8", "DejaVuSerif-Bold")
    if study:
        lines.append(study_emblem(directory))
        line("bible", "Bible", 510, 154, "0xFFF4D8", "DejaVuSerif")
        line("study", "S T U D Y", 695, 66, "0xF4CD88", "DejaVuSans-Bold")
    return lines


def ffmpeg_args(src: Path, out: Path, start: float, end: float, fmt: str, captions: bool, video: bool,
                pan: float = 0.5, study: bool = False, brand: str = "") -> list[str]:
    frame, (w, h) = FRAMES.get(fmt, FRAMES["vertical"])
    if fmt == "vertical":
        frame = frame.replace(",scale=", f":x=(iw-ow)*{min(1.0, max(0.0, pan)):.6f}:y=(ih-oh)/2,scale=")
    length = end - start
    subs = []
    if captions:
        size, margin = (13, 70) if fmt == "vertical" else (16, 28)
        style = (f"FontName=DejaVu Sans,FontSize={size},Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H99000000,"
                 f"BorderStyle=3,Outline=3,Shadow=0,Alignment=2,MarginV={margin},MarginL=30,MarginR=30")
        subs = [f"subtitles=clip.srt:force_style='{style}'"]
    if fmt == "vertical":
        subs = lettering(out.parent, brand, study) + subs
    if study and fmt == "vertical":
        # A moving field of light with a live voice trace. Use the exact audio interval from the original.
        bg = (f"gradients=s=540x960:r=30:d={length:.2f}:type=radial:x0=120:y0=320:x1=500:y1=905:"
              "c0=0x77523E:c1=0x213950:c2=0x090F24:nb_colors=3:speed=0.002:seed=7")
        graph = ("[0:v]scale=1080:1920,setsar=1[sky];"
                 "[1:a]aformat=channel_layouts=mono,showwaves=s=792x136:mode=cline:rate=30:scale=sqrt:draw=full:"
                 "colors=0xF6CB84,format=rgba[voice];"
                 "[sky][voice]overlay=x=144:y=890:eof_action=pass," + ",".join(subs) + "[portrait]")
        args = ["-f", "lavfi", "-i", bg, "-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", str(src),
                "-filter_complex", graph, "-map", "[portrait]", "-map", "1:a:0", "-shortest"]
    elif video:
        args = ["-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", str(src), "-vf", ",".join([frame, *subs])]
    else:  # sound only: the captions on the church's navy
        args = ["-f", "lavfi", "-i", f"color=c=0x15213f:s={w}x{h}:r=30", "-ss", f"{start:.2f}", "-t", f"{length:.2f}",
                "-i", str(src), "-map", "0:v", "-map", "1:a", "-shortest", "-vf", ",".join(subs) or "null"]
    return ["-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-movflags", "+faststart", "-progress", "pipe:1", str(out)]


def render(ffmpeg: str, args: list[str], length: float, cwd: Path, beat) -> None:
    """Runs ffmpeg, reporting progress through ``beat`` (which raises Canceled when the job was replaced)."""
    p = subprocess.Popen([ffmpeg, *args], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    errs: list[str] = []
    t = threading.Thread(target=lambda: errs.extend(p.stderr), daemon=True)  # type: ignore[arg-type]
    t.start()
    last = 0.0
    try:
        for line in p.stdout:  # type: ignore[union-attr]
            if line.startswith("out_time_us=") and time.monotonic() - last > 5:
                last = time.monotonic()
                try:
                    beat(min(0.95, int(line.split("=", 1)[1]) / 1e6 / length))
                except ValueError:
                    pass
        rc = p.wait()
    except BaseException:
        p.kill()
        p.wait()
        raise
    t.join(5)
    if rc != 0:
        raise ClipError("ffmpeg couldn't make the clip: " + (" ".join(errs[-3:]).strip()[:300] or f"exit {rc}"))


def _transcript(client: httpx.Client, recording_id: int) -> list[dict]:
    kids = client.get(f"/api/addon/media/{recording_id}/derived").raise_for_status().json()
    doc = next((k["id"] for k in reversed(kids) if k["filename"] == "transcript.json"), None)
    if not doc:
        return []
    return client.get(f"/api/addon/media/{doc}/file").raise_for_status().json().get("segments", [])


PIECE = 8 * 2**20  # core's upload pieces are at most 8 MB; a tunnel in front of it caps one request near 100 MB
ONE_REQUEST_MAX = PIECE


def _attach(client: httpx.Client, parent: int, path: Path, name: str, kind: str, title: str, mime: str) -> dict:
    size = path.stat().st_size
    if size <= ONE_REQUEST_MAX:
        with path.open("rb") as f:
            return client.post(f"/api/addon/media/{parent}/derived", params={"filename": name, "kind": kind, "title": title[:300]},
                               content=f.read(), headers={"content-type": mime}, timeout=300).raise_for_status().json()
    return _attach_in_pieces(client, parent, path, name, kind, title, mime, size)


def _attach_in_pieces(client: httpx.Client, parent: int, path: Path, name: str, kind: str, title: str, mime: str, size: int) -> dict:
    """Sends a big file piece by piece. After any failure it asks core where it stopped and carries on from there."""
    up = client.post(f"/api/addon/media/{parent}/derived/uploads", timeout=60,
                     json={"filename": name, "size": size, "kind": kind, "title": title[:300], "content_type": mime}).raise_for_status().json()
    url, offset, failures = f"/api/addon/uploads/{up['id']}", 0, 0
    with path.open("rb") as f:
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
    return client.post(f"{url}/finish", timeout=120).raise_for_status().json()


def handle(client: httpx.Client, job: dict, workdir: Path, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe") -> dict:
    p, rec_id = job.get("payload") or {}, job["subject"]["recording_id"]
    start, end = float(p["start"]), float(p["end"])
    fmt = p.get("format") if p.get("format") in FRAMES else "vertical"

    def beat(progress: float | None = None) -> None:
        r = client.post(f"/api/addon/jobs/{job['id']}/heartbeat", json={"progress": progress})
        if r.status_code == 409:
            raise Canceled()
        r.raise_for_status()

    src = workdir / "recording"
    with client.stream("GET", f"/api/addon/media/{rec_id}/file") as r:
        r.raise_for_status()
        with src.open("wb") as f:
            for i, chunk in enumerate(r.iter_bytes(1 << 20)):
                f.write(chunk)
                if i % 64 == 63:
                    beat()
    beat(0.05)
    cues = cues_between(_transcript(client, rec_id), start, end) if p.get("captions", True) else []
    if cues:
        (workdir / "clip.srt").write_text(srt(cues), encoding="utf-8")
    out = workdir / "clip.mp4"
    render(ffmpeg, ffmpeg_args(src, out, start, end, fmt, bool(cues), has_video(ffprobe, src),
                               pan=float(p.get("pan", 0.5)), study=p.get("style") == "study",
                               brand=p.get("broadcast_name", "")), end - start, workdir, beat)
    poster = workdir / "poster.jpg"
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-ss", f"{min(1.0, (end - start) / 2):.2f}",
                    "-i", str(out), "-frames:v", "1", "-q:v", "3", str(poster)], cwd=workdir, timeout=120, check=False)
    beat(0.97)
    stem = f"clip-{clock(start).replace(':', '.')}-{fmt}"
    title = f"Clip {clock(start)}–{clock(end)}" + (f" · {p['title']}" if p.get("title") else "")
    made = _attach(client, rec_id, out, f"{stem}.mp4", "clip", title, "video/mp4")
    cover = _attach(client, rec_id, poster, f"{stem}-poster.jpg", "image", f"Cover · {title}", "image/jpeg") if poster.exists() else None
    r = client.post(f"/api/addon/jobs/{job['id']}/clip-video", json={"media_id": made["id"], "poster_id": cover["id"] if cover else None})
    if r.status_code == 409:
        raise Canceled()
    rev = r.raise_for_status().json()
    return {"media_id": made["id"], "content_id": rev["content_id"], "rev": rev["rev"], "format": fmt,
            "seconds": round(end - start, 2), "captions": bool(cues)}


def work_once(client: httpx.Client, ffmpeg: str | None = None, ffprobe: str | None = None) -> bool:
    """Takes at most one job. Returns whether there was one."""
    job = client.post("/api/addon/jobs/lease", json={"kinds": [KIND]}).raise_for_status().json()["job"]
    if not job:
        return False
    ffmpeg, ffprobe = ffmpeg or shutil.which("ffmpeg") or "ffmpeg", ffprobe or shutil.which("ffprobe") or "ffprobe"
    with tempfile.TemporaryDirectory(prefix="urpost-clip-") as tmp:
        try:
            result = handle(client, job, Path(tmp), ffmpeg, ffprobe)
        except Canceled:
            return True  # core already knows; nothing to report
        except ClipError as e:
            client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": str(e), "retry": e.retry})
        except Exception as e:  # noqa: BLE001  report it; core decides whether to retry
            client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": f"{type(e).__name__}: {e}"[:300]})
        else:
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
            time.sleep(10)


if __name__ == "__main__":
    main()
