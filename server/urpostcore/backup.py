"""Consistent copies of the database, made with SQLite's backup API (safe while the app is running).

  python -m urpostcore.backup        # writes <data>/backups/core-<UTC time>.db and keeps the newest KEEP
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .config import Settings

KEEP = 14


def create_backup(settings: Settings, keep: int = KEEP) -> Path:
    dest_dir = settings.data_dir / "backups"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"core-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.db"
    src = sqlite3.connect(f"file:{settings.db_path}?mode=ro", uri=True)
    try:
        out = sqlite3.connect(dest)
        try:
            src.backup(out)
        finally:
            out.close()
    finally:
        src.close()
    for old in sorted(dest_dir.glob("core-*.db"))[:-keep]:
        old.unlink()
    return dest


if __name__ == "__main__":
    print(create_backup(Settings()))
