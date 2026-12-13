"""Backups that can be restored on a new machine: a consistent copy of the database (SQLite's backup API, safe while the
app is running), the key that opens every stored login, and a list of every library file with its checksum.

  python -m urpostcore.backup                      # writes <data>/backups/core-<UTC time>.zip and keeps the newest KEEP
  python -m urpostcore.backup restore <zip> <dir>  # puts core.db and secret.key into an empty data folder

Media files themselves are not in the zip (they can be hundreds of GB); the list says which files a restore needs.
The zip holds the key, so it stays on the server's own disk until it is copied somewhere private.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .config import Settings

KEEP = 14
CHECK_EVERY_S = 600


def backup_dir(settings: Settings) -> Path:
    return settings.data_dir / "backups"


def list_backups(settings: Settings) -> list[Path]:
    d = backup_dir(settings)
    return sorted(p for p in d.glob("core-*") if p.suffix in (".zip", ".db")) if d.is_dir() else []


def create_backup(settings: Settings, keep: int = KEEP, *, scratch: Path | None = None) -> Path:
    """Restore drills use a private scratch directory and never rotate scheduled backups."""
    dest_dir = scratch or backup_dir(settings)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}"
    dest = dest_dir / f"core-{stamp}.zip"
    with tempfile.TemporaryDirectory(dir=dest_dir) as tmp:
        snap = Path(tmp) / "core.db"
        src = sqlite3.connect(f"file:{settings.db_path}?mode=ro", uri=True)
        try:
            out = sqlite3.connect(snap)
            try:
                src.backup(out)
                rows = out.execute("select id, org_id, filename, size, sha256 from media_items order by id").fetchall()
            finally:
                out.close()
        finally:
            src.close()
        manifest = {
            "made_at": stamp,
            "key": "file" if settings.key_file.exists() else "environment",  # URPOST_SECRET_KEY: keep that value yourself
            "media": [{"id": r[0], "org_id": r[1], "filename": r[2], "size": r[3], "sha256": r[4]} for r in rows],
        }
        part = dest.with_suffix(".zip.part")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snap, "core.db")
            if settings.key_file.exists():
                z.write(settings.key_file, "secret.key")
            z.writestr("manifest.json", json.dumps(manifest, indent=1))
        try:
            part.chmod(0o600)
        except OSError:
            pass
        part.rename(dest)
    if scratch is None:
        for old in list_backups(settings)[:-keep]:
            old.unlink()
    return dest


def restore(zip_path: Path, data_dir: Path) -> None:
    """Into an empty data folder only: nothing already there is overwritten."""
    if (data_dir / "core.db").exists() or (data_dir / "secret.key").exists():
        raise SystemExit(f"{data_dir} already has a database or key; restore into an empty folder")
    data_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        for name in ("core.db", "secret.key"):
            if name in z.namelist():
                (data_dir / name).write_bytes(z.read(name))
    try:
        (data_dir / "secret.key").chmod(0o600)
    except OSError:
        pass


def newest_age_s(settings: Settings) -> float | None:
    found = list_backups(settings)
    return time.time() - found[-1].stat().st_mtime if found else None


class Backups:
    """The nightly copy: checks every few minutes and makes one when the newest is older than `backup_every_h`."""

    def __init__(self, settings: Settings, after=None) -> None:  # noqa: ANN001
        self.settings = settings
        self.after = after  # called with the new zip's path, e.g. to copy it off-site
        self._stop = threading.Event()

    def check_once(self) -> Path | None:
        every = self.settings.backup_every_h
        age = newest_age_s(self.settings)
        if every > 0 and self.settings.db_path.exists() and (age is None or age >= every * 3600):
            made = create_backup(self.settings, self.settings.backup_keep)
            if self.after is not None:
                try:
                    self.after(made)
                except Exception as exc:  # noqa: BLE001 - the local backup stands; the next one tries the copy again
                    print(f"off-site copy failed: {exc}", file=sys.stderr, flush=True)
            return made
        return None

    def run_forever(self) -> None:
        while not self._stop.is_set():
            try:
                self.check_once()
            except Exception as exc:  # noqa: BLE001 - a failed copy is tried again at the next check
                print(f"backup failed: {exc}", file=sys.stderr, flush=True)
            self._stop.wait(CHECK_EVERY_S)

    def stop(self) -> None:
        self._stop.set()


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "restore":
        restore(Path(sys.argv[2]), Path(sys.argv[3]))
        print(f"restored into {sys.argv[3]}")
    else:
        print(create_backup(Settings()))
