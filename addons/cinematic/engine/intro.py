"""Find the stream intro at the start of a recording, so the cinematic version can keep it as it is (Nov 30, 2026).

A viewer of the first full study missed the intro's own pictures. The intro changes from time to time, so it is never
kept as a saved copy: it is found again in every recording, by one rule. A faceless study is an intro (moving pictures)
followed by a picture that stays still for the rest of the study (a slide, a logo, black). So the intro ends where the
picture first stays still for STILL_S seconds or more. A recording that is still from the start, or has no picture at
all (an mp3), has no intro; one that never settles in the first MAX_S seconds is left alone too (it isn't a faceless
study, or the intro can't be told apart), and the video is drawn from the start as before.

Only tiny grey frames are read (64 x 36, FPS_SCAN a second), so this costs a quick decode of the first few minutes and a
few megabytes of memory."""
from __future__ import annotations
import json, subprocess
from pathlib import Path
import numpy as np

MAX_S, STILL_S, FPS_SCAN, MIN_INTRO_S = 360.0, 12.0, 4, 3.0
SW, SH = 64, 36
STILL_DIFF = 1.2   # mean change between two scan frames, in levels of 255, below which the picture counts as still


def has_video(path: Path) -> bool:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=codec_type:stream_disposition=attached_pic",
                          "-of", "json", str(path)], capture_output=True, text=True).stdout
    try:
        streams = json.loads(out or "{}").get("streams") or []
    except ValueError:
        return False
    return any(not (s.get("disposition") or {}).get("attached_pic") for s in streams)   # cover art in an mp3 isn't a picture


def scan(path: Path, max_s: float = MAX_S) -> np.ndarray:
    """Grey 64 x 36 frames, FPS_SCAN a second, of the first `max_s` seconds."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-t", f"{max_s}", "-i", str(path), "-map", "0:v:0", "-an", "-sn",
                          "-vf", f"fps={FPS_SCAN},scale={SW}:{SH}:flags=area,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    n = len(raw) // (SW * SH)
    return np.frombuffer(raw[:n * SW * SH], np.uint8).reshape(n, SH, SW).astype(np.float32)


def find_end(frames: np.ndarray) -> float | None:
    """Seconds where the picture first stays still for STILL_S, or None (no intro to keep)."""
    if len(frames) < 2:
        return None
    diff = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))      # change from frame i to i+1
    still = diff < STILL_DIFF
    need = int(STILL_S * FPS_SCAN)
    run = 0
    for i, s in enumerate(still):
        run = run + 1 if s else 0
        if run >= need:
            start = i - run + 1                                     # frame `start` already shows the still picture
            end = start / FPS_SCAN
            return end if end >= MIN_INTRO_S else None
    return None


def detect(path: Path, mode: str = "auto", fixed_s: float | None = None, duration: float | None = None) -> dict:
    """{'end': seconds, 'how': words for a person}. end 0 means the whole video is drawn."""
    if mode == "none":
        return {"end": 0.0, "how": "Turned off in the settings"}
    if not has_video(path):
        return {"end": 0.0, "how": "The recording has sound only"}
    if mode == "fixed":
        end = max(0.0, float(fixed_s or 0))
        if duration:
            end = min(end, max(0.0, duration - 10))
        return {"end": round(end, 2), "how": f"The first {end:g} s, as set in the settings"}
    end = find_end(scan(path))
    if end is None:
        return {"end": 0.0, "how": "No intro found: the picture never settles, or is still from the start"}
    return {"end": round(end, 2), "how": "Found: the picture settles after the intro"}
