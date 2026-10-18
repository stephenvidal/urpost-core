"""Finding ffmpeg and ffprobe, and measuring a recording."""

from __future__ import annotations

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
