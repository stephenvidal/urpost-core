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
import re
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
        self.hotwords = ""  # the church's names, so the speech tool expects them (set per job from core's dictionary)

    def transcribe(self, path: Path, on_segment: Callable[[float, float | None], None]) -> tuple[str, list[dict]]:
        if self._model is None:
            try:
                from faster_whisper import WhisperModel  # type: ignore[import-not-found]
            except ImportError as e:
                raise RuntimeError("faster-whisper isn't installed on this add-on") from e
            threads = int(os.environ.get("URPOST_WHISPER_THREADS", "0"))  # 0 = all; on a shared CPU, 1 leaves room
            self._model = WhisperModel(self.model_name, device="auto", compute_type="auto", cpu_threads=threads)
        # Word times let the cinematic add-on show a verse the moment it is said, not when its sentence began.
        parts, info = self._model.transcribe(str(path), vad_filter=True, word_timestamps=True, hotwords=self.hotwords or None)
        out = []
        for seg in parts:
            row = {"start": round(seg.start, 2), "end": round(seg.end, 2), "text": seg.text.strip()}
            # p: how sure the speech tool was of the word; the transcript check lists the least sure places
            words = [{"start": round(w.start, 2), "end": round(w.end, 2), "word": w.word.strip(), "p": round(float(getattr(w, "probability", 1.0)), 2)}
                     for w in (getattr(seg, "words", None) or []) if (w.word or "").strip()]
            if words:
                row["words"] = words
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


# ---- The church's dictionary ------------------------------------------------------------------------------------
# A copy of server/urpostcore/transcript_fix.py (this add-on ships as one file); tests/test_proofread.py checks they agree.
_EDGE = re.compile(r"^(\W*)(.*?)(\W*)$", re.S)


def norm(w: str) -> str:
    return re.sub(r"[^\w']+", "", w.lower()).strip("'")


def tokens(text: str) -> list[str]:
    return [t for t in (norm(x) for x in text.split()) if t]


def _pattern(heard: list[str]) -> re.Pattern:
    gap = r"[^\w']+"
    return re.compile(r"(?<![\w'])" + gap.join(re.escape(t) for t in heard) + r"(?![\w'])", re.I)


def _find(words: list[dict], heard: list[str], start: int = 0) -> int:
    keys = [norm(w.get("word", "")) for w in words]
    n = len(heard)
    for i in range(start, len(keys) - n + 1):
        if keys[i:i + n] == heard:
            return i
    return -1


def _swap_words(words: list[dict], i: int, n: int, correct: str) -> list[dict]:
    """Words i..i+n replaced by `correct`'s words, sharing out the old words' time by length."""
    old = words[i:i + n]
    lead = _EDGE.match(old[0].get("word", "")).group(1)
    tail = _EDGE.match(old[-1].get("word", "")).group(3)
    new = correct.split()
    if not new:
        return words[:i] + words[i + n:]
    t0, t1 = float(old[0]["start"]), float(old[-1]["end"])
    weights = [max(1, len(w)) for w in new]
    total, at, out = sum(weights), t0, []
    for k, (w, wt) in enumerate(zip(new, weights)):
        end = t1 if k == len(new) - 1 else round(at + (t1 - t0) * wt / total, 2)
        text = (lead if k == 0 else "") + w + (tail if k == len(new) - 1 else "")
        out.append({"start": round(at, 2), "end": round(end, 2), "word": text, "p": 1.0, "fixed": True})
        at = end
    return words[:i] + out + words[i + n:]


def apply(seg: dict, heard: str, correct: str, every: bool = False) -> int:
    """Replaces `heard` with `correct` in one segment (its text and, when it has them, its timed words), in place.
    Matching ignores case and punctuation. Returns how many places changed (at most one unless `every`)."""
    want = tokens(heard)
    correct = " ".join(correct.split())
    if not want or not correct or tokens(correct) == want and correct == heard:
        return 0
    n = 0
    words = seg.get("words")
    if words:
        i = 0
        while True:
            i = _find(words, want, i)
            if i < 0:
                break
            words = _swap_words(words, i, len(want), correct)
            i += len(correct.split())
            n += 1
            if not every:
                break
        if n:
            seg["words"] = words
    pat = _pattern(want)
    text = seg.get("text") or ""
    new_text, m = pat.subn(correct, text, count=0 if every else 1)
    if m:
        seg["text"] = new_text
    elif n:  # the words matched but the text was worded differently: rebuild it from the words
        seg["text"] = " ".join(w["word"] for w in seg["words"]).strip()
    return max(n, m)


def apply_dictionary(doc: dict, fixes: dict[str, str]) -> list[dict]:
    """Every fix in the church's dictionary, everywhere in the transcript. Longest heard phrase first, so "Trabaphire
    Ministries" is fixed before "Trabaphire". Returns [{heard, correct, count}] for what changed."""
    done = []
    for heard, correct in sorted(fixes.items(), key=lambda kv: -len(tokens(kv[0]))):
        count = sum(apply(s, heard, correct, every=True) for s in doc.get("segments") or [])
        if count:
            done.append({"heard": heard, "correct": correct, "count": count})
    return done



def dictionary(client: httpx.Client) -> dict:
    """The approved transcript fixes and names, from core. An older core without the route: no dictionary."""
    try:
        r = client.get("/api/addon/dictionary", timeout=20)
        if r.status_code >= 400:
            return {}
        d = r.json()
    except (httpx.HTTPError, ValueError):
        return {}
    return {"fixes": {f["heard"]: f["correct"] for f in d.get("fixes") or [] if f.get("heard") and f.get("correct")}, "names": d.get("names") or []}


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
        if stage.split(",")[0] != self.stage.split(",")[0]:  # a new step, not just more minutes heard: say it in the log
            print(f"[transcripts] {stage}", flush=True)
        self.stage = stage
        if progress is not None:
            self.progress = max(self.progress, min(0.99, progress))


def _attach(client: httpx.Client, media_id: int, filename: str, content_type: str, data: str, title: str) -> int:
    r = client.post(f"/api/addon/media/{media_id}/derived", params={"filename": filename, "kind": "document", "title": title},
                    content=data.encode("utf-8"), headers={"content-type": content_type})
    r.raise_for_status()
    return r.json()["id"]


# Long recordings are heard in pieces. The speech tool works out its sound features for the whole file at once, so a
# 78-minute service was killed for memory (1.6 GB limit) three times a try (Hermes task 007, Nov 28). Measured with
# faster-whisper 1.2.1 / av 16.1.0 (audio decode + features only, before the ~0.5 GB model): 78 min 4.2 GB, 10 min
# 0.64 GB, 5 min 0.41 GB. Five minutes at a time stays under 1 GB with the model, whatever the length. Each piece runs OVERLAP_S past its end so the last sentence
# is heard whole; the next piece drops anything that starts before what was already kept.
CHUNK_S = float(os.environ.get("URPOST_WHISPER_CHUNK_S", "300"))
OVERLAP_S = 15.0


def _wav_seconds(path: Path) -> float | None:
    """Length of a 16 kHz mono 16-bit wav made by _audio_only, else None (the speech tool then reads the file whole)."""
    if path.suffix != ".wav":
        return None
    try:
        import wave

        with wave.open(str(path)) as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:  # noqa: BLE001
        return None


def _cut(src: Path, start: float, length: float, dest: Path) -> None:
    import wave

    with wave.open(str(src)) as w, wave.open(str(dest), "wb") as out:
        rate = w.getframerate()
        out.setparams(w.getparams())
        w.setpos(min(w.getnframes(), int(start * rate)))
        left = int(length * rate)
        while left > 0:
            frames = w.readframes(min(left, rate * 10))
            if not frames:
                break
            out.writeframes(frames)
            left -= len(frames) // (w.getsampwidth() * w.getnchannels())


def merge_piece(kept: list[dict], piece: list[dict], offset: float, keep_before: float | None) -> list[dict]:
    """Adds one piece's segments (times relative to the piece) to what is kept, in recording time. A segment that starts
    before the end of what is already kept was heard by the previous piece; one that starts after keep_before belongs to
    the next piece (which hears it from its own start, not cut off)."""
    last_end = kept[-1]["end"] if kept else 0.0
    for s in piece:
        start, end = round(s["start"] + offset, 2), round(s["end"] + offset, 2)
        if kept and start < last_end - 0.25:
            continue
        if keep_before is not None and start >= keep_before:
            continue
        row = {"start": start, "end": end, "text": s["text"]}
        if s.get("words"):  # word times move with their segment into recording time
            row["words"] = [{**w, "start": round(w["start"] + offset, 2), "end": round(w["end"] + offset, 2)} for w in s["words"]]
        kept.append(row)
        last_end = end
    return kept


def _in_pieces(src: Path, total: float, engine: Transcriber, st: "Status") -> tuple[str, list[dict]]:
    language, kept = "", []
    starts = [0.0]
    while starts[-1] + CHUNK_S + OVERLAP_S < total:  # the last piece takes whatever is left, up to CHUNK_S + OVERLAP_S
        starts.append(starts[-1] + CHUNK_S)
    for n, start in enumerate(starts, 1):
        last = n == len(starts)
        length = (total - start) if last else CHUNK_S + OVERLAP_S
        piece = src.with_name(f"piece{n}.wav")
        _cut(src, start, length, piece)

        def listening(end_s: float, _total: float | None = None, start=start, n=n) -> None:
            heard = min(total, start + end_s)
            st.set(f"Transcribing part {n} of {len(starts)}, {_clock(heard)} of {_clock(total)} heard",
                   DL_END + (LISTEN_END - DL_END) * heard / total)

        st.set(f"Transcribing part {n} of {len(starts)}, {_clock(start)} of {_clock(total)} heard", DL_END + (LISTEN_END - DL_END) * start / total)
        lang, segs = engine.transcribe(piece, listening)
        piece.unlink(missing_ok=True)
        language = language or lang
        merge_piece(kept, segs, start, None if last else start + CHUNK_S)
    return language or "en", kept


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
    known = dictionary(client)
    if hasattr(engine, "hotwords"):
        engine.hotwords = ", ".join(known.get("names") or [])[:400]
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "recording"
        st.set("Starting")
        _download(client, media_id, src, lambda have, total: st.set(
            f"Downloading the recording ({_mb(have)}" + (f" of {_mb(total)})" if total else ")"), DL_END * have / total if total else 0))

        st.set("Pulling the speech out of the video", DL_END)
        src = _audio_only(src)

        total = _wav_seconds(src)
        if total is None or total <= CHUNK_S + OVERLAP_S:
            def listening(end_s: float, total_s: float | None = None) -> None:
                total_s = total_s or total
                if total_s:
                    st.set(f"Transcribing, {_clock(end_s)} of {_clock(total_s)} heard", DL_END + (LISTEN_END - DL_END) * min(1.0, end_s / total_s))
                else:
                    st.set(f"Transcribing, {_clock(end_s)} heard")

            st.set("Loading the speech model and reading the audio", DL_END)
            language, segments = engine.transcribe(src, listening)
        else:
            language, segments = _in_pieces(src, total, engine, st)
    st.set("Saving the transcript and captions", LISTEN_END)
    body = {"language": language, "segments": segments}
    fixed = apply_dictionary(body, known.get("fixes") or {})
    if fixed:  # the church's own spellings, learned from checked transcripts (Brand voice › Transcript fixes)
        body["fixes"] = [{**f, "by": "dictionary"} for f in fixed]
        print(f"[transcripts] job {job['id']}: dictionary fixed {sum(f['count'] for f in fixed)} places", flush=True)
    doc = json.dumps(body, ensure_ascii=False, indent=1)
    title = info["title"]
    ids = {"transcript_media_id": _attach(client, media_id, "transcript.json", "application/json", doc, f"Transcript: {title}")}
    if segments:  # an empty caption file is refused by the platforms, so none is made for silence
        ids["captions_vtt_media_id"] = _attach(client, media_id, "captions.vtt", "text/vtt", to_vtt(segments), f"Captions (VTT): {title}")
        ids["captions_srt_media_id"] = _attach(client, media_id, "captions.srt", "application/x-subrip", to_srt(segments), f"Captions (SRT): {title}")
    return {"language": language, "segments": len(segments), "fixed": sum(f["count"] for f in fixed), **ids}


def work_once(client: httpx.Client, engine: Transcriber) -> bool:
    """Takes at most one job. Returns whether there was one."""
    job = client.post("/api/addon/jobs/lease", json={"kinds": [KIND]}).raise_for_status().json()["job"]
    if not job:
        return False
    print(f"[transcripts] job {job['id']} (try {job.get('attempts')}): recording {job['subject'].get('media_id')}", flush=True)
    try:
        result = handle(client, job, engine)
    except Exception as e:  # noqa: BLE001  report it; core decides whether to retry
        reason, retry = explain(e)
        print(f"[transcripts] job {job['id']} stopped: {reason}", flush=True)
        client.post(f"/api/addon/jobs/{job['id']}/fail", json={"error": reason, "retry": retry})
    else:
        client.post(f"/api/addon/jobs/{job['id']}/complete", json={"result": result}).raise_for_status()
        print(f"[transcripts] job {job['id']} done: {result.get('segments')} lines", flush=True)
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
