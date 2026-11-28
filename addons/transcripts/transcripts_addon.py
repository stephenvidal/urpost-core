"""Transcripts add-on: turns a recording into a transcript and captions.

Takes the job kind `transcribe`. For each job it downloads the recording through the core API, runs speech
recognition, and attaches three files to the recording in the library: transcript.json (timed segments),
captions.vtt and captions.srt. It never opens the core database or files, and it writes no drafts.

  URPOST_URL=https://core.example URPOST_ADDON_TOKEN=upa_... python transcripts_addon.py

Give its key the scopes jobs.work, media.read and media.attach, and the kind `transcribe`. Run from core's
compose.yaml it needs no key by hand: Add-ons › Transcripts › Turn on writes one to URPOST_ADDON_TOKEN_FILE.
Recognition uses faster-whisper (pip install faster-whisper); URPOST_WHISPER_MODEL picks the model (default "small").
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Protocol

import httpx

KIND = "transcribe"


class Transcriber(Protocol):
    def transcribe(self, path: Path, on_segment: Callable[[float, float | None], None]) -> tuple[str, list[dict]]:
        """Returns (language, segments) with segments like {start, end, text}. Calls on_segment(end_s, total_s) as it goes
        (total_s is the recording's length when known)."""


def explain(e: Exception) -> tuple[str, bool]:
    """A plain-words reason a person can act on, and whether trying again could help. Retrying a broken install three
    times only wastes the church PC's night, so those fail at once."""
    text = str(e) or e.__class__.__name__
    low = text.lower()
    if "metadata_errors" in low or isinstance(e, (ImportError, TypeError)) and "unexpected keyword" in low:
        return "The speech tool and its audio library are out of step (reinstall the Transcripts add-on image to fix this). " + text, False
    if isinstance(e, ImportError) or "isn't installed" in low:
        return "The speech tool isn't installed on this add-on. " + text, False
    if "invalid data found" in low or "could not find" in low and "stream" in low or "no audio" in low:
        return "The recording's audio couldn't be read (is it a damaged or video-only file?). " + text, False
    if "out of memory" in low or isinstance(e, MemoryError):
        return "The add-on ran out of memory. Try a smaller model (URPOST_WHISPER_MODEL=base) or a computer with more memory. " + text, False
    if isinstance(e, (httpx.TransportError, httpx.HTTPStatusError)) or "timed out" in low:
        return "Lost contact with urPost while working; it will try again. " + text, True
    return text, True


class WhisperTranscriber:
    def __init__(self, model: str | None = None) -> None:
        self.model_name = model or os.environ.get("URPOST_WHISPER_MODEL", "small")
        self._model = None

    def transcribe(self, path: Path, on_segment: Callable[[float, float | None], None]) -> tuple[str, list[dict]]:
        if self._model is None:
            try:
                from faster_whisper import WhisperModel  # type: ignore[import-not-found]
            except ImportError as e:
                raise RuntimeError("faster-whisper isn't installed on this add-on") from e
            threads = int(os.environ.get("URPOST_WHISPER_THREADS", "0"))  # 0 = all; on a shared CPU, 1 leaves room
            self._model = WhisperModel(self.model_name, device="auto", compute_type="auto", cpu_threads=threads)
        parts, info = self._model.transcribe(str(path), vad_filter=True)
        out = []
        for seg in parts:
            out.append({"start": round(seg.start, 2), "end": round(seg.end, 2), "text": seg.text.strip()})
            on_segment(seg.end, getattr(info, 'duration', None))
        return info.language, out


def _stamp(t: float, sep: str) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3_600_000:02d}:{ms % 3_600_000 // 60_000:02d}:{ms % 60_000 // 1000:02d}{sep}{ms % 1000:03d}"


def to_vtt(segments: Iterable[dict]) -> str:
    cues = [f"{_stamp(s['start'], '.')} --> {_stamp(s['end'], '.')}\n{s['text']}\n" for s in segments]
    return "WEBVTT\n\n" + "\n".join(cues)


def to_srt(segments: Iterable[dict]) -> str:
    cues = [f"{i}\n{_stamp(s['start'], ',')} --> {_stamp(s['end'], ',')}\n{s['text']}\n" for i, s in enumerate(segments, 1)]
    return "\n".join(cues)


DOWNLOAD_TRIES = 6


def _mb(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


def _download(client: httpx.Client, media_id: int, dest: Path, on_progress: Callable[[int, int], None] | None = None) -> None:
    """Streams the recording to disk. A big file over a long link will drop now and then, so a broken download carries on
    from the bytes already on disk (Range) instead of starting a 2.7 GB file over, up to DOWNLOAD_TRIES times."""
    have, total, last = 0, 0, None
    for attempt in range(1, DOWNLOAD_TRIES + 1):
        try:
            headers = {"Range": f"bytes={have}-"} if have else {}
            with client.stream("GET", f"/api/addon/media/{media_id}/file", headers=headers) as r:
                r.raise_for_status()
                if have and r.status_code != 206:  # the server sent the whole file again
                    have = 0
                total = have + int(r.headers.get("content-length") or 0)
                with dest.open("ab" if have else "wb") as f:
                    for chunk in r.iter_bytes(1 << 20):
                        f.write(chunk)
                        have += len(chunk)
                        if on_progress:
                            on_progress(have, total)
            return
        except httpx.HTTPStatusError as e:
            if e.response.status_code < 500 and e.response.status_code != 429:
                raise
            last = e
        except httpx.TransportError as e:
            last = e
        have = dest.stat().st_size if dest.exists() else 0
        time.sleep(min(30, 2 * attempt))
    raise last  # type: ignore[misc]


def _audio_only(src: Path, on_progress: Callable[[str], None] | None = None) -> Path:
    """Boils a multi-gigabyte video down to its speech (16 kHz mono, about 115 MB an hour), then drops the video from disk.
    Handing the speech tool a whole 2.7 GB file made it decode and hold far more in memory, and a container that is killed
    for memory dies without a word (the lease just runs out). Without ffmpeg the file is used as it is."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return src
    out = src.with_suffix(".wav")
    r = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out)],
                       capture_output=True, text=True)
    if r.returncode != 0 or not out.exists() or out.stat().st_size < 1000:
        out.unlink(missing_ok=True)
        if "does not contain any stream" in r.stderr or "no audio" in r.stderr.lower():
            raise RuntimeError("no audio in this recording: " + r.stderr.strip()[-200:])
        return src  # let the speech tool try the original
    src.unlink(missing_ok=True)
    return out


class Status:
    """What the add-on is doing, sent to core with every heartbeat so the app can say it in plain words."""

    def __init__(self) -> None:
        self.progress, self.stage = 0.0, "Starting"
        self.worker = os.environ.get("URPOST_WORKER_NAME") or socket.gethostname()
        self.problems = 0

    def set(self, stage: str, progress: float | None = None) -> None:
        self.stage = stage
        if progress is not None:
            self.progress = max(self.progress, min(0.99, progress))


def _attach(client: httpx.Client, media_id: int, filename: str, content_type: str, data: str, title: str) -> int:
    r = client.post(f"/api/addon/media/{media_id}/derived", params={"filename": filename, "kind": "document", "title": title},
                    content=data.encode("utf-8"), headers={"content-type": content_type})
    r.raise_for_status()
    return r.json()["id"]


# How the bar is shared out: fetching the file, then listening, then saving. Listening is the long part.
DL_END, LISTEN_END = 0.10, 0.97


def _clock(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


def handle(client: httpx.Client, job: dict, engine: Transcriber) -> dict:
    media_id = job["subject"]["media_id"]
    info = client.get(f"/api/addon/media/{media_id}").raise_for_status().json()
    st = Status()
    stop = threading.Event()

    def keep_alive() -> None:  # its own thread: loading and decoding make no segments for minutes, and a blip must not end the job
        beat = httpx.Client(base_url=str(client.base_url), headers=dict(client.headers), timeout=20)  # not queued behind the download
        with beat:
            while not stop.wait(15):
                try:
                    r = beat.post(f"/api/addon/jobs/{job['id']}/heartbeat", json={"progress": st.progress, "stage": st.stage, "worker": st.worker})
                    if r.status_code >= 400:
                        st.problems += 1
                        print(f"heartbeat for job {job['id']} refused: {r.status_code}", flush=True)
                except httpx.HTTPError as e:
                    st.problems += 1
                    print(f"heartbeat for job {job['id']} failed: {e}", flush=True)

    threading.Thread(target=keep_alive, daemon=True).start()
    try:
        return _run(client, job, media_id, info, engine, st)
    finally:
        stop.set()


def _run(client: httpx.Client, job: dict, media_id: int, info: dict, engine: Transcriber, st: Status) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "recording"
        st.set("Starting")
        _download(client, media_id, src, lambda have, total: st.set(
            f"Downloading the recording ({_mb(have)}" + (f" of {_mb(total)})" if total else ")"), DL_END * have / total if total else 0))

        st.set("Pulling the speech out of the video", DL_END)
        src = _audio_only(src)

        def listening(end_s: float, total_s: float | None = None) -> None:
            if total_s:
                st.set(f"Transcribing, {_clock(end_s)} of {_clock(total_s)} heard", DL_END + (LISTEN_END - DL_END) * min(1.0, end_s / total_s))
            else:
                st.set(f"Transcribing, {_clock(end_s)} heard")

        st.set("Loading the speech model and reading the audio (no words yet; long recordings take a few minutes here)", DL_END)
        language, segments = engine.transcribe(src, listening)
    st.set("Saving the transcript and captions", LISTEN_END)
    doc = json.dumps({"language": language, "segments": segments}, ensure_ascii=False, indent=1)
    title = info["title"]
    ids = {"transcript_media_id": _attach(client, media_id, "transcript.json", "application/json", doc, f"Transcript: {title}")}
    if segments:  # an empty caption file is refused by the platforms, so none is made for silence
        ids["captions_vtt_media_id"] = _attach(client, media_id, "captions.vtt", "text/vtt", to_vtt(segments), f"Captions (VTT): {title}")
        ids["captions_srt_media_id"] = _attach(client, media_id, "captions.srt", "application/x-subrip", to_srt(segments), f"Captions (SRT): {title}")
    return {"language": language, "segments": len(segments), **ids}


def work_once(client: httpx.Client, engine: Transcriber) -> bool:
    """Takes at most one job. Returns whether there was one."""
    job = client.post("/api/addon/jobs/lease", json={"kinds": [KIND]}).raise_for_status().json()["job"]
    if not job:
        return False
    try:
        result = handle(client, job, engine)
    except Exception as e:  # noqa: BLE001  report it; core decides whether to retry
        reason, retry = explain(e)
        client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": reason, "retry": retry})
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
    engine = WhisperTranscriber()
    client, token = None, ""
    while True:
        latest = current_token()
        if not latest:  # not turned on yet (or turned off): wait quietly
            time.sleep(10)
            continue
        if client is None or latest != token:
            token = latest
            client = httpx.Client(base_url=os.environ.get("URPOST_URL", "http://core:8200"), headers={"Authorization": f"Bearer {token}"}, timeout=120)
        try:
            busy = work_once(client, engine)
        except httpx.HTTPError:
            busy = False  # core is restarting or unreachable, or the key was turned off; try again shortly
        if not busy:
            time.sleep(5)


if __name__ == "__main__":
    main()
