from __future__ import annotations

import re
import time
from pathlib import Path

from .models import MediaItem


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")[:100] or "file"


def media_path(media_dir: Path, m: MediaItem) -> Path:
    return media_dir / str(m.org_id) / f"{m.id}-{safe_name(m.filename)}"


MEDIA_LINK_HOURS = 6


def public_media_url(public_url: str | None, box, m: MediaItem, hours: int = MEDIA_LINK_HOURS) -> str | None:  # noqa: ANN001
    """A temporary public address for one library file, for channels (Instagram) that fetch the media themselves.
    The address holds a sealed, expiring token naming the organization and file; it can't be guessed or extended."""
    if not public_url or not public_url.startswith("https://"):
        return None
    token = box.seal({"o": m.org_id, "m": m.id, "exp": int(time.time()) + hours * 3600})
    return f"{public_url.rstrip('/')}/api/public/media/{token}/{safe_name(m.filename)}"
