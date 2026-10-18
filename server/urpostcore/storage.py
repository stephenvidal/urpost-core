from __future__ import annotations

import re
from pathlib import Path

from .models import MediaItem


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")[:100] or "file"


def media_path(media_dir: Path, m: MediaItem) -> Path:
    return media_dir / str(m.org_id) / f"{m.id}-{safe_name(m.filename)}"
