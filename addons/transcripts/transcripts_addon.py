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
        parts, info = self._model.transcribe(str(path), vad_filter=True, word_timestamps=True)
        out = []
        for seg in parts:   # word times let captions and on-screen text follow the speaker exactly (cinematic re-render)
            row = {"start": round(seg.start, 2), "end": round(seg.end, 2), "text": seg.text.strip()}
            if getattr(seg, "words", None):
                row["words"] = [{"w": w.word.strip(), "start": round(w.start, 2), "end": round(w.end, 2)} for w in seg.words]
            out.append(row)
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


def _download(client: httpx.Client, media_id: int, dest: Path) -> None:
    with client.stream("GET", f"/api/addon/media/{media_id}/file") as r:
        r.raise_for_status()
        with dest.open("wb") as f:
            for chunk in r.iter_bytes():
                f.write(chunk)


def _attach(client: httpx.Client, media_id: int, filename: str, content_type: str, data: str, title: str) -> int:
    r = client.post(f"/api/addon/media/{media_id}/derived", params={"filename": filename, "kind": "document", "title": title},
                    content=data.encode("utf-8"), headers={"content-type": content_type})
    r.raise_for_status()
    return r.json()["id"]


def handle(client: httpx.Client, job: dict, engine: Transcriber) -> dict:
    media_id = job["subject"]["media_id"]
    info = client.get(f"/api/addon/media/{media_id}").raise_for_status().json()
    state = {"progress": 0.0}
    stop = threading.Event()

    def beat(end_s: float, total_s: float | None = None) -> None:
        if total_s:
            state["progress"] = max(state["progress"], min(0.99, end_s / total_s))

    def keep_alive() -> None:  # its own thread: model loading and decoding make no segments for minutes, and a blip must not end the job
        while not stop.wait(15):
            try:
                client.post(f"/api/addon/jobs/{job['id']}/heartbeat", json={"progress": state["progress"]})
            except httpx.HTTPError:
                pass

    threading.Thread(target=keep_alive, daemon=True).start()
    try:
        return _run(client, job, media_id, info, engine, beat)
    finally:
        stop.set()


def _run(client: httpx.Client, job: dict, media_id: int, info: dict, engine: Transcriber, beat) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "recording"
        _download(client, media_id, src)
        language, segments = engine.transcribe(src, beat)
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
