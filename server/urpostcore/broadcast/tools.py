"""Finding ffmpeg and ffprobe, and measuring a recording."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


def find_tool(name: str, override: str | None = None) -> str | None:
    if override:
        return override if (Path(override).exists() or shutil.which(override)) else None
    return shutil.which(name)


def probe_duration(ffprobe: str | None, path: Path) -> float | None:
    """The recording's length in seconds, or None when it can't be read."""
    if not ffprobe or not path.is_file():
        return None
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None
    except (subprocess.TimeoutExpired, ValueError, OSError):
        return None


def probe_codecs(ffprobe: str | None, path: Path, *, expected_tracks: tuple[str, ...] | None = None) -> dict[str, str | None] | None:
    """The video and audio codec names of a file, or None when it can't be read (no ffprobe, no file, unreadable)."""
    if not ffprobe or not path.is_file():
        return None
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "stream=codec_type,codec_name", "-of", "json", str(path)],
                           capture_output=True, text=True, timeout=60)
        streams = json.loads(r.stdout or "{}").get("streams", [])
    except (subprocess.TimeoutExpired, ValueError, OSError):
        return None
    if r.returncode != 0:
        return None
    if expected_tracks and sorted(s.get("codec_type") or "" for s in streams) != sorted(expected_tracks):
        return None
    names = {s.get("codec_type"): s.get("codec_name") for s in streams}
    return {"video": names.get("video"), "audio": names.get("audio")}


def live_problem(codecs: dict[str, str | None] | None) -> str:
    """Why a recording can't be pushed live as it is, or "" when it can. The push copies the streams without
    re-encoding, and Facebook (and YouTube's ingest) take only H.264 video with AAC audio."""
    if codecs is None:
        return ""  # couldn't tell; the read-through check reports an unreadable file
    bad = []
    if codecs.get("video") != "h264":
        bad.append(f"video is {codecs.get('video') or 'missing'} (needs H.264)")
    if codecs.get("audio") != "aac":
        bad.append(f"audio is {codecs.get('audio') or 'missing'} (needs AAC)")
    if not bad:
        return ""
    return "; ".join(bad) + ". Re-encode it to H.264/AAC before it goes live."
