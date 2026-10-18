"""Secrets at rest (platform tokens) are sealed with Fernet and never leave the server.

The key is `<data_dir>/secret.key`, made on first run and owner-only, or URPOST_SECRET_KEY. Back it up with the
database: without it stored tokens can't be read and channels must be reconnected.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


class SecretBox:
    def __init__(self, key_file: Path, override: str | None = None) -> None:
        if override:
            key = override.encode()
        elif key_file.exists():
            key = key_file.read_bytes().strip()
        else:
            key_file.parent.mkdir(parents=True, exist_ok=True)
            key = Fernet.generate_key()
            key_file.write_bytes(key)
            try:
                key_file.chmod(0o600)
            except OSError:
                pass
        self._f = Fernet(key)

    def seal(self, data: dict[str, Any]) -> str:
        return self._f.encrypt(json.dumps(data).encode()).decode()

    def open(self, token: str | None) -> dict[str, Any]:
        if not token:
            return {}
        try:
            return json.loads(self._f.decrypt(token.encode()))
        except (InvalidToken, ValueError):
            return {}
